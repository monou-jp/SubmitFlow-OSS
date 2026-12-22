import io
import re
import os
import unittest
import zipfile

from helpers import AppTestCase, Client, STRONG_PASSWORD

from submitflow import settings
from submitflow.models import MaterialRequest, Submission, StaffUser, ReminderLog, Project, ClientOrg, ClientUser


class TestConfiguration(unittest.TestCase):
    def test_insecure_secret_key_refuses_to_start(self):
        from submitflow.app import check_configuration, ConfigurationError
        saved = (settings.SECRET_KEY, settings.DEBUG)
        try:
            settings.SECRET_KEY = "change-this-to-a-very-secret-string"
            settings.DEBUG = False
            with self.assertRaises(ConfigurationError):
                check_configuration()
        finally:
            settings.SECRET_KEY, settings.DEBUG = saved


class TestAuthFlow(AppTestCase):
    def test_top_and_login_pages(self):
        self.assertEqual(self.client.get('/').status_code, 200)
        res = self.client.get('/staff/login')
        self.assertEqual(res.status_code, 200)
        self.assertIn('nosniff', res.header('X-Content-Type-Options'))
        self.assertEqual(res.header('X-Frame-Options'), 'DENY')

    def test_staff_login_and_logout(self):
        self.make_staff()
        res = self.client.login('staff', 'admin', STRONG_PASSWORD)
        self.assertEqual(res.status_code, 303)
        self.assertEqual(self.client.get('/staff/').status_code, 200)
        res = self.client.post('/staff/logout')
        self.assertEqual(res.status_code, 303)
        res = self.client.get('/staff/')
        self.assertEqual(res.status_code, 303)
        self.assertEqual(res.location, '/staff/login')

    def test_wrong_password(self):
        self.make_staff()
        res = self.client.login('staff', 'admin', 'Wrong-Passw0rd')
        self.assertEqual(res.status_code, 200)
        self.assertIn('ユーザー名またはパスワードが違います', res.text)

    def test_inactive_user_cannot_login(self):
        staff = self.make_staff()
        staff.is_active = False
        staff.save()
        res = self.client.login('staff', 'admin', STRONG_PASSWORD)
        self.assertEqual(res.status_code, 200)

    def test_login_requires_csrf(self):
        self.make_staff()
        res = self.client.post('/staff/login', {'username': 'admin', 'password': STRONG_PASSWORD}, csrf=False)
        self.assertEqual(res.status_code, 403)

    def test_post_without_csrf_is_rejected(self):
        self.make_staff()
        org, _ = self.make_org_with_user()
        _, req = self.make_request(org)
        self.client.login('staff', 'admin', STRONG_PASSWORD)
        for path in (f'/staff/requests/{req.id}/move_up', f'/staff/requests/{req.id}/move_down',
                     '/staff/users/1/toggle', '/staff/clients/new'):
            res = self.client.post(path, {'name': 'x'}, csrf=False)
            self.assertEqual(res.status_code, 403, path)

    def test_client_session_cannot_access_staff(self):
        self.make_org_with_user()
        self.client.login('client', 'client', STRONG_PASSWORD)
        self.assertEqual(self.client.get('/client/').status_code, 200)
        res = self.client.get('/staff/')
        self.assertEqual(res.status_code, 303)

    def test_forged_session_cookie_is_rejected(self):
        self.make_staff()
        self.client.cookies['sf_session'] = 'eyJ1aWQiOjEsInJvbGUiOiJzdGFmZiJ9.forged.sig'
        res = self.client.get('/staff/')
        self.assertEqual(res.status_code, 303)

    def test_password_change_invalidates_other_sessions(self):
        self.make_staff()
        other = Client(self.app)
        other.login('staff', 'admin', STRONG_PASSWORD)
        self.client.login('staff', 'admin', STRONG_PASSWORD)
        res = self.client.post('/staff/account/password', {
            'current_password': STRONG_PASSWORD,
            'new_password': 'An0therStrongPass',
            'new_password_confirm': 'An0therStrongPass',
        })
        self.assertEqual(res.status_code, 303)
        self.assertEqual(self.client.get('/staff/').status_code, 200)
        self.assertEqual(other.get('/staff/').status_code, 303)

    def test_legacy_hash_is_upgraded_on_login(self):
        import hashlib
        salt = b"legacy-salt"
        key = hashlib.pbkdf2_hmac('sha256', STRONG_PASSWORD.encode(), salt, 100)
        StaffUser.create(username='old', display_name='Old', role='staff_admin',
                         password_hash=f"100${salt.hex()}${key.hex()}")
        res = self.client.login('staff', 'old', STRONG_PASSWORD)
        self.assertEqual(res.status_code, 303)
        upgraded = StaffUser.get(StaffUser.username == 'old')
        self.assertTrue(upgraded.password_hash.startswith(f"{settings.PBKDF2_ITERATIONS}$"))

    def test_member_cannot_access_admin_pages(self):
        self.make_staff('member', role='staff_member')
        self.client.login('staff', 'member', STRONG_PASSWORD)
        self.assertEqual(self.client.get('/staff/users').status_code, 403)
        self.assertEqual(self.client.get('/staff/settings').status_code, 403)


class TestClientPortal(AppTestCase):
    def setUp(self):
        super().setUp()
        self.org, self.cuser = self.make_org_with_user('Org A', 'client_a')
        self.other_org, _ = self.make_org_with_user('Org B', 'client_b')
        self.project, self.req = self.make_request(self.org)
        self.other_project, self.other_req = self.make_request(self.other_org)
        self.client.login('client', 'client_a', STRONG_PASSWORD)

    def test_cannot_view_other_org(self):
        self.assertEqual(self.client.get(f'/client/projects/{self.other_project.id}').status_code, 403)
        self.assertEqual(self.client.get(f'/client/requests/{self.other_req.id}').status_code, 403)

    def test_upload_file(self):
        res = self.client.post(f'/client/requests/{self.req.id}/submit',
                               {'text_body': 'hello'}, files={'file': ('logo.png', b'\x89PNG data')})
        self.assertEqual(res.status_code, 303, res.text[:500])
        sub = Submission.get(Submission.request == self.req)
        self.assertEqual(sub.orig_filename, 'logo.png')
        self.assertTrue(os.path.isfile(os.path.join(settings.UPLOAD_DIR, sub.file_path)))
        self.assertEqual(MaterialRequest.get_by_id(self.req.id).status, 'submitted')
        # 自分の提出ファイルはダウンロードできる
        res = self.client.get(f'/client/submissions/{sub.id}/download')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.body, b'\x89PNG data')
        self.assertIn('attachment', res.header('Content-Disposition'))

    def test_disallowed_extension(self):
        res = self.client.post(f'/client/requests/{self.req.id}/submit', {},
                               files={'file': ('evil.html', b'<script>alert(1)</script>')})
        self.assertEqual(res.status_code, 200)
        self.assertIn('許可されていないファイル形式です', res.text)
        self.assertEqual(Submission.select().count(), 0)

    def test_file_required_for_file_kind(self):
        res = self.client.post(f'/client/requests/{self.req.id}/submit', {'text_body': 'only text'})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(Submission.select().count(), 0)

    def test_cannot_submit_to_checked_request(self):
        self.req.status = 'checked'
        self.req.save()
        res = self.client.post(f'/client/requests/{self.req.id}/submit', {},
                               files={'file': ('logo.png', b'data')})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(Submission.select().count(), 0)

    def test_cannot_submit_to_other_org(self):
        res = self.client.post(f'/client/requests/{self.other_req.id}/submit', {},
                               files={'file': ('logo.png', b'data')})
        self.assertEqual(res.status_code, 403)

    def test_text_submission_is_escaped_for_staff(self):
        _, text_req = self.make_request(self.org, kind='text', title='Greeting')
        payload = '<script>alert("xss")</script>'
        res = self.client.post(f'/client/requests/{text_req.id}/submit', {'text_body': payload})
        self.assertEqual(res.status_code, 303)

        self.make_staff()
        staff = Client(self.app)
        staff.login('staff', 'admin', STRONG_PASSWORD)
        res = staff.get(f'/staff/requests/{text_req.id}')
        self.assertEqual(res.status_code, 200)
        self.assertNotIn(payload, res.text)
        self.assertIn('&lt;script&gt;', res.text)


class TestStaffFeatures(AppTestCase):
    def setUp(self):
        super().setUp()
        self.admin = self.make_staff()
        self.org, self.cuser = self.make_org_with_user()
        self.project, self.req = self.make_request(self.org)
        self.client.login('staff', 'admin', STRONG_PASSWORD)

    def test_pages_render(self):
        for path in ('/staff/', '/staff/projects', '/staff/clients', '/staff/reminders', '/staff/users',
                     '/staff/settings', '/staff/account', f'/staff/projects/{self.project.id}',
                     f'/staff/requests/{self.req.id}', f'/staff/clients/{self.org.id}/users',
                     f'/staff/projects/{self.project.id}/export.html'):
            res = self.client.get(path)
            self.assertEqual(res.status_code, 200, f'{path}: {res.text[:300]}')

    def test_create_request_rejects_javascript_url(self):
        res = self.client.post(f'/staff/projects/{self.project.id}/requests/new', {
            'title': 'X', 'description': 'd', 'kind': 'image', 'reference_url': 'javascript:alert(1)'})
        self.assertEqual(res.status_code, 400)

    def test_create_and_edit_request(self):
        res = self.client.post(f'/staff/projects/{self.project.id}/requests/new', {
            'title': 'Photo', 'description': 'd', 'kind': 'image', 'due_date': '2030-01-31',
            'is_required': '1', 'reference_url': 'https://example.com'})
        self.assertEqual(res.status_code, 303)
        req = MaterialRequest.get(MaterialRequest.title == 'Photo')
        res = self.client.post(f'/staff/requests/{req.id}/edit', {
            'title': 'Photo 2', 'description': 'd2', 'kind': 'pdf', 'due_date': ''})
        self.assertEqual(res.status_code, 303)
        req = MaterialRequest.get_by_id(req.id)
        self.assertEqual((req.title, req.kind, req.due_date, req.is_required), ('Photo 2', 'pdf', None, False))

    def test_invalid_date_and_status_rejected(self):
        res = self.client.post(f'/staff/requests/{self.req.id}/update_due', {'due_date': 'not-a-date'})
        self.assertEqual(res.status_code, 400)
        res = self.client.post(f'/staff/requests/{self.req.id}/status', {'status': 'hacked'})
        self.assertEqual(res.status_code, 400)

    def test_open_redirect_is_blocked(self):
        res = self.client.post(f'/staff/requests/{self.req.id}/remind_mark',
                               headers={'Referer': 'https://evil.example.com/staff/phish'})
        self.assertEqual(res.status_code, 303)
        self.assertTrue(res.location.startswith('/staff/reminders'), res.location)

    def test_reminder_message_links_to_client_request(self):
        settings.BASE_URL = 'https://submit.example.com'
        res = self.client.get('/staff/reminders')
        self.assertIn(f'https://submit.example.com/client/requests/{self.req.id}', res.text)
        self.client.post(f'/staff/requests/{self.req.id}/remind_mark')
        log = ReminderLog.get(ReminderLog.request == self.req)
        self.assertIn('/client/requests/', log.message_snapshot)

    def test_revision_flow(self):
        res = self.client.post(f'/staff/requests/{self.req.id}/status', {'status': 'needs_revision', 'comment': 'fix'})
        self.assertEqual(res.status_code, 303)
        self.assertEqual(MaterialRequest.get_by_id(self.req.id).status, 'needs_revision')

    def test_csv_export_escapes_formulas(self):
        Submission.create(request=self.req, orig_filename='=cmd|calc.png', file_path=None,
                          submitted_by_name='@evil', file_size=1)
        res = self.client.get(f'/staff/projects/{self.project.id}/export.csv')
        self.assertEqual(res.status_code, 200)
        text = res.body.decode('utf-8-sig')
        self.assertIn("'=cmd|calc.png", text)
        self.assertIn("'@evil", text)

    def test_zip_download(self):
        path = os.path.join(settings.UPLOAD_DIR, 'abc.png')
        with open(path, 'wb') as f:
            f.write(b'PNGDATA')
        Submission.create(request=self.req, file_path='abc.png', orig_filename='logo.png',
                          submitted_by_name='C', file_size=7)
        self.req.status = 'submitted'
        self.req.save()
        res = self.client.get(f'/staff/projects/{self.project.id}/download.zip?status=submitted&status=checked')
        self.assertEqual(res.status_code, 200)
        with zipfile.ZipFile(io.BytesIO(res.body)) as zf:
            names = zf.namelist()
            self.assertEqual(len(names), 1)
            self.assertTrue(names[0].endswith('.png'))

    def test_delete_project_removes_files(self):
        path = os.path.join(settings.UPLOAD_DIR, 'del.png')
        with open(path, 'wb') as f:
            f.write(b'x')
        Submission.create(request=self.req, file_path='del.png', orig_filename='a.png',
                          submitted_by_name='C', file_size=1)
        res = self.client.post(f'/staff/projects/{self.project.id}/delete')
        self.assertEqual(res.status_code, 303)
        self.assertIsNone(Project.get_or_none(Project.id == self.project.id))
        self.assertFalse(os.path.exists(path))

    def test_delete_org_with_projects_is_rejected(self):
        res = self.client.post(f'/staff/clients/{self.org.id}/delete')
        self.assertEqual(res.status_code, 400)
        self.assertIsNotNone(ClientOrg.get_or_none(ClientOrg.id == self.org.id))

    def test_create_staff_with_invalid_role(self):
        res = self.client.post('/staff/users/new', {
            'username': 'x', 'display_name': 'X', 'password': STRONG_PASSWORD, 'role': 'superuser'})
        self.assertEqual(res.status_code, 200)
        self.assertIsNone(StaffUser.get_or_none(StaffUser.username == 'x'))

    def test_duplicate_username_shows_error(self):
        res = self.client.post('/staff/users/new', {
            'username': 'admin', 'display_name': 'X', 'password': STRONG_PASSWORD, 'role': 'staff_member'})
        self.assertEqual(res.status_code, 200)
        self.assertIn('既に使用されています', res.text)

    def test_member_restricted_to_assigned_projects(self):
        settings.RESTRICT_STAFF_TO_ASSIGNED_PROJECTS = True
        self.make_staff('member', role='staff_member')
        member = Client(self.app)
        member.login('staff', 'member', STRONG_PASSWORD)
        self.assertEqual(member.get(f'/staff/projects/{self.project.id}').status_code, 403)
        # 自分で作成した案件は閲覧できる
        res = member.post('/staff/projects/new', {'name': 'Mine', 'org_id': str(self.org.id)})
        self.assertEqual(res.status_code, 303)
        self.assertEqual(member.get(res.location).status_code, 200)

    def test_ui_label_reset_to_default(self):
        self.client.post('/staff/settings/labels', {'label_status_pending': 'まだ'})
        self.assertIn('まだ', self.client.get('/staff/').text)
        self.client.post('/staff/settings/labels', {'label_status_pending': ''})
        self.assertNotIn('まだ', self.client.get('/staff/').text)


class TestDemoMode(AppTestCase):
    def test_demo_mode_blocks_writes_but_allows_login(self):
        self.make_staff()
        settings.DEMO_MODE = True
        res = self.client.login('staff', 'admin', STRONG_PASSWORD)
        self.assertEqual(res.status_code, 303)
        res = self.client.post('/staff/clients/new', {'name': 'X'})
        self.assertEqual(res.status_code, 403)
        self.assertIn('デモモード', res.text)
        self.assertEqual(self.client.post('/staff/logout').status_code, 303)

    def test_demo_mode_login_with_legacy_hash(self):
        """v1.0 のデータベースのままデモモードで動かしても、ログイン状態が保たれること。"""
        import hashlib
        salt = b"another-secret-salt"
        key = hashlib.pbkdf2_hmac('sha256', STRONG_PASSWORD.encode(), salt, 100000)
        legacy = f"100000${salt.hex()}${key.hex()}"
        StaffUser.create(username='old', display_name='Old', role='staff_admin', password_hash=legacy)
        settings.PBKDF2_ITERATIONS = 600000  # 旧ハッシュが再ハッシュ対象になる本番と同じ設定
        settings.DEMO_MODE = True
        res = self.client.login('staff', 'old', STRONG_PASSWORD)
        self.assertEqual(res.status_code, 303)
        self.assertEqual(self.client.get('/staff/').status_code, 200)
        # デモモードなので DB のハッシュは変わらない
        self.assertEqual(StaffUser.get(StaffUser.username == 'old').password_hash, legacy)


class TestSeed(AppTestCase):
    def test_seed_runs(self):
        from submitflow.seed import seed
        seed()
        self.assertGreater(MaterialRequest.select().count(), 0)
        res = self.client.login('staff', 'admin', 'admin_pass_1234')
        self.assertEqual(res.status_code, 303)
        sub = Submission.select().where(Submission.file_path.is_null(False)).first()
        self.assertEqual(self.client.get(f'/staff/submissions/{sub.id}/download').status_code, 200)


class TestUI(AppTestCase):
    """画面の作り（CSP 準拠・集計表示・導線）の確認。"""

    INLINE_PATTERNS = [
        re.compile(r'<script(?![^>]*\bsrc=)[^>]*>', re.I),        # インラインスクリプト
        re.compile(r'\sstyle\s*=', re.I),                         # style 属性
        re.compile(r'\son[a-z]+\s*=', re.I),                      # onclick などのイベント属性
        re.compile(r'<style\b', re.I),                            # <style> 要素
    ]

    def setUp(self):
        super().setUp()
        from submitflow.seed import seed
        seed()

    def assert_csp_compliant(self, res, path):
        self.assertEqual(res.status_code, 200, f'{path}: {res.text[:300]}')
        self.assertIn("script-src 'self'", res.header('Content-Security-Policy') or '', path)
        for pattern in self.INLINE_PATTERNS:
            m = pattern.search(res.text)
            self.assertIsNone(m, f'{path}: CSP に反する記述 {m.group(0) if m else ""}')

    def test_staff_pages_are_csp_compliant(self):
        self.client.login('staff', 'admin', 'admin_pass_1234')
        project = Project.select().first()
        req = MaterialRequest.select().first()
        org = ClientOrg.select().first()
        for path in ('/staff/', '/staff/projects', '/staff/projects?filter=all', f'/staff/projects/{project.id}',
                     f'/staff/requests/{req.id}', '/staff/reminders', '/staff/clients',
                     f'/staff/clients/{org.id}/users', '/staff/users', '/staff/settings', '/staff/account',
                     f'/staff/projects/{project.id}/export.html'):
            self.assert_csp_compliant(self.client.get(path), path)

    def test_client_and_public_pages_are_csp_compliant(self):
        for path in ('/', '/staff/login', '/client/login', '/nope'):
            res = self.client.get(path)
            if path == '/nope':
                self.assertEqual(res.status_code, 404)
                continue
            self.assert_csp_compliant(res, path)
        self.client.login('client', 'user1@example.com', 'user_pass_1234')
        cuser = ClientUser.get(ClientUser.username == 'user1@example.com')
        project = Project.get(Project.org == cuser.org)
        req = project.requests.first()
        for path in ('/client/', f'/client/projects/{project.id}', f'/client/requests/{req.id}', '/client/account'):
            self.assert_csp_compliant(self.client.get(path), path)

    def test_static_assets(self):
        for path in ('/static/app.css', '/static/app.js', '/static/favicon.svg'):
            self.assertEqual(self.client.get(path).status_code, 200, path)

    def test_dashboard_shows_awaiting_review(self):
        self.client.login('staff', 'admin', 'admin_pass_1234')
        awaiting = MaterialRequest.get(MaterialRequest.status == 'submitted')
        text = self.client.get('/staff/').text
        self.assertIn('確認待ちの提出物', text)
        self.assertIn(f'/staff/requests/{awaiting.id}', text)

    def test_project_filters(self):
        self.client.login('staff', 'admin', 'admin_pass_1234')
        self.assertIn('採用特設サイト構築', self.client.get('/staff/projects?filter=all').text)
        self.assertNotIn('採用特設サイト構築', self.client.get('/staff/projects?filter=done').text)
        from urllib.parse import quote
        text = self.client.get('/staff/projects?filter=all&q=' + quote('コーポレート')).text
        self.assertIn('コーポレートサイトリニューアル', text)
        self.assertNotIn('新製品パンフレット制作', text)

    def test_client_project_groups_todo_first(self):
        self.client.login('client', 'user1@example.com', 'user_pass_1234')
        cuser = ClientUser.get(ClientUser.username == 'user1@example.com')
        project = Project.get(Project.org == cuser.org)
        text = self.client.get(f'/client/projects/{project.id}').text
        self.assertIn('ご対応をお願いしているもの', text)
        self.assertIn('提出期限', text)
        self.assertLess(text.index('ご対応をお願いしているもの'), text.index('提出済み（'))

    def test_client_submit_returns_to_project(self):
        self.client.login('client', 'user1@example.com', 'user_pass_1234')
        req = MaterialRequest.get(MaterialRequest.status == 'pending', MaterialRequest.kind != 'text')
        res = self.client.post(f'/client/requests/{req.id}/submit', {}, files={'file': ('logo.png', b'data')})
        self.assertEqual(res.status_code, 303)
        self.assertTrue(res.location.startswith(f'/client/projects/{req.project_id}'), res.location)
        self.assertIn('提出が完了しました', self.client.get(res.location).text)


if __name__ == '__main__':
    unittest.main()
