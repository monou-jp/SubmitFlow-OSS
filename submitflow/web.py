"""ルーティング間で共有するヘルパー。"""
import datetime
import os
import re
import urllib.parse

import bottle
from bottle import request, redirect

from submitflow import settings, __version__
from submitflow.models import (
    db, SystemSetting, Submission, RevisionComment, ReminderLog, MaterialRequest, ProjectStaff, Project,
)

TEMPLATE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'templates')
# bottle はテンプレートのキャッシュキーに lookup リストの id() を使うので、同じリストを使い回す
TEMPLATE_LOOKUP = [TEMPLATE_DIR]
TEMPLATE_SETTINGS = {'autoescape': True}


def view(template_name):
    """自動エスケープを有効にした Jinja2 ビューデコレーター。"""
    return bottle.view(
        template_name,
        template_adapter=bottle.Jinja2Template,
        template_lookup=TEMPLATE_LOOKUP,
        template_settings=TEMPLATE_SETTINGS,
    )


def render(template_name, **context):
    return bottle.template(
        template_name,
        template_adapter=bottle.Jinja2Template,
        template_lookup=TEMPLATE_LOOKUP,
        template_settings=TEMPLATE_SETTINGS,
        **context,
    )


# ---------------------------------------------------------------------------
# フォーム入力
# ---------------------------------------------------------------------------

def form_value(name, default='', max_length=None):
    """フォーム値を UTF-8 として取得し、前後の空白を除去する。"""
    value = request.forms.getunicode(name)
    if value is None:
        return default
    value = value.strip()
    if max_length is not None:
        value = value[:max_length]
    return value


def form_values(name):
    return [v for v in request.forms.decode().getall(name)]


def parse_date(value):
    """'YYYY-MM-DD' を date に変換する。空なら None、不正なら ValueError。"""
    if not value:
        return None
    return datetime.datetime.strptime(value, '%Y-%m-%d').date()


def parse_int(value, default=None):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def is_safe_url(url):
    """http / https の URL のみ許可する（javascript: などを防ぐ）。"""
    if not url:
        return False
    parsed = urllib.parse.urlparse(url)
    return parsed.scheme in ('http', 'https') and bool(parsed.netloc)


def _with_msg(path, query, msg):
    params = [(k, v) for k, v in urllib.parse.parse_qsl(query or '') if k != 'msg']
    if msg:
        params.append(('msg', msg))
    return path + (('?' + urllib.parse.urlencode(params)) if params else '')


def redirect_back(default, prefix, msg=None):
    """Referer が同一サイトの prefix 配下であればそこへ戻る（オープンリダイレクト対策）。"""
    referer = request.headers.get('Referer', '')
    if referer:
        parsed = urllib.parse.urlparse(referer)
        same_host = not parsed.netloc or parsed.netloc == request.urlparts.netloc
        if same_host and parsed.path.startswith(prefix) and not parsed.path.startswith('//'):
            redirect(_with_msg(parsed.path, parsed.query, msg))
    path, _, query = default.partition('?')
    redirect(_with_msg(path, query, msg))


def sanitize_filename(name):
    """ダウンロード／ZIP 内のファイル名として安全な文字列にする。"""
    if not name:
        return "unnamed"
    name = "".join(c for c in name if c.isprintable())
    name = re.sub(r'[\\/*?:"<>|\r\n\t]', '_', name)
    name = name.strip(' .') or "unnamed"
    if len(name) > 150:
        root, ext = os.path.splitext(name)
        name = root[:150 - len(ext[:20])] + ext[:20]
    return name


def content_disposition(filename):
    safe = sanitize_filename(filename)
    ascii_fallback = safe.encode('ascii', 'replace').decode('ascii').replace('?', '_').replace('"', '_')
    quoted = urllib.parse.quote(safe)
    return f"attachment; filename=\"{ascii_fallback}\"; filename*=UTF-8''{quoted}"


def csv_safe(value):
    """CSV インジェクション（数式実行）対策。"""
    if value is None:
        return ''
    if isinstance(value, str) and value[:1] in ('=', '+', '-', '@', '\t', '\r'):
        return "'" + value
    return value


# ---------------------------------------------------------------------------
# 表示用
# ---------------------------------------------------------------------------

def load_ui_labels():
    labels = dict(settings.UI_LABELS)
    for s in SystemSetting.select().where(SystemSetting.key.startswith('UI_LABEL_')):
        labels[s.key[len('UI_LABEL_'):]] = s.value
    return labels


def due_status(due_date, status):
    if status == 'checked' or not due_date:
        return None
    if isinstance(due_date, str):
        try:
            due_date = parse_date(due_date)
        except ValueError:
            return None
    today = datetime.date.today()
    if due_date < today:
        return 'overdue'
    if (due_date - today).days <= settings.REMIND_SOON_DAYS:
        return 'near'
    return None


def summarize(requests):
    """提出依頼の一覧から、ステータス別件数・期限超過件数・進捗率を集計する。"""
    s = {'total': 0, 'pending': 0, 'submitted': 0, 'needs_revision': 0, 'checked': 0,
         'overdue': 0, 'soon': 0}
    for r in requests:
        s['total'] += 1
        if r.status in s:
            s[r.status] += 1
        ds = due_status(r.due_date, r.status)
        if ds == 'overdue':
            s['overdue'] += 1
        elif ds == 'near':
            s['soon'] += 1
    s['progress'] = int(round(100 * s['checked'] / s['total'])) if s['total'] else 0
    # クライアントが対応すべき件数（未提出・要修正）
    s['todo'] = s['pending'] + s['needs_revision']
    return s


def project_summaries(project_ids=None):
    """案件ID → summarize() の結果。project_ids が None なら全案件。"""
    query = MaterialRequest.select(MaterialRequest.project, MaterialRequest.status, MaterialRequest.due_date)
    if project_ids is not None:
        if not project_ids:
            return {}
        query = query.where(MaterialRequest.project.in_(list(project_ids)))
    grouped = {}
    for r in query:
        grouped.setdefault(r.project_id, []).append(r)
    empty = summarize([])
    result = {pid: summarize(reqs) for pid, reqs in grouped.items()}
    if project_ids is not None:
        for pid in project_ids:
            result.setdefault(pid, dict(empty))
    return _DefaultSummary(result, empty)


class _DefaultSummary(dict):
    """存在しない案件IDには空の集計を返す dict。"""

    def __init__(self, data, default):
        super().__init__(data)
        self._default = default

    def __missing__(self, key):
        return dict(self._default)


def latest_submissions(request_ids):
    """提出依頼ID → 最新の Submission。"""
    if not request_ids:
        return {}
    latest = {}
    for sub in (Submission.select()
                .where(Submission.request.in_(list(request_ids)))
                .order_by(Submission.created_at.asc(), Submission.id.asc())):
        latest[sub.request_id] = sub
    return latest


def base_context(**kwargs):
    from submitflow.auth import get_csrf_token
    ctx = {
        'csrf_token': get_csrf_token(),
        'get_due_status': due_status,
        'today': datetime.date.today(),
        'now': datetime.datetime.now(),
        'remind_soon_days': settings.REMIND_SOON_DAYS,
        'ui_labels': load_ui_labels(),
        'demo_mode': settings.DEMO_MODE,
        'version': __version__,
        'base_url': public_base_url(),
        'max_upload_mb': settings.MAX_UPLOAD_BYTES // 1024 // 1024,
        'RevisionComment': RevisionComment,
        'ReminderLog': ReminderLog,
        'Submission': Submission,
        'active_page': None,
        'error': None,
        'message': None,
    }
    flash = request.query.getunicode('msg')
    if flash in FLASH_MESSAGES:
        ctx['message'] = FLASH_MESSAGES[flash]
    ctx.update(kwargs)
    return ctx


FLASH_MESSAGES = {
    'saved': '保存しました。',
    'created': '作成しました。',
    'deleted': '削除しました。',
    'password_changed': 'パスワードを変更しました。',
    'submitted': '提出が完了しました。ありがとうございました。担当者が内容を確認します。',
    'checked': '確認済みにしました。',
    'revision': '差し戻しました。クライアントの画面に修正依頼が表示されます。',
    'status': 'ステータスを変更しました。',
    'reminded': '催促済みとして記録しました。',
    'user_created': 'ユーザーを作成しました。ログイン情報を安全な方法でお伝えください。',
}


def public_base_url():
    if settings.BASE_URL:
        return settings.BASE_URL.rstrip('/')
    from submitflow.auth import is_https
    scheme = 'https' if is_https() else request.urlparts.scheme
    return f"{scheme}://{request.urlparts.netloc}"


def build_reminder_message(req):
    submit_url = f"{public_base_url()}/client/requests/{req.id}"
    return settings.REMINDER_TEMPLATE_TEXT.format(
        project_name=req.project.name,
        client_name=req.project.org.name,
        request_title=req.title,
        due_date=req.due_date or "未設定",
        submit_url=submit_url,
    )


# ---------------------------------------------------------------------------
# 削除（関連データとアップロードファイルも削除する）
# ---------------------------------------------------------------------------

def _remove_upload(file_path):
    if not file_path:
        return
    full = os.path.join(settings.UPLOAD_DIR, os.path.basename(file_path))
    try:
        if os.path.isfile(full):
            os.remove(full)
    except OSError:
        pass


def delete_request(req):
    files = []
    with db.atomic():
        sub_ids = [s.id for s in req.submissions]
        files = [s.file_path for s in req.submissions]
        RevisionComment.delete().where(RevisionComment.request == req).execute()
        if sub_ids:
            RevisionComment.delete().where(RevisionComment.submission.in_(sub_ids)).execute()
        ReminderLog.delete().where(ReminderLog.request == req).execute()
        Submission.delete().where(Submission.request == req).execute()
        MaterialRequest.delete().where(MaterialRequest.id == req.id).execute()
    for f in files:
        _remove_upload(f)


def delete_project(project):
    with db.atomic():
        for req in list(project.requests):
            delete_request(req)
        ProjectStaff.delete().where(ProjectStaff.project == project).execute()
        Project.delete().where(Project.id == project.id).execute()
