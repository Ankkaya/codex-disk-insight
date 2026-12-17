"""Enumerate local files and reconcile chat references."""
import ctypes
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import stat

import win_inventory as win
from project_catalog import CODEX, HOME, REPARSE, local_path, safe_stat

MEDIA = {'.mp4','.mov','.mkv','.avi','.webm','.wav','.mp3','.flac','.aac','.png','.jpg','.jpeg','.webp','.gif','.m4a'}
ENGINEERING = {'.prproj','.drp','.aep','.fcpxml','.blend','.kdenlive','.mlt'}
CACHE = {'cache','cacheclip','media cache','media cache files','render_cache','proxy','proxies','optimized media'}
REFERENCES = re.compile(r"""[`"'<]((?:[A-Za-z]:[/\\])[^\r\n`"'<>]+)[`"'>]|\]\(<?([A-Za-z]:[/\\][^\r\n)<>]+)>?\)|(?<!\w)([A-Za-z]:[/\\][^\s`"'<>|]+)""")
MEDIA |= {'.avi','.flac','.ogg','.aac','.m4v','.mxf','.heic','.tif','.tiff','.bmp','.svg','.avif','.opus','.wmv','.flv','.mpg','.mpeg'}
CACHE |= {'.cache','__pycache__','.pytest_cache','.mypy_cache','.ruff_cache','.parcel-cache','.turbo','.gradle-cache'}
LIBRARIES = {'node_modules','site-packages','.venv','venv','vendor','.pnpm','bower_components','asr-models','models'}
LIB_EXT = {'.dll','.lib','.so','.dylib','.jar','.whl','.onnx','.safetensors','.gguf'}

def group_for(parts):
    if parts & CACHE:
        return '缓存'
    if parts & LIBRARIES:
        return '库'
    return None

def file_group(ext):
    if ext in MEDIA:
        return '媒体'
    return '库' if ext in LIB_EXT else '其他'

def classify(path):
    return group_for({part.casefold() for part in path.parts[:-1]}) or file_group(path.suffix.lower())

def scan_project(project, previous=None, cache=None, verify=False, report=lambda value: None, expected=0, recovered=(), *, references_only=False, check=lambda:None):
    cache = {} if cache is None else cache
    mentions = set()
    files = {}
    skipped = 0
    unread_logs = 0
    allowed_external = tuple(HOME / name for name in ('Documents','Downloads','Desktop','Videos','Pictures')) + (
        CODEX / 'generated_images',)
    private = (CODEX, HOME / 'AppData', Path(os.environ['SystemRoot']))

    def add(path, info, source):
        if stat.S_ISREG(info.st_mode):
            key = (info.st_dev, info.st_ino) if info.st_ino else str(path).casefold()
            files.setdefault(key, {'path':str(path), 'name':path.name, 'size':info.st_size,
                                   'category':classify(path), 'source':source})
            return key

    if previous is not None:
        files = previous[0].copy()
        for key in previous[1]['outside']:
            files.pop(key,None)
        skipped = previous[1]['skipped']
    elif not references_only:
        buf = ctypes.create_string_buffer(65536)
        for root in project['roots']:
            try:
                info = safe_stat(root)
                if not stat.S_ISDIR(info.st_mode):
                    raise OSError()
            except OSError:
                skipped += 1
                continue
            stack = [str(root)]
            checkpoint = 0
            while stack:
                if len(files) >= checkpoint:
                    report(min(68, 2 + 66 * len(files) / max(1, expected)))
                    checkpoint = len(files) + 256
                directory = stack.pop()
                try:
                    try:
                        rows = list(win.entries(directory, buf))
                    except OSError:
                        with os.scandir(directory) as it:
                            rows = []
                            for entry in it:
                                try:
                                    rows.append((entry.name,entry.stat(follow_symlinks=False).st_file_attributes,0,0))
                                except OSError:
                                    skipped += 1
                    prefix = directory.rstrip(os.sep)+os.sep
                    parts = set(directory.casefold().split(os.sep))
                    directory_group = group_for(parts)
                    for name, attrs, size, ino in rows:
                        path = prefix+name
                        if name.startswith('.codex-recovery-') and any(str(path)==m['dst'] for m in recovered):
                            continue
                        if attrs & REPARSE:
                            skipped += 1
                        elif attrs & stat.FILE_ATTRIBUTE_DIRECTORY:
                            stack.append(path)
                        elif not ino or verify:
                            try:
                                add(Path(path), os.lstat(path), '项目目录')
                            except OSError:
                                skipped += 1
                        else:
                            key = (info.st_dev,ino)
                            if key in files:
                                continue
                            category = directory_group or file_group(os.path.splitext(name)[1].lower())
                            files[key] = dict(path=path,name=name,size=size,category=category,source='项目目录')
                except OSError:
                    skipped += 1

    outside = set()
    report(70)
    resolved_paths = {}
    chat_files = {}

    def resolve_reference(path):
        in_project = any(path.is_relative_to(root) for root in project['roots'])
        if not in_project:
            if path.suffix.lower() not in MEDIA | ENGINEERING:
                return None
            if not any(path.is_relative_to(root) for root in allowed_external):
                return None
            if any(path.is_relative_to(root) for root in private) and not path.is_relative_to(CODEX / 'generated_images'):
                return None
        try:
            key = add(path, safe_stat(path), '对话引用 · 待核对')
            if key is not None and files[key]['source'] != '项目目录':
                outside.add(key)
            return key
        except OSError:
            return None

    def inspect_text(text, paths):
        for match in REFERENCES.finditer(text):
            check()
            raw = next(value for value in match.groups() if value)
            path = local_path(raw.rstrip('.,;:，。；'))
            if path is None:
                continue
            paths.add(path)

    def resolve(paths, references):
        for path in sorted(paths):
            check()
            if path not in resolved_paths:
                resolved_paths[path] = resolve_reference(path)
            key = resolved_paths[path]
            if key is not None:
                references.setdefault(key, str(path))

    history = None
    histories = sorted((p for p in CODEX.glob('thread_history_*.sqlite') if p.stem[15:].isdigit()),
                       key=lambda p: int(p.stem[15:]), reverse=True)
    for candidate in histories:
        try:
            safe_stat(candidate)
            history = sqlite3.connect(candidate.as_uri() + '?mode=ro', uri=True, timeout=3)
            history.set_progress_handler(check,2000)
            history.execute('PRAGMA trusted_schema=OFF')
            history.execute('SELECT thread_id, item_type, item_json FROM thread_items LIMIT 0')
            break
        except (OSError, sqlite3.Error):
            if history is not None:
                history.close()
            history = None

    def inspect_history(thread, references):
        if history is None:
            return 0
        try:
            rows = history.execute(
                "SELECT item_json FROM thread_items WHERE thread_id=? AND item_type IN ('agentMessage','userMessage')",
                (thread,))
            count = 0
            for (raw,) in rows:
                check()
                digest = hashlib.sha256(raw.encode() if isinstance(raw,str) else raw).digest()
                if digest in cache:
                    references.update(cache[digest])
                    count += 1
                    continue
                paths = set()
                try:
                    item = json.loads(raw)
                except ValueError:
                    continue
                for text in [item.get('text'), *(part.get('text') for part in item.get('content', []))]:
                    if isinstance(text, str):
                        inspect_text(text, paths)
                if len(cache) < 20000:
                    cache[digest] = paths
                references.update(paths)
                count += 1
            return count
        except (sqlite3.Error,TypeError,AttributeError):
            check()
            return 0

    def inspect_rollout(log, references):
        if log is None:
            return 0
        try:
            info = safe_stat(log)
            token = (log,info.st_ino,info.st_size,info.st_mtime_ns)
            if token in cache:
                count, paths = cache[token]
                references.update(paths)
                return count
            if not stat.S_ISREG(info.st_mode):
                return 0
            count = 0
            with log.open(encoding='utf-8') as lines:
                for line in lines:
                    check()
                    if 'response_item' not in line:
                        continue
                    try:
                        event = json.loads(line)
                    except ValueError:
                        continue
                    message = event.get('payload', {})
                    if event.get('type') == 'response_item' and message.get('type') == 'message' and message.get('role') in ('user','assistant'):
                        for part in message.get('content', []):
                            inspect_text(part.get('text') or '', references)
                        count += 1
            if len(cache) < 20000:
                cache[token] = (count,references.copy())
            return count
        except (OSError, UnicodeError, TypeError, AttributeError):
            return 0

    chats = []
    try:
        for index,(thread, log, archived, title) in enumerate(project['logs']):
            check()
            report(70 + 20 * index / len(project['logs']))
            references = {}
            paths = set()
            history_count = inspect_history(thread, paths)
            # Cache rollout paths separately so deleted history cannot leak back.
            rollout_paths = set()
            log_count = inspect_rollout(log, rollout_paths)
            messages = max(history_count, log_count)
            paths.update(rollout_paths)
            mentions.update(paths)
            resolve(paths, references)
            unread_logs += not messages
            chat_files[thread] = references
            chats.append({'id':thread, 'title':title or '未命名对话', 'archived':archived,
                          'messages':messages, 'count':len(references),
                          'size':sum(files[key]['size'] for key in references)})
    finally:
        if history is not None:
            history.close()
    return files, {'mentions':mentions,'outside':outside,'skipped':skipped, 'unreadLogs':unread_logs, 'logs':len(chats),
                   'archivedLogs':sum(chat['archived'] for chat in chats), 'chats':chats, 'chatFiles':chat_files,
                   'time':datetime.now().strftime('%Y-%m-%d %H:%M:%S')}
