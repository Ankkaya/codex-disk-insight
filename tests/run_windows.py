"""Exercise the real local launcher, then run the suite with bundled Python."""
import os, subprocess, tempfile, http.client, contextlib, urllib.parse
from pathlib import Path
root=Path(__file__).resolve().parents[1]
scripts=root/'skills/codex-disk-insight/scripts'
with tempfile.TemporaryDirectory() as tmp:
    home=Path(tmp)
    os.environ.update(USERPROFILE=tmp,CODEX_HOME=str(home/'.codex'),LOCALAPPDATA=tmp)
    def run(*args):
        return subprocess.check_output([os.environ['COMSPEC'],'/d','/c','start.cmd',*args],cwd=scripts,timeout=45).decode().strip()
    try:
        url=run('start','--no-browser','--idle','60').splitlines()[-1]
        port=urllib.parse.urlsplit(url).port
        if not port or run('status') != url:
            raise RuntimeError('Service unavailable')
        with contextlib.closing(http.client.HTTPConnection('127.0.0.1',port,timeout=5)) as conn:
            for route, marker in [('/',b'/dashboard.js'),('/dashboard.js',b'function scan('),('/health',b'codex-disk-insight/0.0.2')]:
                conn.request('GET',route)
                response=conn.getresponse()
                if response.status != 200 or marker not in response.read():
                    raise RuntimeError(route)
    finally:
        run('stop')
    python=next((home/'CodexDiskInsight').glob('python-*/python.exe'))
    subprocess.run([python,'-I','-B','-X','utf8',root/'tests/test_inventory.py','-v'],check=True)
