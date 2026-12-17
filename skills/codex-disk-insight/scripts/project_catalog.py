"""Local configuration and read-only thread discovery."""
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
from contextlib import closing

from project_recovery import RecoveryError

WORK = Path(__file__).parent
HOME = Path.home()
CODEX = Path(os.environ.get('CODEX_HOME') or HOME / '.codex').expanduser().resolve()
DATA = Path(os.environ['LOCALAPPDATA']) / 'CodexDiskInsight' / hashlib.sha256(str(CODEX).casefold().encode()).hexdigest()[:16]
REPARSE = stat.FILE_ATTRIBUTE_REPARSE_POINT | stat.FILE_ATTRIBUTE_OFFLINE


def local_path(raw):
    if not isinstance(raw, str) or '\x00' in raw:
        return None
    if raw.startswith('\\\\?\\'):
        raw = raw[4:]
    path = Path(raw)
    return path if re.fullmatch(r'[A-Za-z]:\\', path.anchor) and '..' not in path.parts else None

def safe_stat(path):
    for parent in reversed(path.parents):
        if parent.lstat().st_file_attributes & REPARSE:
            raise OSError('Linked parent')
    info = path.lstat()
    if info.st_file_attributes & REPARSE:
        raise OSError('Linked file')
    return info


def thread_rows(warnings,check):
    candidates = sorted((p for p in CODEX.glob('state_*.sqlite') if p.stem[6:].isdigit()),
                        key=lambda p:int(p.stem[6:]),reverse=True)
    columns = ['id','project_id','rollout_path','cwd','archived','title']
    for database in candidates:
        try:
            safe_stat(database)
            with closing(sqlite3.connect(database.as_uri()+'?mode=ro',uri=True,timeout=3)) as conn:
                conn.set_progress_handler(check,2000)
                conn.execute("PRAGMA trusted_schema=OFF")
                names = {r[1] for r in conn.execute('PRAGMA table_info(threads)')}
                if 'id' not in names or not names.intersection({'project_id','cwd','rollout_path'}):
                    continue
                if database!=candidates[0] or not set(columns)<=names:
                    warnings.append('聊天索引字段不完整，部分关联或归档状态可能缺失。')
                fields = ','.join(c if c in names else 'NULL' for c in columns)
                return conn.execute('SELECT '+fields+' FROM threads').fetchall()
        except (sqlite3.Error,OSError):
            check()
            continue
    warnings.append('未找到可读取的聊天索引。')
    return []


def project_catalog(warnings=None,check=lambda:None):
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
    rows=thread_rows(warnings,check)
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
        check()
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
