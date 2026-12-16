"""Local Codex inventory and reversible project operations."""
from contextlib import closing
import json
import hashlib
import ctypes
import logging
from concurrent.futures import ThreadPoolExecutor
import win_inventory as win
import project_activity
from project_recovery import Recovery, RecoveryError, failure
import os
import re
import sqlite3
import stat
import subprocess
from time import monotonic
import threading
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

WORK = Path(__file__).parent
HOME = Path.home()
CODEX = Path(os.environ.get('CODEX_HOME') or HOME / '.codex').expanduser().resolve()
DATA = Path(os.environ['LOCALAPPDATA']) / 'CodexDiskInsight' / hashlib.sha256(str(CODEX).casefold().encode()).hexdigest()[:16]
MEDIA = {'.mp4','.mov','.mkv','.avi','.webm','.wav','.mp3','.flac','.aac','.png','.jpg','.jpeg','.webp','.gif','.m4a'}
ENGINEERING = {'.prproj','.drp','.aep','.fcpxml','.blend','.kdenlive','.mlt'}
CACHE = {'cache','cacheclip','media cache','media cache files','render_cache','proxy','proxies','optimized media'}
REFERENCES = re.compile(r"""[`"'<]((?:[A-Za-z]:[/\\])[^\r\n`"'<>]+)[`"'>]|\]\(<?([A-Za-z]:[/\\][^\r\n)<>]+)>?\)|(?<!\w)([A-Za-z]:[/\\][^\s`"'<>|]+)""")
REPARSE = stat.FILE_ATTRIBUTE_REPARSE_POINT | stat.FILE_ATTRIBUTE_OFFLINE


def local_path(raw):
    if not isinstance(raw, str) or '\x00' in raw:
        return None
    if raw.startswith('\\\\?\\'):
        raw = raw[4:]
    path = Path(raw)
    return path if re.fullmatch(r'[A-Za-z]:\\', path.anchor) and '..' not in path.parts else None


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


def safe_stat(path):
    for parent in reversed(path.parents):
        if parent.lstat().st_file_attributes & REPARSE:
            raise OSError('Linked parent')
    info = path.lstat()
    if info.st_file_attributes & REPARSE:
        raise OSError('Linked file')
    return info


def thread_rows(warnings):
    candidates = sorted((p for p in CODEX.glob('state_*.sqlite') if p.stem[6:].isdigit()),
                        key=lambda p:int(p.stem[6:]),reverse=True)
    columns = ['id','project_id','rollout_path','cwd','archived','title']
    for database in candidates:
        try:
            safe_stat(database)
            with closing(sqlite3.connect(database.as_uri()+'?mode=ro',uri=True,timeout=3)) as conn:
                conn.execute("PRAGMA trusted_schema=OFF")
                names = {r[1] for r in conn.execute('PRAGMA table_info(threads)')}
                if 'id' not in names or not names.intersection({'project_id','cwd','rollout_path'}):
                    continue
                if database!=candidates[0] or not set(columns)<=names:
                    warnings.append('聊天索引字段不完整，部分关联或归档状态可能缺失。')
                fields = ','.join(c if c in names else 'NULL' for c in columns)
                return conn.execute('SELECT '+fields+' FROM threads').fetchall()
        except (sqlite3.Error,OSError):
            continue
    warnings.append('未找到可读取的聊天索引。')
    return []


def project_catalog(warnings=None):
    strict = warnings is None
    if strict:
        warnings=[]
    try:
        state=json.loads((CODEX/'.codex-global-state.json').read_text(encoding='utf-8-sig'))
        if not isinstance(state,dict):
            raise ValueError()
    except (OSError,ValueError):
        state={}
    def mapping(key):
        value=state.get(key)
        if not isinstance(value,dict):
            warnings.append('项目配置不完整。')
            return {}
        return value
    projects=mapping('local-projects')
    assignments=mapping('thread-project-assignments')
    rows=thread_rows(warnings)
    reverse = state.get('app-server-project-id-by-legacy-project-id-by-host', {})
    if not isinstance(reverse,dict):
        reverse={}
        warnings.append("项目别名无法读取。")
    aliases = {value: key for mapping in reverse.values() if isinstance(mapping, dict)
               for key, value in mapping.items() if isinstance(value, str)}
    catalog = {}
    for key, project in projects.items():
        if not isinstance(project,dict) or not isinstance(project.get('rootPaths'),list):
            warnings.append('已跳过不兼容的项目配置。')
            continue
        roots = [p for raw in project['rootPaths'] if (p := local_path(raw)) and p.parent != p and p != HOME and (not p.is_relative_to(CODEX) or p.is_relative_to(CODEX/'.chatgpt-projects')) and not p.is_relative_to(DATA)]
        if len(roots)!=len(project['rootPaths']) or not isinstance(project.get('name'),(str,type(None))):
            warnings.append('部分项目路径不受支持。')
        if roots and isinstance(project.get('name'),(str,type(None))):
            catalog[key] = {'name':project.get('name') or roots[0].name, 'roots':roots, 'logs':[]}
    unassigned = {'name':'未归入项目的聊天', 'roots':[], 'logs':[], 'chatOnly':True}
    for thread, project_id, rollout, cwd, archived, title in rows:
        if not isinstance(thread,str) or not isinstance(project_id,(str,type(None))) or not isinstance(title,(str,type(None))):
            warnings.append('部分聊天记录格式异常。')
            continue
        assignment = assignments.get(thread, {})
        if not isinstance(assignment,dict) or not isinstance(assignment.get('projectId'),(str,type(None))):
            warnings.append('部分聊天归属无法读取。')
            assignment = {}
        key = assignment.get('projectId') or aliases.get(project_id, project_id)
        if key not in catalog and (folder := local_path(cwd)):
            matches = [(len(root.parts), k) for k, project in catalog.items()
                       for root in project['roots'] if folder.is_relative_to(root)]
            key = max(matches)[1] if matches else None
        log = local_path(rollout)
        if log and not any(log.is_relative_to(CODEX / name) for name in ('sessions','archived_sessions')):
            log = None
        catalog.get(key, unassigned)['logs'].append((thread, log, bool(archived), title))
    if unassigned['logs']:
        catalog['unassigned-chats'] = unassigned
    if warnings and strict:
        raise RecoveryError('数据兼容性检查未通过，当前仅可浏览。')
    return catalog


def scan_project(project, previous=None, cache=None, verify=False, report=lambda value: None, expected=0, recovered=()):
    cache = {} if cache is None else cache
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
    else:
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
            raw = next(value for value in match.groups() if value)
            path = local_path(raw.rstrip('.,;:，。；'))
            if path is None:
                continue
            paths.add(path)

    def resolve(paths, references):
        for path in sorted(paths):
            if path not in resolved_paths:
                resolved_paths[path] = resolve_reference(path)
            key = resolved_paths[path]
            if key is not None:
                references.setdefault(key, str(path))

    history = None
    try:
        histories=sorted((p for p in CODEX.glob('thread_history_*.sqlite') if p.stem[15:].isdigit()),
                         key=lambda p:int(p.stem[15:]),reverse=True)
        if histories:
            safe_stat(histories[0])
            history = sqlite3.connect(histories[0].as_uri() + '?mode=ro', uri=True, timeout=3)
            history.execute('PRAGMA trusted_schema=OFF')
    except (OSError,sqlite3.Error):
        if history is not None:
            history.close()
        history=None

    def inspect_history(thread, references):
        if history is None:
            return 0
        try:
            rows = history.execute(
                "SELECT item_json FROM thread_items WHERE thread_id=? AND item_type IN ('agentMessage','userMessage')",
                (thread,))
            count = 0
            for (raw,) in rows:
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
                cache[digest] = paths
                references.update(paths)
                count += 1
            return count
        except (sqlite3.Error,TypeError,AttributeError):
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
            cache[token] = (count,references.copy())
            return count
        except (OSError, UnicodeError, TypeError, AttributeError):
            return 0

    chats = []
    try:
        for index,(thread, log, archived, title) in enumerate(project['logs']):
            report(70 + 20 * index / len(project['logs']))
            references = {}
            paths = set()
            messages = inspect_history(thread, paths) or inspect_rollout(log, paths)
            resolve(paths, references)
            unread_logs += not messages
            chat_files[thread] = references
            chats.append({'id':thread, 'title':title or '未命名对话', 'archived':archived,
                          'messages':messages, 'count':len(references),
                          'size':sum(files[key]['size'] for key in references)})
    finally:
        if history is not None:
            history.close()
    return files, {'outside':outside,'skipped':skipped, 'unreadLogs':unread_logs, 'logs':len(chats),
                   'archivedLogs':sum(chat['archived'] for chat in chats), 'chats':chats, 'chatFiles':chat_files,
                   'time':datetime.now().strftime('%Y-%m-%d %H:%M:%S')}


def directory_treemap(files, roots, trail=(), offset=0, *, overview=False):
    """Project the scanned files into a size-conserving, bounded treemap page."""
    levels = 2 if overview else 6
    page_size = 6 if overview else 24
    node_budget = 48 if overview else 420
    child_limit = 6 if overview else 48
    # Longest prefix first handles nested project roots. Match complete directory segments.
    prefixes = [(str(root), os.path.normcase(str(root)).rstrip(os.sep) + os.sep)
                for root in sorted(roots, key=lambda root:-len(root.parts))]
    tree = {}
    for file in files.values():
        if not file['size']:
            continue
        path = file['path']
        normalized = os.path.normcase(path)
        for root, prefix in prefixes:
            if normalized.startswith(prefix):
                parts = tuple(path[len(root.rstrip(os.sep)) + 1:].split(os.sep))
                if len(roots) > 1:
                    parts = (root, *parts)
                break
        else:
            parts = ('项目外引用', *Path(path).parts)
        if parts[:len(trail)] != trail:
            continue
        parts = parts[len(trail):]
        branch = tree
        for index, name in enumerate(parts[:levels]):
            item = branch.get(name)
            if item is None:
                directory = index + 1 < len(parts)
                item = branch[name] = {'name':name, 'value':0, 'directory':directory}
                if not directory:
                    item['path'] = path
            item['value'] += file['size']
            if index + 1 < min(levels, len(parts)):
                branch = item.setdefault('branches', {})

    def sorted_nodes(branch):
        return sorted(branch.values(), key=lambda item:(-item['value'], item['name'].casefold(), item['name']))

    def preview(item, budget):
        branch = item.pop('branches', None)
        if not branch or budget < 3:
            return item
        ordered = sorted_nodes(branch)
        count = min(len(ordered), child_limit, budget - 1)
        if count < len(ordered):
            count = min(count, budget - 2)
        children = ordered[:count]
        hidden = item['value'] - sum(child['value'] for child in children)
        extra = budget - 1 - count - bool(hidden)
        item['children'] = [preview(child, 1 + extra * child['value'] // item['value'])
                            for child in children]
        if hidden:
            item['children'].append({'name':'其余条目', 'value':hidden, 'remainder':True})
        return item

    rows = sorted_nodes(tree)
    total = sum(item['value'] for item in rows)
    page = rows[offset:offset + page_size]
    page_value = sum(item['value'] for item in page)
    available = node_budget - len(page)
    return {'items':[preview(item, 1 + available * item['value'] // page_value) for item in page],
            'count':len(rows), 'total':total, 'rest':total - page_value}


class Inventory:
    def __init__(self):
        self.lock = threading.RLock()
        self.results = {}
        self.catalog = {}
        self.pool = ThreadPoolExecutor(max_workers=3)
        self.messages = {}
        self.started = self.finished = 0
        self.completed = self.failed = self.job_count = 0
        self.active_name = None
        self.warning = ""
        self.running = False

        self.watchers = {}
        self.summary = {}
        self.total = 0
        self.snapshot = DATA / 'overview.json'
        self.recovery = Recovery(self.snapshot.parent,safe_stat,HOME,CODEX,WORK)
        self.old = {}
        try:
            data = json.loads(self.snapshot.read_text('utf8'))
            if data.get('home') == str(CODEX):
                self.old = data['summary']
                self.total = data['total']
        except (OSError, ValueError, KeyError, AttributeError):
            pass

    def batch(self, action, payload):
        with self.lock:
            if self.running:
                raise RecoveryError('请等扫描完成后再操作。')
            if action != 'restore':
                catalog = project_catalog()
                active = {k:p for k,p in catalog.items() if k not in self.recovery.hidden()}
                if active != self.catalog:
                    raise RecoveryError('项目或聊天记录发生变化，请重新扫描后再试。')
            if action == 'preview-all-files':
                key=payload['id']
                category=payload['category']
                if category not in ('','媒体','库','缓存','其他') or (payload.get('chat') and category):
                    raise RecoveryError('分类已变化，请重试。')
                plan=self.recovery.prepare_files(self,key,None,payload.get('chat'),bulk=True,category=category)
                moves=plan['moves']
                if len(moves)!=payload['count']:
                    self.recovery.plans.pop(plan['token'],None)
                    raise RecoveryError('文件数量已变化，请刷新后重试。')
                return dict(token=plan['token'],count=len(moves),total=sum(m['size'] for m in moves),
                            risks=list(dict.fromkeys(m['warning'] for m in moves if m['warning'])),
                            risky=sum(bool(m['warning']) for m in moves),moves=moves[:50])
            if action == 'preview-files':
                plan=self.recovery.prepare_files(self,payload['id'],payload['paths'],payload.get('chat'))
                return plan
            if action == 'preview':
                plan=self.recovery.prepare(self,payload['ids'],catalog)
                return plan
            if payload.get('confirmed') is not True or action not in ('remove','restore'):
                raise RecoveryError('请先核对并确认。')
            if action == 'restore':
                tokens = payload.get('tokens',[payload.get('token')])
                if not isinstance(tokens,list) or not tokens or not all(isinstance(t,str) for t in tokens):
                    raise RecoveryError('请选择恢复记录。')
                tokens = list(dict.fromkeys(tokens))
                records = self.recovery.records
                if any(t not in records for t in tokens):
                    raise RecoveryError('恢复记录已变化，请重新打开恢复区。')
                # Restore parent project directories before previously removed contents.
                tokens.sort(key=lambda t:(bool(records[t]['ids']),records[t]['time']),reverse=True)
                failed = []
                for token in tokens:
                    record = records[token]
                    try:
                        self.recovery.apply(self,token,True)
                    except (RecoveryError,OSError) as exc:
                        detail = failure('恢复',exc) if isinstance(exc,OSError) else exc
                        failed.append(dict(title=record.get('title') or '、'.join(record['names']),message=str(detail)))
                restored = len(tokens)-len(failed)
                if restored:
                    self.scan(refresh=True)
                return dict(restored=restored,failed=failed)
            self.recovery.apply(self,payload['token'],False)
            self.scan(refresh=True)
            return {'ok':True}

    def scan(self, key=None, refresh=False, full=False):
        with self.lock:
            if not self.running and (not self.started or refresh):
                self.recovery.plans.clear()
                self.started = monotonic()
                hidden = self.recovery.hidden()
                warnings=[]
                catalog = {k:p for k,p in project_catalog(warnings).items() if k not in hidden}
                self.warning = ('只读模式 · '+''.join(dict.fromkeys(warnings))+' 请检查 CODEX_HOME 或更新 Skill。') if warnings else ''
                if refresh and key is not None and key not in catalog:
                    raise KeyError()
                selected = list(catalog) if key is None or not self.catalog else [key]
                for k in list(self.catalog):
                    if k not in catalog or catalog[k]['roots'] != self.catalog[k]['roots']:
                        self.messages.pop(k,None)
                        self.results.pop(k,None)
                        self.summary.pop(k,None)
                        if k in self.watchers:
                            self.watchers.pop(k).close()
                        if k in catalog and k not in selected:
                            selected.append(k)
                self.catalog = catalog
                if set(self.old) != set(catalog):
                    self.old = {}
                if key in selected:
                    selected.remove(key)
                    selected.insert(0,key)
                self.completed = self.failed = 0
                self.parts = dict.fromkeys(selected,0)
                self.job_count = len(selected)
                self.running = True
                threading.Thread(target=self.worker,args=(selected,full),daemon=True).start()
            summary = []
            for k, project in self.catalog.items():
                stats = self.summary.get(k, self.old.get(k,{}))
                summary.append({'id':k,'name':project['name'],'count':0,'size':0,
                                'chatOnly':project.get('chatOnly',False),
                                'roots':[str(p) for p in project['roots']], 'ready':k in self.results,
                                'cached':k not in self.results and bool(stats), **stats})
            return {'warning':self.warning,'recoveryCount':len(self.recovery.records),'projects':sorted(summary,key=lambda item:-item['size']), 'running':self.running,
                    'progress':{'percent':min(99,int(sum(self.parts.values())/max(1,self.job_count))) if self.running else 100,'count':self.job_count,'done':self.completed,'failed':self.failed,
                                'current':self.active_name,'seconds':round((monotonic() if self.running else self.finished)-self.started,1)},
                    'total':self.total, 'snapshot':self.running and bool(self.old)}

    def worker(self, selected, full):
        active = {}
        def run(key):
            project = self.catalog[key]
            with self.lock:
                active[key] = project['name']
                self.active_name = '、'.join(active.values())
            try:
                watcher = self.watchers.get(key)
                reuse = not full and watcher and watcher.clean(project['roots'])
                previous = self.results.get(key) if reuse else None
                if previous is None:
                    if watcher:
                        watcher.close()
                    self.watchers[key] = win.Changes(project['roots'])
                if full:
                    self.messages.pop(key,None)
                def report(percent):
                    with self.lock:
                        self.parts[key] = percent
                expected = self.summary.get(key,self.old.get(key,{})).get('count',0)
                files, stats = scan_project(project, previous, self.messages.setdefault(key,{}), full, report, expected, [m for rec in self.recovery.records.values() for m in rec["moves"]])
                report(90)
                if previous and stats['outside']==previous[1]['outside'] and all(files[k]==previous[0][k] for k in stats['outside']):
                    stats['preview'] = previous[1]['preview']
                else:
                    overview = directory_treemap(files, project['roots'], overview=True)
                    stats['preview'] = overview['items']
                    if overview['rest']:
                        stats['preview'].append({'name':'其余条目','value':overview['rest'],'remainder':True})
                brief = {k:v for k,v in stats.items() if k not in ('chats','chatFiles','outside')}
                brief.update(count=len(files),size=sum(f['size'] for f in files.values()))
            except Exception:
                logging.exception('Project scan failed')
                if key in self.watchers:
                    self.watchers.pop(key).close()
                files, stats = {}, {'error':'无法扫描此项目。'}
                brief = dict(stats,count=0,size=0)
            with self.lock:
                self.results[key] = files, stats
                self.summary[key] = brief
                self.parts[key] = 100
                self.completed += 1
                self.failed += int('error' in stats)
                active.pop(key)
                self.active_name = '、'.join(active.values()) or '汇总'


        list(self.pool.map(run,selected))
        combined = {}
        for k in self.catalog:
            if k in self.results:
                combined.update(self.results[k][0])
        total = sum(f['size'] for f in combined.values())
        saved = {k:{n:v[n] for n in ('count','size','logs') if n in v} for k,v in self.summary.items()}
        try:
            self.snapshot.parent.mkdir(parents=True,exist_ok=True)
            tmp = self.snapshot.with_suffix('.tmp')
            tmp.write_text(json.dumps(dict(home=str(CODEX),total=total,summary=saved)),encoding='utf8')
            tmp.replace(self.snapshot)
        except OSError:
            logging.warning('Summary not saved')
        with self.lock:
            self.total = total
            self.old = saved
            self.running = False
            self.finished = monotonic()
            self.active_name = None

    def details(self, key, offset, category):
        with self.lock:
            files = self.results[key][0].values()
            groups = {}
            for file in files:
                group = groups.setdefault(file['category'], {'size':0,'count':0})
                group['size'] += file['size']
                group['count'] += 1
            rows = sorted((f for f in files if not category or f['category'] == category),
                          key=lambda f:(-f['size'], f['path']))
            return {'groups':groups, 'files':rows[offset:offset + 50], 'count':len(rows), 'chats':self.results[key][1].get('chats',[])}

    def treemap(self, key, trail, offset, category=""):
        with self.lock:
            files = self.results[key][0]
            roots = self.catalog[key]['roots']
        if category:
            files = {k:f for k,f in files.items() if f["category"] == category}
        return directory_treemap(files, roots, trail, offset)

    def chat_details(self, key, chat, offset):
        with self.lock:
            files, stats = self.results[key]
            references = stats['chatFiles'][chat]
            rows = sorted(references, key=lambda ref:(-files[ref]['size'], references[ref]))
            return {'count':len(rows), 'files':[
                {**files[ref], 'path':references[ref], 'name':Path(references[ref]).name}
                for ref in rows[offset:offset + 50]]}

    def open_folder(self, key, path):
        with self.lock:
            files, stats = self.results[key]
            known = any(f['path'] == path for f in files.values()) or any(
                path in refs.values() for refs in stats.get('chatFiles', {}).values())
        if not known:
            raise KeyError()
        target = Path(path)
        safe_stat(target)
        subprocess.Popen([str(Path(os.environ['SystemRoot']) / 'explorer.exe'), str(target.parent)])
        return {}


class Handler(BaseHTTPRequestHandler):
    def send_body(self, status, content, mime='application/json'):
        self.send_response(status)
        self.send_header('Content-Type', mime + '; charset=utf-8')
        self.send_header('Cache-Control','no-store')
        self.send_header('Content-Length',str(len(content)))
        self.end_headers()
        try:
            self.wfile.write(content)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_GET(self):
        path = self.path.split('?',1)[0]
        if path == '/vendor/echarts.min.js':
            self.send_body(200, (WORK / 'vendor' / 'echarts.min.js').read_bytes(), 'text/javascript')
            return
        if path != '/':
            self.send_error(404)
            return
        html = (WORK / 'project_dashboard.html').read_text(encoding='utf-8')
        css = (WORK / 'studio.css').read_text(encoding='utf-8')
        icons = json.loads((WORK / 'lucide-icons.json').read_text(encoding='utf-8'))
        license_text = (WORK / 'lucide-LICENSE').read_text(encoding='utf-8')
        html = html.replace('__STYLE__',css).replace('__ICONS__',json.dumps(icons['icons']))
        self.send_body(200, ('<!--\n' + license_text + '\n-->\n' + html).encode(), 'text/html')

    def do_POST(self):
        port = self.server.server_port
        host = self.headers.get('Host')
        if host not in (f'127.0.0.1:{port}', f'localhost:{port}') or self.headers.get('Origin') != f'http://{host}':
            self.send_error(403)
            return
        try:
            length = int(self.headers.get('Content-Length',0))
            if not 0 < length < (262144 if self.path=='/api/project-batch' else 8192):
                raise ValueError()
            payload = json.loads(self.rfile.read(length))
            inventory = self.server.inventory
            key = payload.get('id')
            if self.path in ('/api/project-batch','/api/project-process') and (inventory.warning or not inventory.started):
                raise RecoveryError('当前仅可浏览，请检查 Codex 数据格式并重新扫描。')
            if self.path == '/api/projects':
                result = inventory.scan(key, payload.get('refresh') is True, payload.get('full') is True)
            elif self.path == '/api/project-recovery':
                with inventory.lock:
                    if 'token' in payload:
                        moves = inventory.recovery.records[payload['token']]['moves']
                        offset = payload.get('offset',0)
                        if type(offset) is not int or offset < 0:
                            raise ValueError()
                        result = dict(paths=[m['src'] for m in moves[offset:offset+50]],count=len(moves))
                    else:
                        result = inventory.recovery.summary(payload.get('query',''))
            elif self.path == '/api/project-process':
                result = project_activity.project_process(inventory.catalog,payload)
            elif self.path == '/api/project-activity':
                result = project_activity.signals(inventory.catalog)
            elif self.path == '/api/project-batch':
                result = inventory.batch(payload['action'],payload)
            elif self.path == '/api/project-files':
                offset = payload.get('offset',0)
                if type(offset) is not int or offset < 0:
                    raise ValueError()
                result = inventory.details(key, offset, payload.get('category',''))
            elif self.path == '/api/project-treemap':
                trail = payload.get('trail', [])
                offset = payload.get('offset', 0)
                if not isinstance(trail, list) or not all(isinstance(part, str) for part in trail):
                    raise ValueError()
                if type(offset) is not int or offset < 0:
                    raise ValueError()
                result = inventory.treemap(key, tuple(trail), offset, payload.get('category',''))
            elif self.path == '/api/chat-files':
                offset = payload.get('offset',0)
                if type(offset) is not int or offset < 0:
                    raise ValueError()
                result = inventory.chat_details(key, payload['chat'], offset)
            elif self.path == '/api/project-open':
                result = inventory.open_folder(key, payload['path'])
            else:
                self.send_error(404)
                return
            status = 200
        except RecoveryError as exc:
            status, result = 409, {'message':str(exc)}
        except OSError as exc:
            message = str(failure('核对恢复操作',exc)) if self.path=='/api/project-batch' else '无法读取本地项目或文件，请重新扫描后重试。'
            status, result = 400, {'message':message}
        except (ValueError, KeyError, AttributeError, TypeError, sqlite3.Error):
            status, result = 400, {'message':'无法读取本地项目或文件，请重新扫描后重试。'}
        self.send_body(status, json.dumps(result, ensure_ascii=False).encode())


