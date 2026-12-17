"""Dashboard assets and local JSON endpoints."""
from http.server import BaseHTTPRequestHandler
import json
import sqlite3

import project_activity
from project_catalog import WORK
from project_recovery import RecoveryError, failure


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
        if path == '/dashboard.js':
            self.send_body(200, (WORK / 'dashboard.js').read_bytes(), 'text/javascript')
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
                        result = dict(paths=[m['src'] for m in moves[offset:offset+50]],
                                      sizes=[m['size'] for m in moves[offset:offset+50]],count=len(moves))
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
