"""テスト用ヘルパー（外部ライブラリに依存しない最小限の WSGI テストクライアント）。"""
import io
import os
import re
import shutil
import sys
import tempfile
import unittest
import urllib.parse
import uuid
from http.cookies import SimpleCookie
from wsgiref.util import setup_testing_defaults

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from submitflow import settings  # noqa: E402

TEST_SECRET = "test-secret-key-0123456789-abcdefghijklmnopqrstuvwxyz"
STRONG_PASSWORD = "Str0ngPassword!"


class Response:
    def __init__(self, status, headers, body):
        self.status = status
        self.status_code = int(status.split()[0])
        self.headers = headers
        self.body = body

    @property
    def text(self):
        return self.body.decode('utf-8', 'replace')

    def header(self, name):
        for k, v in self.headers:
            if k.lower() == name.lower():
                return v
        return None

    @property
    def location(self):
        loc = self.header('Location') or ''
        return urllib.parse.urlparse(loc).path + (('?' + urllib.parse.urlparse(loc).query) if '?' in loc else '')


class Client:
    def __init__(self, app, host='localhost'):
        self.app = app
        self.host = host
        self.cookies = {}

    def _cookie_header(self):
        return '; '.join(f'{k}={v}' for k, v in self.cookies.items())

    def request(self, method, path, data=None, files=None, headers=None):
        path, _, query = path.partition('?')
        environ = {}
        setup_testing_defaults(environ)
        environ.update({
            'REQUEST_METHOD': method,
            'PATH_INFO': path,
            'QUERY_STRING': query,
            'HTTP_HOST': self.host,
            'SERVER_NAME': self.host,
            'REMOTE_ADDR': '127.0.0.1',
            'SERVER_PROTOCOL': 'HTTP/1.1',
        })
        if self.cookies:
            environ['HTTP_COOKIE'] = self._cookie_header()
        body = b''
        if files:
            boundary = uuid.uuid4().hex
            parts = []
            for k, v in (data or {}).items():
                parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode('utf-8'))
            for k, (filename, content) in files.items():
                parts.append(
                    f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"; filename="{filename}"\r\n'
                    f'Content-Type: application/octet-stream\r\n\r\n'.encode('utf-8') + content + b'\r\n')
            parts.append(f'--{boundary}--\r\n'.encode('utf-8'))
            body = b''.join(parts)
            environ['CONTENT_TYPE'] = f'multipart/form-data; boundary={boundary}'
        elif data is not None:
            body = urllib.parse.urlencode(data, doseq=True).encode('utf-8')
            environ['CONTENT_TYPE'] = 'application/x-www-form-urlencoded'
        environ['CONTENT_LENGTH'] = str(len(body))
        environ['wsgi.input'] = io.BytesIO(body)
        for k, v in (headers or {}).items():
            environ['HTTP_' + k.upper().replace('-', '_')] = v

        captured = {}

        def start_response(status, response_headers, exc_info=None):
            captured['status'] = status
            captured['headers'] = response_headers

        result = self.app(environ, start_response)
        try:
            out = b''.join(result)
        finally:
            if hasattr(result, 'close'):
                result.close()
        for k, v in captured['headers']:
            if k.lower() == 'set-cookie':
                c = SimpleCookie()
                c.load(v)
                for name, morsel in c.items():
                    if morsel.value == '' or morsel['max-age'] == '0' or 'expires=Thu, 01 Jan 1970' in v:
                        self.cookies.pop(name, None)
                    else:
                        self.cookies[name] = morsel.value
        return Response(captured['status'], captured['headers'], out)

    def get(self, path, **kw):
        return self.request('GET', path, **kw)

    def post(self, path, data=None, csrf=True, **kw):
        data = dict(data or {})
        if csrf:
            data.setdefault('csrf_token', self.csrf_token())
        return self.request('POST', path, data=data, **kw)

    def csrf_token(self):
        if 'sf_csrf' not in self.cookies:
            self.get('/staff/login')
        return self.cookies.get('sf_csrf', '')

    def login(self, portal, username, password):
        return self.post(f'/{portal}/login', {'username': username, 'password': password})


class AppTestCase(unittest.TestCase):
    """一時ディレクトリに DB とアップロード先を作り、アプリを生成するテスト基底クラス。"""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='submitflow-test-')
        self._saved = {k: getattr(settings, k) for k in dir(settings) if k.isupper()}
        self.addCleanup(self._restore)
        settings.SECRET_KEY = TEST_SECRET
        settings.DATA_DIR = self.tmp
        settings.DB_PATH = os.path.join(self.tmp, 'app.db')
        settings.UPLOAD_DIR = os.path.join(self.tmp, 'uploads')
        settings.LOG_DIR = os.path.join(self.tmp, 'logs')
        settings.LOG_PATH = os.path.join(self.tmp, 'logs', 'app.log')
        settings.BACKUP_DIR = os.path.join(self.tmp, 'backups')
        settings.DEBUG = False
        settings.DEMO_MODE = False
        settings.BASE_URL = ''
        settings.PBKDF2_ITERATIONS = 1000  # テスト高速化
        settings.RESTRICT_STAFF_TO_ASSIGNED_PROJECTS = False

        from submitflow.models import db, init_database
        if not db.is_closed():
            db.close()
        init_database(settings.DB_PATH)
        from submitflow.app import create_app
        self.app = create_app()
        self.client = Client(self.app)

    def _restore(self):
        from submitflow.models import db
        if not db.is_closed():
            db.close()
        for k, v in self._saved.items():
            setattr(settings, k, v)
        shutil.rmtree(self.tmp, ignore_errors=True)

    # --- fixtures ---------------------------------------------------------
    def make_staff(self, username='admin', role='staff_admin', password=STRONG_PASSWORD):
        from submitflow.models import StaffUser
        from submitflow.auth import hash_password
        return StaffUser.create(username=username, display_name=username.title(),
                                password_hash=hash_password(password), role=role)

    def make_org_with_user(self, org_name='Org', username='client', password=STRONG_PASSWORD):
        from submitflow.models import ClientOrg, ClientUser
        from submitflow.auth import hash_password
        org = ClientOrg.create(name=org_name)
        user = ClientUser.create(org=org, username=username, display_name=username.title(),
                                 password_hash=hash_password(password))
        return org, user

    def make_request(self, org, kind='image', title='Logo', **kw):
        from submitflow.models import Project, MaterialRequest
        project = Project.create(org=org, name=f'{org.name} Project')
        req = MaterialRequest.create(project=project, title=title, description='desc', kind=kind, **kw)
        return project, req


def extract(pattern, text):
    m = re.search(pattern, text)
    return m.group(1) if m else None
