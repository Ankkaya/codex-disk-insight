"""Coordinate scan jobs, snapshots and user-confirmed operations."""
from concurrent.futures import ThreadPoolExecutor
import heapq
import json
import logging
import os
from pathlib import Path
import subprocess
import threading
from time import monotonic

import win_inventory as win
from project_catalog import CODEX, DATA, HOME, WORK, project_catalog, safe_stat
from project_recovery import Recovery, RecoveryError, failure
from project_scan import scan_project
from project_treemap import directory_treemap


class Inventory:
    def __init__(self):
        self.lock = threading.RLock()
        self.preview_lock = threading.Lock()
        self.preview_jobs = {}
        self.early_cancels = {}
        self.preview_results = {}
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

    def owners(self, key, path, others):
        return sorted({p['name'] for k,p in others.items()
                       if any(path.is_relative_to(r) for r in p['roots'])
                       or key in self.live_refs.get(k, {})
                       or path in self.live_mentions.get(k, set())
                       or (k in self.results and key in self.results[k][0]
                           and key not in self.results[k][1].get('outside',()))})

    def check_scope(self, ids, catalog, chat=None, whole=False, check=lambda:None):
        for k in ids:
            if k not in self.results or k not in catalog or catalog[k]['roots'] != self.catalog[k]['roots']:
                raise RecoveryError('所选项目目录已改变，请重新扫描。')
            if 'error' in self.results[k][1]:
                raise RecoveryError('所选项目扫描失败，请重新扫描。')
        self.live_refs, self.live_mentions = {}, {}
        for k,p in catalog.items():
            check()
            if not p['logs']:
                if k in ids and (chat or (whole and self.results[k][1]['outside'])):
                    raise RecoveryError('所选聊天或外部文件引用已变化，请重新扫描。')
                continue
            try:
                files, stats = scan_project(p,references_only=True,cache=self.messages.get(k),check=check)
            except (OSError,ValueError,KeyError):
                if k in ids:
                    raise RecoveryError('无法核验所选项目。')
                continue
            self.live_refs[k] = files
            self.live_mentions[k] = stats['mentions']
            if k in ids:
                old, before = self.results[k]
                if chat and (chat not in stats['chatFiles'] or
                             stats['chatFiles'][chat] != before['chatFiles'].get(chat)):
                    raise RecoveryError('所选聊天文件已变化，请重新扫描。')
                # A reference-only pass has no directory inventory. Exclude internal
                # paths and hard links already accounted for in the project.
                external = {(key,files[key]['path']) for key in stats['outside']
                            if (key not in old or key in before['outside'])
                            and not any(Path(files[key]['path']).is_relative_to(root) for root in p['roots'])}
                if whole and (external !=
                              {(key,old[key]['path']) for key in before['outside']}):
                    raise RecoveryError('所选项目的外部文件已变化，请重新扫描。')

    def risks(self, ids, catalog, moves, check=lambda:None):
        others = {k:p for k,p in catalog.items() if k not in ids}
        roots = [Path(m['src']) for m in moves if m['size'] is None]
        risks = {'目录重叠：'+name for name in self.recovery.overlaps(roots,others)}
        for m in moves:
            check()
            if m['size'] is not None:
                owners = self.owners(tuple(m['identity']),Path(m['src']),others)
                if owners:
                    risks.add(m['src']+' 也由以下项目或聊天使用：'+'、'.join(owners))
        return risks

    def cancel_preview(self, job):
        # The scan lock is held during verification. Signal first, independently.
        with self.preview_lock:
            event = self.preview_jobs.get(job)
            if event is not None:
                event.set()
                return {'cancelled':True}
            result = self.preview_results.pop(job,None)
            if not result:
                # A close can arrive before its preview POST.
                if len(self.early_cancels)>=128:
                    self.early_cancels.pop(next(iter(self.early_cancels)))
                self.early_cancels[job] = monotonic()
                return {'cancelled':True}
        with self.lock:
            self.discard_preview(*result)
        return {'cancelled':True}

    def discard_preview(self, token, ticket):
        self.recovery.plans.pop(token,None)
        preview = self.recovery.delete_preview
        if preview and preview[0]==ticket:
            self.recovery.delete_preview = None

    def batch(self, action, payload):
        job = payload.get('previewId')
        if action=='cancel-preview' or (job is not None and action.startswith('preview')):
            if not isinstance(job,str) or not 1<=len(job)<=64:
                raise RecoveryError('预览编号无效。')
        else:
            return self._batch(action,payload)
        if action=='cancel-preview':
            return self.cancel_preview(job)
        event = threading.Event()
        def check():
            if event.is_set():
                raise RecoveryError('已取消检查。')
        with self.preview_lock:
            if job in self.preview_jobs or job in self.preview_results:
                raise RecoveryError('重复的预览请求。')
            early = self.early_cancels.pop(job,None)
            if early is not None and monotonic()-early<120:
                raise RecoveryError('已取消检查。')
            self.preview_jobs[job] = event
        try:
            with self.lock:
                check()
                before = set(self.recovery.plans)
                previous = self.recovery.delete_preview
                try:
                    result = self._batch(action,payload,check)
                    with self.preview_lock:
                        check()
                        self.preview_jobs.pop(job)
                        if len(self.preview_results)>=8:
                            self.preview_results.pop(next(iter(self.preview_results)))
                        self.preview_results[job]=(result.get('token'),result.get('ticket'))
                    return result
                except Exception:
                    for token in set(self.recovery.plans)-before:
                        self.recovery.plans.pop(token,None)
                    if self.recovery.delete_preview is not previous:
                        self.recovery.delete_preview=None
                    raise
        finally:
            with self.preview_lock:
                if self.preview_jobs.get(job) is event:
                    self.preview_jobs.pop(job)

    def _batch(self, action, payload, check=lambda:None):
        with self.lock:
            if self.running:
                raise RecoveryError('请等扫描完成后再操作。')
            if action in ('preview-delete','preview-delete-record','delete-files'):
                if self.warning or self.recovery.invalid:
                    raise RecoveryError('当前只读或恢复清单异常，无法移到回收站。')
                if action == 'preview-delete-record':
                    return self.recovery.preview_delete(payload['token'],None,whole=True,check=check)
                if action == 'preview-delete':
                    return self.recovery.preview_delete(payload['token'],payload.get('indices'),check=check)
                if payload.get('confirmed') is not True:
                    raise RecoveryError('请先确认移到回收站。')
                return self.recovery.delete_files(payload.get('ticket'))
            if action != 'restore':
                catalog = project_catalog(check=check)
                active = {k:p for k,p in catalog.items() if k not in self.recovery.hidden()}
                if self.recovery.invalid:
                    raise RecoveryError('恢复清单异常，暂停移入。请先备份并检查恢复区。')
                if action=='remove':
                    record = self.recovery.plans.get(payload.get('token'))
                    if not record or 'context' not in record:
                        raise RecoveryError('预览已失效，请重新选择。')
                    context = record['context']
                else:
                    context = dict(ids=payload['ids'] if action=='preview' else [payload['id']],
                                   whole=action=='preview',chat=payload.get('chat') if action!='preview' else None)
                self.check_scope(context['ids'],active,context['chat'],context['whole'],check)

            def remember(plan):
                record = self.recovery.plans[plan['token']]
                context['risks'] = self.risks(context['ids'],active,record['moves'],check)
                record['context'] = context
                plan['incomplete'] = [active[k]['name'] for k in context['ids']
                                      if any(self.results[k][1].get(field) for field in ('skipped','unreadLogs'))]
                return plan
            if action == 'preview-all-files':
                key=payload['id']
                category=payload['category']
                if category not in ('','媒体','库','缓存','其他') or (payload.get('chat') and category):
                    raise RecoveryError('分类已变化，请重试。')
                plan=self.recovery.prepare_files(self,key,None,payload.get('chat'),bulk=True,category=category,check=check)
                moves=plan['moves']
                if len(moves)!=payload['count']:
                    self.recovery.plans.pop(plan['token'],None)
                    raise RecoveryError('文件数量已变化，请刷新后重试。')
                remember(plan)
                return dict(token=plan['token'],incomplete=plan['incomplete'],
                            resized=[m for m in moves if m.get('resized')],count=len(moves),total=sum(m['size'] for m in moves),
                            risks=list(dict.fromkeys(m['warning'] for m in moves if m['warning'])),
                            risky=sum(bool(m['warning']) for m in moves),moves=moves[:50])
            if action == 'preview-files':
                plan=self.recovery.prepare_files(self,payload['id'],payload['paths'],payload.get('chat'),check=check)
                return remember(plan)
            if action == 'preview':
                plan=self.recovery.prepare(self,payload['ids'],active,check)
                return remember(plan)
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
            selected = payload.get('selected',[])
            if not isinstance(selected,list):
                raise RecoveryError('文件选择无效。')
            moves = [m for i,m in enumerate(record['moves']) if 'optional' not in m or i in selected]
            current = self.risks(context['ids'],active,moves)
            if context['whole']:
                others = {k:p for k,p in active.items() if k not in context['ids']}
                for m in moves:
                    if m['size'] is None or 'optional' in m:
                        continue
                    owners = self.owners(tuple(m['identity']),Path(m['src']),others)
                    if owners and m['src']+' 也由以下项目或聊天使用：'+'、'.join(owners) not in context['risks']:
                        m['newChoice'] = '、'.join(owners)
            result = self.recovery.confirm(self,payload['token'],selected,sorted(current-context['risks']))
            if result:
                context['risks'] = current
                self.recovery.plans[result['token']]['context'] = context
                return result
            self.scan(refresh=True)
            return {'ok':True}

    def scan(self, key=None, refresh=False, full=False):
        with self.lock:
            if not self.running and (not self.started or refresh):
                self.recovery.plans.clear()
                hidden = self.recovery.hidden()
                warnings=[]
                catalog = {k:p for k,p in project_catalog(warnings).items() if k not in hidden}
                self.warning = ('只读模式 · '+''.join(dict.fromkeys(warnings))+' 请检查 CODEX_HOME 或更新 Skill。') if warnings else ''
                if refresh and key is not None and key not in catalog:
                    raise KeyError()
                # A new message may change sharing without changing thread metadata.
                # Prioritize the requested project and reuse clean directory watchers.
                self.started = monotonic()
                selected = list(catalog)
                for k in list(self.catalog):
                    if k not in catalog or catalog[k]['roots'] != self.catalog[k]['roots']:
                        self.messages.pop(k,None)
                        self.results.pop(k,None)
                        self.summary.pop(k,None)
                        if k in self.watchers:
                            self.watchers.pop(k).close()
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
            return {'warning':self.warning,'invalidRecords':self.recovery.invalid,'recoveryCount':len(self.recovery.records),'projects':sorted(summary,key=lambda item:-item['size']), 'running':self.running,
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
                if previous and 'error' in previous[1]:
                    previous = None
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
                brief = {k:v for k,v in stats.items() if k not in ('chats','chatFiles','outside','mentions')}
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
        seen = set()
        total = 0
        for k in self.catalog:
            if k in self.results:
                for identity, file in self.results[k][0].items():
                    if identity not in seen:
                        seen.add(identity)
                        total += file['size']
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
            count = groups.get(category, {}).get('count', 0) if category else len(files)
            rows = heapq.nsmallest(offset + 50, (f for f in files if not category or f['category'] == category),
                          key=lambda f:(-f['size'], f['path']))
            return {'groups':groups, 'files':rows[offset:offset + 50], 'count':count, 'chats':self.results[key][1].get('chats',[])}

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
            rows = heapq.nsmallest(offset + 50, references, key=lambda ref:(-files[ref]['size'], references[ref]))
            return {'count':len(references), 'files':[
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
