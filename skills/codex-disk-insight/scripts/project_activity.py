"""Local activity signals. No persistent log contents or process inventory."""
import json
import os
import stat
import time
from pathlib import Path

import psutil
from project_recovery import RecoveryError


def running(log):
    if not log:
        return False
    try:
        info = log.lstat()
        if (not stat.S_ISREG(info.st_mode) or info.st_file_attributes & 0x1400
                or time.time()-info.st_mtime > 1800):
            return False
        with log.open('rb') as stream:
            stream.seek(max(0,info.st_size-1024*1024))
            lines = stream.readlines()
        for line in reversed(lines):
            if b'event_msg' not in line or not any(t in line for t in (b'task_started', b'task_complete', b'turn_aborted', b'task_aborted')):
                continue
            try:
                event = json.loads(line)
            except (ValueError,UnicodeError):
                continue
            if event.get('type')!='event_msg':
                continue
            kind = event['payload'].get('type')
            if kind=='task_started':
                return True
            if kind in ('task_complete','turn_aborted','task_aborted'):
                return False
        return time.time()-info.st_mtime < 90
    except OSError:
        return False


def signals(catalog):
    reasons = {}
    roots = [(str(root).lower().rstrip(os.sep)+os.sep,k)
             for k,p in catalog.items() for root in p['roots']]
    for proc in psutil.process_iter(['name','cwd','exe']):
        if proc.pid==os.getpid():
            continue
        for field in ('cwd','exe'):
            path = proc.info[field]
            if not path:
                continue
            normalized = path.lower().rstrip(os.sep)+os.sep
            for prefix,k in roots:
                if normalized.startswith(prefix):
                    reasons[k]='程序占用：'+(proc.info['name'] or str(proc.pid))
    for k,p in catalog.items():
        if any(running(log) for _,log,_,_ in p['logs']):
            reasons[k]='检测到 Codex 任务活动'
    return reasons


def project_process(catalog, payload):
    key = payload['id']
    project = catalog[key]
    roots = tuple(str(root).lower().rstrip(os.sep)+os.sep for root in project['roots'])
    allowed = {'node.exe','python.exe','python3.exe','bun.exe','deno.exe','ffmpeg.exe','java.exe','php.exe','ruby.exe'}
    me = psutil.Process()
    excluded = {me.pid, *(p.pid for p in me.parents())}
    owner = me.username()
    name = payload['name']
    if name.lower() not in allowed:
        raise RecoveryError('请在对应应用中关闭此程序。')
    for pid in psutil.pids():
        if pid in excluded:
            continue
        try:
            proc = psutil.Process(pid)
            if proc.name() != name or proc.username() != owner:
                continue
            path = next((p for p in (proc.cwd(),proc.exe()) if p and
                        (p.lower().rstrip(os.sep)+os.sep).startswith(roots)),None)
            if not path:
                continue
            info = dict(pid=pid,started=proc.create_time(),name=name,path=path,id=key)
            if payload.get('confirm') is True:
                if info != payload.get('target'):
                    continue
                proc.terminate()
                proc.wait(timeout=3)
                return {'stopped':True}
            return info
        except (psutil.AccessDenied,psutil.TimeoutExpired) as error:
            if pid == (payload.get('target') or {}).get('pid'):
                raise RecoveryError('无法确认进程已结束，请检查权限及占用状态。') from error
        except (psutil.NoSuchProcess,OSError):
            continue
    raise RecoveryError('占用进程已变化，请刷新后重试。')
