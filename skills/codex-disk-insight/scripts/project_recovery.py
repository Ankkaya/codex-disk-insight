"""Reversible same-volume moves; the client never supplies filesystem paths."""
import json
from contextlib import suppress
import psutil
import win_inventory as win
import win_recycle
import os
import secrets
import stat
from datetime import datetime
from pathlib import Path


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
        self.delete_preview = None
        self.records = {}
        self.invalid = 0
        if self.base.exists():
            self.stat(self.base)
            for path in self.base.glob('*.json'):
                try:
                    self.stat(path)
                    record = json.loads(path.read_text('utf8'))
                    if not isinstance(record['home'], str) or type(record['active']) is not bool:
                        raise ValueError()
                    if record['home'] != str(codex) or not record['active']:
                        continue
                    self.validate_record(record, path.stem)
                    if 'deleting' in record:
                        self.finish_delete(path.stem, record)
                    else:
                        self.records[path.stem] = record
                except (OSError, ValueError, KeyError, TypeError, RecursionError):
                    self.invalid += 1

    def validate_record(self, record, token):
        """Recognize legacy 0.0.1 records and the current manifest schema."""
        if record.get('schema', 1) not in (1,2) or not isinstance(record['time'], str):
            raise ValueError()
        for field in ('names', 'ids'):
            if not isinstance(record[field], list) or not all(isinstance(x, str) for x in record[field]):
                raise ValueError()
        for field in ('title', 'kind'):
            if not isinstance(record.get(field, ''), str):
                raise ValueError()
        if record.get('total') is not None and type(record['total']) is not int:
            raise ValueError()
        if not isinstance(record['moves'], list) or not record['moves']:
            raise ValueError()
        slots = set()
        for i, move in enumerate(record['moves']):
            if record.get('schema') == 2:
                i = move['slot']
                if type(i) is not int or i < 0 or i in slots:
                    raise ValueError()
            slots.add(i)
            src, dst = Path(move['src']), Path(move['dst'])
            if any(chr(0) in str(p) for p in (src, dst)) or not self.allowed(src, False):
                raise ValueError()
            vault = self.base if self.base.drive.lower() == src.drive.lower() else src.parent
            if not src.is_absolute() or '..' in src.parts or dst != vault / f'.codex-recovery-{token}-{i}':
                raise ValueError()
            ident = move['identity']
            if not isinstance(ident, list) or len(ident) != 2 or not all(type(x) is int for x in ident):
                raise ValueError()
            if move['size'] is not None and type(move['size']) is not int:
                raise ValueError()

        if 'deleting' in record:
            indices = record['deleting']
            if (not isinstance(indices,list) or not indices or
                    any(type(i) is not int or not 0 <= i < len(record['moves'])
                        for i in indices)):
                raise ValueError()

    @staticmethod
    def bin_path(move):
        # Never stage at the original path. A separate parent for each slot
        # lets Windows display the original name, even for duplicate names.
        vault = Path(move['dst'])
        return vault.with_name(vault.name + '.bin') / Path(move['src']).name

    def check_recycle_file(self, move, path):
        if move['size'] is None:
            raise RecoveryError('要将目录移到回收站，请在列表中选择整条记录。')
        info = self.stat(path)
        if (not stat.S_ISREG(info.st_mode) or info.st_file_attributes & stat.FILE_ATTRIBUTE_SYSTEM
                or [info.st_dev,info.st_ino] != move['identity']
                or info.st_size != move['size'] or info.st_mtime_ns != move.get('mtime')):
            raise RecoveryError('恢复区文件已变化或无法核验，已取消移到回收站。')

    def directory_snapshot(self, move, check=lambda:None, *, root=None):
        root = root or Path(move['dst'])
        entries = []
        stack = [root]
        while stack:
            check()
            path = stack.pop()
            info = self.stat(path)
            folder = stat.S_ISDIR(info.st_mode)
            identity = [info.st_dev,info.st_ino]
            if (not info.st_ino or info.st_file_attributes & stat.FILE_ATTRIBUTE_SYSTEM
                    or (path == root and (not folder or identity != move['identity']))
                    or (path != root and path.name.casefold().startswith('.codex-recovery-'))
                    or not (folder or stat.S_ISREG(info.st_mode))):
                raise RecoveryError('目录含受保护的内容或身份已改变，无法移到回收站。')
            entries.append((path.relative_to(root),identity,None if folder else info.st_size,info.st_mtime_ns))
            if folder:
                stack.extend(sorted(path.iterdir(),key=lambda child:child.name))
        return entries

    def check_recycle_target(self, move, trees, path):
        if move['size'] is None:
            if self.directory_snapshot(move,root=path) != trees[move['dst']]:
                raise RecoveryError('目录内容已变化，已取消移到回收站，请重新核对。')
        else:
            self.check_recycle_file(move,path)

    def recycle_move(self, move, trees):
        path = Path(move['dst'])
        staged = self.bin_path(move)
        self.stat(path)
        # A crash between mkdir and the rename may have left this slot empty.
        staged.parent.mkdir(exist_ok=True)
        self.stat(staged.parent)
        if any(staged.parent.iterdir()):
            raise RecoveryError('暂存目录已有内容，请核对恢复区和回收站。')
        try:
            win.rename_verified(path,staged,move['identity'],move['size'],move.get('mtime'))
            # The Shell takes a path. Recheck the staged item and its entire
            # subtree before handing the root to Windows as a single unit.
            self.check_recycle_target(move,trees,staged)
            win_recycle.recycle(staged)
            try:
                staged.lstat()
            except FileNotFoundError:
                return
            raise RecoveryError('Windows 未移走该项，请检查回收站设置。')
        finally:
            # Only remove our empty staging directory. On failure the journal
            # below moves its contents back, including after a service restart.
            with suppress(OSError):
                staged.parent.rmdir()

    def rollback_staged(self, move):
        staged = self.bin_path(move)
        try:
            info = self.stat(staged)
        except FileNotFoundError:
            return False
        if [info.st_dev,info.st_ino] != move['identity']:
            raise OSError('回收暂存项身份已改变，请核对暂存目录。')
        win.rename_verified(staged,Path(move['dst']),move['identity'],
                            None if move['size'] is None else info.st_size,info.st_mtime_ns)
        with suppress(OSError):
            staged.parent.rmdir()
        return True

    def preview_delete(self, token, indices, *, whole=False, check=lambda:None):
        self.delete_preview = None
        record = self.records[token]
        if whole:
            indices = list(range(len(record['moves'])))
        if (not isinstance(indices,list) or not indices or (not whole and len(indices)>50)
                or any(type(i) is not int or not 0 <= i < len(record['moves']) for i in indices)
                or len(set(indices)) != len(indices)):
            raise RecoveryError('请重新选择要移到回收站的文件。')
        self.validate_record(record,token)
        files = []
        trees = {}
        for i in indices:
            check()
            move = record['moves'][i]
            item = dict(path=move['src'],binPath=str(self.bin_path(move)),size=move['size'])
            if whole and move['size'] is None:
                entries = self.directory_snapshot(move,check)
                trees[move['dst']] = entries
                sizes = [entry[2] for entry in entries if entry[2] is not None]
                item.update(size=sum(sizes),count=len(sizes),folder=True)
            else:
                self.check_recycle_file(move,Path(move['dst']))
            files.append(item)
        ticket = secrets.token_hex(16)
        self.delete_preview = (ticket,token,record,list(indices),trees)
        return dict(ticket=ticket,files=files,recycleBin=True)

    def finish_delete(self, token, record):
        # Reconcile only journaled slots. A crash can leave an item staged
        # under its original name, before Windows accepted it.
        targets = set(record['deleting'])
        remaining = []
        for i,m in enumerate(record['moves']):
            if i in targets:
                try:
                    Path(m['dst']).lstat()
                except FileNotFoundError:
                    if not self.rollback_staged(m):
                        continue
            remaining.append(dict(m,slot=m.get('slot',i)))
        updated = dict(record,schema=2,moves=remaining,active=bool(remaining))
        del updated['deleting']
        if not any(m['size'] is None for m in remaining):
            updated['ids'] = []
        if not remaining:
            updated.update(names=[],ids=[],title='',total=0)
        elif all(m['size'] is not None for m in remaining):
            updated['total'] = sum(m['size'] for m in remaining)
            updated['names'] = [updated.get('title') or '恢复区文件']
        else:
            updated['total'] = None
        if len(remaining)==len(record['moves']):
            updated = dict(record)
            del updated['deleting']
        self.save(token,updated)
        if remaining:
            self.records[token] = updated
        else:
            self.records.pop(token,None)

    def delete_files(self, ticket):
        preview,self.delete_preview = self.delete_preview,None
        if not preview or preview[0] != ticket:
            raise RecoveryError('回收站预览已失效，请重新核对。')
        _,token,record,indices,trees = preview
        if self.records.get(token) is not record:
            raise RecoveryError('恢复记录已改变，请重新打开恢复区。')
        manifest = self.base/(token+'.json')
        self.stat(manifest)
        if json.loads(manifest.read_text('utf8')) != record:
            raise RecoveryError('恢复清单已变化，已取消移到回收站。')
        moves = [record['moves'][i] for i in indices]
        for move in moves:
            self.check_recycle_target(move,trees,Path(move['dst']))
        journal = dict(record,deleting=indices)
        self.save(token,journal)
        failed = []
        try:
            for move in moves:
                try:
                    self.recycle_move(move,trees)
                except (OSError,RecoveryError) as exc:
                    failed.append(dict(path=move['src'],message=str(exc)))
        finally:
            try:
                self.finish_delete(token,journal)
            except OSError as exc:
                self.invalid += 1
                self.records.pop(token,None)
                raise RecoveryError('部分内容可能已移到回收站，恢复清单未能更新。请重启服务核对恢复区和回收站。') from exc
        return dict(deleted=len(moves)-len(failed),failed=failed)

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

    def prepare(self, inv, ids, catalog, check=lambda:None):
        if not isinstance(ids,list) or not ids or not all(isinstance(i,str) for i in ids):
            raise RecoveryError('请先选择项目。')
        ids = list(dict.fromkeys(ids))
        if any(k not in inv.results or k not in inv.catalog or
               not (inv.catalog[k]['roots'] or inv.catalog[k].get('chatOnly')) for k in ids):
            raise RecoveryError('项目尚未就绪。')
        if any('error' in inv.results[k][1] for k in ids):
            raise RecoveryError('有项目扫描失败，请重新扫描。')
        roots = [r for k in ids for r in catalog[k]['roots']]
        others = {k:p for k,p in catalog.items() if k not in ids}
        overlaps = self.overlaps(roots, others)
        if any(not self.allowed(r,False) for r in roots):
            raise RecoveryError('包含受保护的目录，无法移除。')
        roots = sorted(set(roots),key=str)
        roots = [r for r in roots if not any(q in r.parents for q in roots)]
        outside = {}
        for k in ids:
            files,stats = inv.results[k]
            for key in stats['outside']:
                check()
                outside[key] = Path(files[key]['path'])
        sources = [(r,None) for r in roots]
        optional = {}
        kept = 0
        for key,path in outside.items():
            check()
            if any(path.is_relative_to(r) for r in roots):
                continue
            if not self.allowed(path,True):
                kept += 1
                continue
            owners = inv.owners(key,path,others)
            if owners:
                optional[str(path)] = '也由以下项目或聊天使用：' + '、'.join(owners)
            sources.append((path,key))
        if not sources:
            raise RecoveryError('没有可移入恢复区的文件，受保护的文件已跳过。')
        project_ids = [k for k in ids if not catalog[k].get('chatOnly')]
        kind = '整个项目' if len(project_ids)==len(ids) else ('混合批次' if project_ids else '独立聊天')
        included = {key for _,key in sources if key is not None}
        seen = set()
        total = 0
        for k in ids:
            files, stats = inv.results[k]
            for key, file in files.items():
                check()
                if key not in seen and (key not in stats['outside'] or key in included):
                    seen.add(key)
                    total += file['size']
        names = [catalog[k]['name'] for k in ids]
        plan = self.plan(sources,project_ids,names,kept,kind,'、'.join(names),total,check)
        plan['overlaps'] = overlaps
        for move in plan['moves']:
            check()
            if move['src'] in optional:
                move['optional'] = optional[move['src']]
        return plan

    @staticmethod
    def overlaps(roots, others):
        return sorted({p['name']+'（'+str(q)+'）' for p in others.values() for q in p['roots']
                       if any(r.is_relative_to(q) or q.is_relative_to(r) for r in roots)})

    def prepare_files(self,inv,project,paths,chat=None,*,bulk=False,category="",check=lambda:None):
        if not bulk and (not isinstance(paths,list) or not 1<=len(paths)<=50 or not all(isinstance(p,str) for p in paths)):
            raise RecoveryError('请选择本页文件。')
        files,stats=inv.results[project]
        wanted=set() if bulk else set(paths)
        rows=stats['chatFiles'][chat].items() if chat else ((k,f['path']) for k,f in files.items())
        keys={}
        for k,path in rows:
            check()
            if (bulk and (not category or files[k]['category']==category)) or (not bulk and path in wanted):
                keys[path]=k
        if not keys or (not bulk and set(keys)!=wanted):
            raise RecoveryError('文件列表已变化，请重新扫描。')
        selected=set(keys.values())
        shared=set()
        other_mentions = set().union(*(v for k,v in inv.live_mentions.items() if k!=project))
        sibling_refs = set()
        for thread, references in stats['chatFiles'].items():
            check()
            if chat and thread != chat:
                sibling_refs.update(selected.intersection(references))
        for k,(other,details) in inv.results.items():
            if k!=project:
                shared.update(selected.intersection(other))
                shared.update(selected.intersection(inv.live_refs.get(k, {})))
        sources=[]
        warnings={}
        for raw,key in keys.items():
            check()
            path=Path(raw)
            external=not any(path.is_relative_to(r) for r in inv.catalog[project]['roots'])
            parts={x.casefold() for x in path.parts}
            risks=[]
            if parts & {'.git','.svn','.hg'}:
                risks.append('版本库内部文件，移除可能损坏仓库，导致历史版本无法读取')
            if key in sibling_refs:
                risks.append('同一项目的其他聊天也引用了此文件')
            if key in shared or path in other_mentions:
                risks.append('多个项目使用此文件，移除可能影响其他项目')
            if parts & {'windows','program files','program files (x86)','appdata','programdata','node_modules','site-packages'}:
                risks.append('项目依赖或运行文件，移除可能导致构建或运行失败')
            if risks:
                warnings[raw]='；'.join(risks)
            if not self.allowed(path,external):
                raise RecoveryError('受保护的文件不能移除：'+path.name)
            sources.append((path,key))
        info = inv.catalog[project]
        kind = '独立聊天' if info.get('chatOnly') else ('聊天文件' if chat else '项目文件')
        title = info['name']
        if chat:
            title += ' / ' + next((c['title'] for c in stats['chats'] if c['id']==chat),'未命名对话')
        elif category:
            title += ' · ' + category
        plan=self.plan(sources,[],[info['name']+' · '+str(len(sources))+' 个文件'],0,kind,title,None,check)
        for move in plan['moves']:
            check()
            move['warning']=warnings.get(move['src'],'')
            if move['size']!=files[keys[move['src']]]['size']:
                move['warning'] += ' 文件大小已变化，请核对最新大小'
                move['resized'] = True
        return plan

    def plan(self,sources,ids,names,kept,kind,title,total,check=lambda:None):
        token = secrets.token_hex(16)
        moves = []
        for path,key in sources:
            check()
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
        record = dict(schema=1,kind=kind,title=title,total=total,home=str(self.codex),active=True,ids=ids,names=names,
                      moves=moves,time=datetime.now().strftime('%Y-%m-%d %H:%M:%S'))
        self.plans = {token:record}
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

    def confirm(self, inv, token, selected, notices):
        record = self.plans.pop(token)
        moves = record['moves']
        choices = {i for i,m in enumerate(moves) if 'optional' in m}
        if not isinstance(selected,list) or any(type(i) is not int or i not in choices for i in selected):
            raise RecoveryError('可选文件已变化，请重新选择。')
        skipped = choices.difference(selected)
        pending = []
        changes = []
        for i,m in enumerate(moves):
            if i in skipped:
                if record['total'] is not None:
                    record['total'] -= m['size']
                continue
            path = Path(m['src'])
            info = self.stat(path)
            folder = m['size'] is None
            if ([info.st_dev,info.st_ino] != m['identity'] or
                    info.st_file_attributes & stat.FILE_ATTRIBUTE_SYSTEM or
                    not (stat.S_ISDIR if folder else stat.S_ISREG)(info.st_mode)):
                raise RecoveryError('目标身份或类型已改变，请重新扫描。')
            m.pop('optional',None)
            if info.st_mtime_ns != m['mtime'] or (not folder and info.st_size != m['size']):
                m['mtime'] = info.st_mtime_ns
                if not folder:
                    if record['total'] is not None:
                        record['total'] += info.st_size - m['size']
                    m['size'] = info.st_size
                else:
                    record['total'] = None
                changes.append(dict(src=str(path),size=m['size']))
            if 'newChoice' in m:
                m['optional'] = m.pop('newChoice')
            pending.append(m)
        if not pending:
            raise RecoveryError('请至少选择一个文件。')
        record['moves'] = pending
        record.pop('context',None)
        # Filtering choices changes manifest indices. Rebuild every destination.
        next_token = secrets.token_hex(16) if changes or notices else token
        for i,m in enumerate(pending):
            m['dst'] = str(Path(m['dst']).with_name(f'.codex-recovery-{next_token}-{i}'))
        self.plans[next_token] = record
        if changes or notices:
            optional = [dict(index=i,src=m['src'],size=m['size'],owners=m['optional'])
                        for i,m in enumerate(pending) if 'optional' in m]
            return dict(reconfirm=True,token=next_token,changes=changes,notices=notices,
                        count=len(pending),optional=optional)
        self.apply(inv,token,False)

    def apply(self, inv, token, restore):
        if restore:
            record = self.records[token]
        else:
            record = self.plans.pop(token)
            record.pop('context',None)
            if not record['moves'] or any('optional' in m for m in record['moves']):
                raise RecoveryError('请先核对移入范围。')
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
