"""Reversible same-volume moves; the client never supplies filesystem paths."""
import json
import psutil
import os
import secrets
import stat
from datetime import datetime
from pathlib import Path
from time import monotonic


class RecoveryError(Exception):
    pass


def related_processes(path):
    # Open handles and working directories are clues, not proof of a lock.
    root = os.path.normcase(str(path)).rstrip(os.sep)
    found = []
    for proc in psutil.process_iter(['name','cwd','exe']):
        if proc.pid == os.getpid():
            continue
        try:
            paths = [proc.info['cwd'],proc.info['exe']]
            try:
                paths.extend(f.path for f in proc.open_files())
            except (psutil.Error,OSError):
                pass
            for item in paths:
                if not item:
                    continue
                current = os.path.normcase(item)
                if current == root or current.startswith(root+os.sep):
                    found.append(f"{proc.info['name'] or '未知程序'}（PID {proc.pid}） · {item}")
                    break
        except (psutil.Error,OSError):
            continue
        if len(found)>=5:
            break
    return found


def failure(stage, exc, path=None, destination=None, outcome=''):
    code = getattr(exc,'winerror',None)
    path = getattr(exc,'filename',None) or path
    destination = getattr(exc,'filename2',None) or destination
    reason = getattr(exc,'strerror',None) or str(exc)
    lines = [stage+'失败',outcome]
    if path:
        lines.append('路径　'+str(path))
    if destination:
        lines.append('目标　'+str(destination))
    lines.append((f'Windows 错误 {code} · ' if code else '')+reason)
    if code in (5,32,33,1224) and path:
        try:
            matches = related_processes(path)
        except Exception:
            matches = []
        lines.append('关联进程（可能占用）\n'+'\n'.join(matches) if matches else '未定位到关联进程。')
    if code in (32,33,1224):
        lines.append('请保存工作并关闭使用该路径的程序，再重试。')
    elif code == 5:
        lines.append('请检查源目录和目标目录的访问权限，并确认没有程序占用。')
    elif code in (2,3):
        lines.append('请确认路径仍存在，重新扫描后再试。')
    elif code in (80,183):
        lines.append('目标已存在，请核对同名文件。')
    elif code == 206:
        lines.append('路径过长，请缩短目录或文件名后重试。')
    elif code in (39,112):
        lines.append('请检查目标盘剩余空间。')
    elif code:
        lines.append('请根据系统提示检查路径后重试。')
    return RecoveryError('\n'.join(filter(None,lines)))


class Recovery:
    def __init__(self, directory, safe_stat, home, codex, work):
        self.base = directory / 'recovery'
        self.stat = safe_stat
        self.home = home
        self.codex = codex
        self.work = work.resolve()
        self.plans = {}
        self.records = {}
        if self.base.exists():
            self.stat(self.base)
            for path in self.base.glob('*.json'):
                record = json.loads(path.read_text('utf8'))
                if record['home'] == str(codex) and record['active']:
                    self.records[path.stem] = record

    def hidden(self):
        return {k for record in self.records.values() for k in record['ids']}

    def summary(self, query=''):
        result = []
        query = query.strip().casefold()
        for token, rec in self.records.items():
            moves = rec['moves']
            title = rec.get('title') or '、'.join(rec['names'])
            kind = rec.get('kind') or ('整个项目' if rec['ids'] else '历史记录')
            if query and query not in title.casefold() and not any(query in m['src'].casefold() for m in moves):
                continue
            total = rec.get('total')
            if total is None and all(m['size'] is not None for m in moves):
                total = sum(m['size'] for m in moves)
            result.append(dict(token=token,title=title,kind=kind,time=rec['time'],count=len(moves),
                               folders=sum(m['size'] is None for m in moves),total=total))
        return sorted(result,key=lambda r:r['time'],reverse=True)

    def allowed(self, path, external):
        protected = [self.home, self.work, self.base, self.codex, self.home/'AppData']
        protected += [Path(os.environ[k]) for k in ('SystemRoot','ProgramFiles','ProgramFiles(x86)','ProgramData','PUBLIC') if k in os.environ]
        if any(p.is_relative_to(path) for p in protected):
            return False
        if any(path.is_relative_to(p) for p in protected[2:]):
            return False
        if any(part.casefold() in ('$recycle.bin','system volume information','windows','windowsapps','recovery','boot','efi','program files','program files (x86)','programdata','appdata') for part in path.parts[1:2]):
            return False
        if path.is_relative_to(self.home):
            rel = path.relative_to(self.home)
            if len(rel.parts)<2 or rel.parts[0].startswith('.'):
                return False
            if external and rel.parts[0].casefold() not in ('downloads','documents','desktop','videos','pictures'):
                return False
        elif external or len(path.parts)<3 or path.is_relative_to(self.home.parent):
            return False
        return path.is_absolute() and '..' not in path.parts and ':' not in str(path)[2:]

    def prepare(self, inv, ids, catalog):
        if not isinstance(ids,list) or not ids or not all(isinstance(i,str) for i in ids):
            raise RecoveryError('请先选择项目。')
        ids = list(dict.fromkeys(ids))
        if any(k not in inv.results or k not in inv.catalog or
               not (inv.catalog[k]['roots'] or inv.catalog[k].get('chatOnly')) for k in ids):
            raise RecoveryError('项目尚未就绪。')
        if any('error' in inv.results[k][1] for k in inv.catalog):
            raise RecoveryError('有项目扫描失败，请重新扫描。')
        roots = [r for k in ids for r in catalog[k]['roots']]
        others = [r for k,p in catalog.items() if k not in ids for r in p['roots']]
        if any(r.is_relative_to(q) or q.is_relative_to(r) for r in roots for q in others):
            raise RecoveryError('项目目录与其他项目重叠，无法单独移除。')
        if any(not self.allowed(r,False) for r in roots):
            raise RecoveryError('包含受保护的目录，无法移除。')
        roots = sorted(set(roots),key=str)
        roots = [r for r in roots if not any(q in r.parents for q in roots)]
        outside = {}
        for k in ids:
            files,stats = inv.results[k]
            for key in stats['outside']:
                outside[key] = Path(files[key]['path'])
        shared = set()
        for k,(files,stats) in inv.results.items():
            if k in ids:
                continue
            shared.update(outside.keys() & files.keys())
            for refs in stats.get('chatFiles',{}).values():
                if any(Path(path).is_relative_to(r) for path in refs.values() for r in roots):
                    raise RecoveryError('其他项目或独立聊天正在引用该目录内的文件，已阻止移除。')
        sources = [(r,None) for r in roots]
        kept = 0
        for key,path in outside.items():
            if any(path.is_relative_to(r) for r in roots):
                continue
            if key in shared or not self.allowed(path,True) or any(path.is_relative_to(r) for r in others):
                kept += 1
                continue
            sources.append((path,key))
        if not sources:
            raise RecoveryError('没有可移入恢复区的独立聊天文件，共享和受保护的文件已跳过。')
        project_ids = [k for k in ids if not catalog[k].get('chatOnly')]
        kind = '整个项目' if len(project_ids)==len(ids) else ('混合批次' if project_ids else '独立聊天')
        included = {key for _,key in sources if key is not None}
        seen = set()
        total = 0
        for k in ids:
            files, stats = inv.results[k]
            for key, file in files.items():
                if key not in seen and (key not in stats['outside'] or key in included):
                    seen.add(key)
                    total += file['size']
        names = [catalog[k]['name'] for k in ids]
        return self.plan(sources,project_ids,names,kept,kind,'、'.join(names),total)

    def prepare_files(self,inv,project,paths,chat=None,*,bulk=False,category=""):
        if not bulk and (not isinstance(paths,list) or not 1<=len(paths)<=50 or not all(isinstance(p,str) for p in paths)):
            raise RecoveryError('请选择本页文件。')
        files,stats=inv.results[project]
        wanted=set() if bulk else set(paths)
        rows=stats['chatFiles'][chat].items() if chat else ((k,f['path']) for k,f in files.items())
        if bulk:
            keys={path:k for k,path in rows if not category or files[k]['category']==category}
        else:
            keys={path:k for k,path in rows if path in wanted}
        if not keys or (not bulk and set(keys)!=wanted):
            raise RecoveryError('文件列表已变化，请重新扫描。')
        selected=set(keys.values())
        shared=set()
        for k,(other,details) in inv.results.items():
            if k!=project:
                shared.update(selected.intersection(other))
            if k!=project and 'error' in details:
                raise RecoveryError('有项目无法核验，请重新扫描。')
        sources=[]
        warnings={}
        for raw,key in keys.items():
            path=Path(raw)
            external=not any(path.is_relative_to(r) for r in inv.catalog[project]['roots'])
            parts={x.casefold() for x in path.parts}
            risks=[]
            if parts & {'.git','.svn','.hg'}:
                risks.append('版本库内部文件，移除可能损坏仓库，导致历史版本无法读取')
            if key in shared:
                risks.append('多个项目使用此文件，移除可能影响其他项目')
            if parts & {'windows','program files','program files (x86)','appdata','programdata','node_modules','site-packages'}:
                risks.append('项目依赖或运行文件，移除可能导致构建或运行失败')
            if risks:
                warnings[raw]='；'.join(risks)
            if not self.allowed(path,external):
                raise RecoveryError('受保护的文件不能移除：'+path.name)
            if not bulk and self.stat(path).st_size!=files[key]['size']:
                raise RecoveryError('文件大小已变化，请完整核验后重试。')
            sources.append((path,key))
        info = inv.catalog[project]
        kind = '独立聊天' if info.get('chatOnly') else ('聊天文件' if chat else '项目文件')
        title = info['name']
        if chat:
            title += ' / ' + next((c['title'] for c in stats['chats'] if c['id']==chat),'未命名对话')
        elif category:
            title += ' · ' + category
        plan=self.plan(sources,[],[info['name']+' · '+str(len(sources))+' 个文件'],0,kind,title,None)
        for move in plan['moves']:
            if move['size']!=files[keys[move['src']]]['size']:
                raise RecoveryError('文件大小已变化，请完整核验后重试。')
            move['warning']=warnings.get(move['src'],'')
        return plan

    def plan(self,sources,ids,names,kept,kind,title,total):
        token = secrets.token_hex(16)
        moves = []
        for path,key in sources:
            info = self.stat(path)
            if not info.st_ino or info.st_file_attributes & stat.FILE_ATTRIBUTE_SYSTEM:
                raise RecoveryError('包含系统文件或无法核验的路径。')
            if key is None:
                if not stat.S_ISDIR(info.st_mode):
                    raise RecoveryError('项目目录已改变。')
            elif key != (info.st_dev,info.st_ino) or not stat.S_ISREG(info.st_mode):
                raise RecoveryError('关联文件已变化，请重新扫描。')
            vault = self.base if self.base.drive.lower()==path.drive.lower() else path.parent
            dest = vault / ('.codex-recovery-'+token+'-'+str(len(moves)))
            moves.append(dict(src=str(path),dst=str(dest),identity=[info.st_dev,info.st_ino],
                              size=info.st_size if key is not None else None,mtime=info.st_mtime_ns))
        record = dict(kind=kind,title=title,total=total,home=str(self.codex),active=True,ids=ids,names=names,
                      moves=moves,time=datetime.now().strftime('%Y-%m-%d %H:%M:%S'))
        self.plans = {token:(monotonic(),record)}
        return dict(token=token,moves=moves,kept=kept)

    def save(self, token, record):
        self.base.mkdir(parents=True,exist_ok=True)
        self.stat(self.base)
        tmp = self.base / (secrets.token_hex(16)+'.tmp')
        with tmp.open('x',encoding='utf8') as f:
            json.dump(record,f,ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        tmp.replace(self.base/(token+'.json'))

    def apply(self, inv, token, restore):
        if restore:
            record = self.records[token]
        else:
            started,record = self.plans.pop(token)
            if monotonic()-started>300:
                raise RecoveryError('确认已过期，请重新选择。')
        pending = []
        for move in record['moves']:
            src,dst = Path(move['src']),Path(move['dst'])
            if restore:
                src,dst = dst,src
                if not os.path.lexists(src) and os.path.lexists(dst):
                    info = self.stat(dst)
                    if [info.st_dev,info.st_ino]==move['identity']:
                        continue
            if os.path.lexists(dst):
                raise RecoveryError(f'目标路径已存在，未覆盖任何文件。\n目标　{dst}')
            info = self.stat(src)
            if [info.st_dev,info.st_ino]!=move['identity'] or (not restore and info.st_mtime_ns!=move['mtime']):
                raise RecoveryError(f'文件或目录已改变，请重新扫描后核对。\n路径　{src}')
            pending.append((src,dst,move))
        if not restore:
            try:
                self.save(token,record)
            except OSError as exc:
                raise failure('保存恢复记录',exc,self.base,outcome='未移动文件。') from exc
            self.records[token]=record
            for k in record['ids']:
                if k in inv.watchers:
                    inv.watchers.pop(k).close()
        done = []
        try:
            for src,dst,move in pending:
                stage,origin,target='核验目标目录',dst.parent,None
                self.stat(dst.parent)
                stage,origin='核验源路径',src
                info = self.stat(src)
                if [info.st_dev,info.st_ino]!=move['identity']:
                    raise RecoveryError('文件已变化。')
                stage,target=('恢复原路径' if restore else '移入恢复区'),dst
                src.rename(dst)  # Windows rename fails if the target already exists.
                done.append((src,dst))
            if restore:
                stage,origin,target='更新恢复记录',self.base,None
                self.save(token,dict(record,active=False,moves=[],names=[],ids=[],title=''))
                del self.records[token]
        except (OSError,RecoveryError) as exc:
            outcome = f'已回退 {len(done)} 个路径。' if done else '本次未移动任何路径。'
            for old,new in reversed(done):
                try:
                    new.rename(old)
                except OSError as rollback:
                    detail = failure('回退',rollback,new,old,'回退未完成，记录已保留，请在恢复区核对。')
                    raise RecoveryError(f'{detail}\n{failure(stage,exc,origin,target)}') from rollback
            if not restore:
                try:
                    self.save(token,dict(record,active=False,moves=[],names=[],ids=[],title=''))
                except OSError as write_error:
                    detail = failure('更新恢复记录',write_error,self.base,'',outcome)
                    raise RecoveryError(f'{detail}\n{failure(stage,exc,origin,target)}') from write_error
                del self.records[token]
            raise failure(stage,exc,origin,target,outcome) from exc
        self.plans.clear()
