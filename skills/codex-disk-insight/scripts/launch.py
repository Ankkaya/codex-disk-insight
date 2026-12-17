"""Windows loopback launcher. All runtime state lives outside the skill."""
import argparse
import contextlib
import hmac
import http.client
import json
import msvcrt
import os
from pathlib import Path
import secrets
import subprocess
import sys
import threading
import time
import webbrowser
from http.server import ThreadingHTTPServer

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))
from project_api import Handler
from project_catalog import DATA
from project_inventory import Inventory

STATE = DATA / 'server.json'
APP = 'codex-disk-insight/' + (BASE.parent / 'VERSION').read_text('ascii').strip()


@contextlib.contextmanager
def lock(name, timeout):
    DATA.mkdir(parents=True, exist_ok=True)
    with (DATA / name).open('a+b') as stream:
        until = time.monotonic() + timeout
        while True:
            try:
                stream.seek(0)
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
                break
            except OSError:
                if time.monotonic() >= until:
                    raise RuntimeError('Service lock is busy. Retry shortly.')
                time.sleep(.15)
        yield


class LocalHandler(Handler):
    def log_message(self, *args):
        pass

    def end_headers(self):
        self.send_header('Content-Security-Policy', "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        self.send_header('Referrer-Policy', 'no-referrer')
        super().end_headers()

    def valid_host(self):
        return self.headers.get('Host') == f'127.0.0.1:{self.server.server_port}'

    def do_GET(self):
        if not self.valid_host():
            self.send_error(403)
            return
        if self.path == '/health':
            self.send_body(200,json.dumps({'app':APP,'instance':self.server.instance}).encode())
            return
        self.server.touch()
        super().do_GET()

    def do_POST(self):
        if not self.valid_host():
            self.send_error(403)
            return
        if self.path == '/stop':
            if not hmac.compare_digest(self.headers.get('X-Stop',''),self.server.secret):
                self.send_error(403)
                return
            with self.server.gate:
                if self.server.busy or self.server.inventory.running:
                    self.send_body(409,b'busy','text/plain')
                    return
                self.server.closing = True
            self.send_body(200,b'{}')
            return
        if self.headers.get('Origin') != 'http://'+self.headers['Host'] or self.headers.get('X-Insight')!='1':
            self.send_error(403)
            return
        with self.server.gate:
            if self.server.closing:
                self.send_error(503)
                return
            self.server.busy += 1
        try:
            self.server.touch()
            if self.path == '/heartbeat':
                self.send_body(200,b'{}')
            else:
                super().do_POST()
        finally:
            with self.server.gate:
                self.server.touch()
                self.server.busy -= 1


class Server(ThreadingHTTPServer):
    daemon_threads = False
    def touch(self):
        self.last = time.monotonic()

    def get_request(self):
        sock, addr = super().get_request()
        sock.settimeout(8)
        return sock, addr


def serve(idle):
    with lock('service.lock',0), Server(('127.0.0.1',0),LocalHandler) as server:
        server.inventory = Inventory()
        server.instance = secrets.token_hex(16)
        server.secret = secrets.token_hex(32)
        server.gate = threading.Lock()
        server.busy = 0
        server.closing = False
        server.timeout = .5
        server.touch()
        tmp = STATE.with_suffix('.tmp')
        tmp.write_text(json.dumps(dict(port=server.server_port,instance=server.instance,secret=server.secret)),encoding='utf8')
        tmp.replace(STATE)
        try:
            while not server.closing:
                server.handle_request()
                with server.gate:
                    if not server.busy and not server.inventory.running and time.monotonic()-server.last>=idle:
                        server.closing = True
        finally:
            STATE.unlink(missing_ok=True)


def active():
    try:
        state=json.loads(STATE.read_text(encoding='utf8'))
        port=int(state['port'])
        if not 1<=port<=65535:
            return
        with contextlib.closing(http.client.HTTPConnection('127.0.0.1',port,timeout=1)) as conn:
            conn.request('GET','/health')
            health = json.loads(conn.getresponse().read(1024))
            if isinstance(health, dict) and health.get('instance') == state['instance'] and health.get('app') == 'codex-disk-insight/0.0.1':
                raise RuntimeError('Stop the previous service with the 0.0.1 launcher before upgrading.')
            if health == dict(app=APP, instance=state['instance']):
                return state
    except (OSError,ValueError,KeyError,TypeError,http.client.HTTPException):
        return None


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('action',choices=['start','status','stop','serve'],default='start',nargs='?')
    parser.add_argument('--no-browser',action='store_true')
    parser.add_argument('--idle',type=int,default=900)
    args=parser.parse_args()
    if args.action=='serve':
        return serve(args.idle)
    with lock('launcher.lock',25):
        state=active()
        if args.action=='stop' and state:
            with contextlib.closing(http.client.HTTPConnection('127.0.0.1',state['port'],timeout=3)) as conn:
                conn.request('POST','/stop',headers={'X-Stop':state['secret']})
                if conn.getresponse().status!=200:
                    raise RuntimeError('Scan or operation active. Retry after completion.')
            for _ in range(60):
                if not STATE.exists():
                    break
                time.sleep(.1)
            if STATE.exists():
                raise RuntimeError('Shutdown still pending.')
            state=None
        if not state and args.action!='start':
            print('Stopped')
            return
        if not state:
            with (DATA/'startup.log').open('w',encoding='utf8') as log:
                process=subprocess.Popen([sys.executable,'-I','-B','-X','utf8',str(Path(__file__).resolve()),'serve','--idle',str(max(5,args.idle))],
                    cwd=BASE,stdin=subprocess.DEVNULL,stdout=log,stderr=log,creationflags=subprocess.CREATE_NO_WINDOW|subprocess.CREATE_NEW_PROCESS_GROUP)
            for _ in range(120):
                time.sleep(.15)
                state=active()
                if state or process.poll() is not None:
                    break
            if not state:
                raise RuntimeError('Startup failed. Check '+str(DATA/'startup.log'))
        url=f"http://127.0.0.1:{state['port']}/"
        print(url,flush=True)
        if args.action=='start' and not args.no_browser:
            webbrowser.open(url)


if __name__=='__main__':
    main()
