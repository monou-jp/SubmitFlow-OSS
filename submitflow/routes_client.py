import datetime
import logging
import os
import uuid

from bottle import Bottle, request, redirect, abort, static_file, HTTPResponse

from submitflow import settings
from submitflow.models import db, Project, MaterialRequest, Submission, ClientUser
from submitflow.auth import (
    require_client, check_csrf, set_session, clear_session, is_login_locked, record_login_attempt,
    authenticate, verify_password, check_password_strength, hash_password, client_ip,
)
from submitflow.web import (
    view, base_context, form_value, content_disposition, summarize, project_summaries, latest_submissions,
)

logger = logging.getLogger(__name__)

client_app = Bottle()

LOGIN_CONTEXT = {'portal_name': 'クライアント様', 'login_path': '/client/login', 'url_home': '/client'}


def client_context(user, **kwargs):
    ctx = base_context(user=user, url_home='/client/', url_logout='/client/logout', is_staff=False)
    ctx.update(kwargs)
    return ctx


def get_own_request(user, request_id):
    req = MaterialRequest.get_or_none(MaterialRequest.id == request_id)
    if req is None:
        abort(404)
    if req.project.org_id != user.org_id:
        abort(403)
    return req


# ---------------------------------------------------------------------------
# ログイン / ログアウト / アカウント
# ---------------------------------------------------------------------------

@client_app.get('/login')
@view('login.html')
def login_get():
    return base_context(**LOGIN_CONTEXT)


@client_app.post('/login')
@view('login.html')
def login_post():
    check_csrf()
    username = form_value('username', max_length=150)
    password = request.forms.getunicode('password') or ''
    ip_address = client_ip()

    if is_login_locked(username, ip_address):
        return base_context(error='ログイン試行回数が上限を超えました。しばらく時間をおいてから再度お試しください。', **LOGIN_CONTEXT)

    user = authenticate(ClientUser, username, password)
    if user and user.is_active:
        record_login_attempt(username, ip_address, True)
        set_session(user, 'client')
        redirect('/client')

    record_login_attempt(username, ip_address, False)
    return base_context(error='ユーザー名またはパスワードが違います', **LOGIN_CONTEXT)


@client_app.post('/logout')
def logout():
    check_csrf()
    clear_session()
    redirect('/client/login')


@client_app.get('/account')
@require_client
@view('account.html')
def account_get(user):
    return client_context(user, account_path='/client/account')


@client_app.post('/account/password')
@require_client
@view('account.html')
def account_change_password(user):
    check_csrf()
    current = request.forms.getunicode('current_password') or ''
    new = request.forms.getunicode('new_password') or ''
    confirm = request.forms.getunicode('new_password_confirm') or ''
    if not verify_password(current, user.password_hash):
        return client_context(user, account_path='/client/account', error='現在のパスワードが正しくありません。')
    if new != confirm:
        return client_context(user, account_path='/client/account', error='新しいパスワードが一致しません。')
    ok, msg = check_password_strength(new)
    if not ok:
        return client_context(user, account_path='/client/account', error=msg)
    user.password_hash = hash_password(new)
    user.updated_at = datetime.datetime.now()
    user.save()
    set_session(user, 'client')
    redirect('/client/account?msg=password_changed')


# ---------------------------------------------------------------------------
# 案件・提出
# ---------------------------------------------------------------------------

@client_app.get('/')
@require_client
@view('client/index.html')
def index(user):
    projects = list(Project.select().where(Project.org == user.org_id).order_by(Project.created_at.desc()))
    summaries = project_summaries([p.id for p in projects])
    total_todo = sum(summaries[p.id]['todo'] for p in projects)
    return client_context(user, projects=projects, summaries=summaries, total_todo=total_todo,
                          active_page='client_index')


@client_app.get('/projects/<id:int>')
@require_client
@view('client/project_detail.html')
def project_detail(user, id):
    project = Project.get_or_none(Project.id == id)
    if project is None:
        abort(404)
    if project.org_id != user.org_id:
        abort(403)
    requests = list(project.requests.order_by(MaterialRequest.sort_order.asc(), MaterialRequest.created_at.asc()))
    # 「対応が必要なもの」と「提出済み・確認済み」に分けて表示する
    todo = [r for r in requests if r.status in ('pending', 'needs_revision')]
    todo.sort(key=lambda r: (r.status != 'needs_revision', r.due_date is None, r.due_date or datetime.date.max,
                             r.sort_order))
    done = [r for r in requests if r.status not in ('pending', 'needs_revision')]
    return client_context(user, project=project, todo=todo, done=done, summary=summarize(requests),
                          latest=latest_submissions([r.id for r in requests]), active_page='client_index')


def _submit_context(user, req, **kwargs):
    submissions = list(req.submissions.order_by(Submission.created_at.desc(), Submission.id.desc()))
    return client_context(user, req=req, submissions=submissions,
                          allowed_extensions=sorted(settings.all_allowed_extensions()),
                          max_upload_bytes=settings.MAX_UPLOAD_BYTES, active_page='client_index', **kwargs)


@client_app.get('/requests/<id:int>')
@require_client
@view('client/request_submit.html')
def request_detail(user, id):
    req = get_own_request(user, id)
    return _submit_context(user, req)


@client_app.post('/requests/<id:int>/submit')
@require_client
@view('client/request_submit.html')
def request_submit(user, id):
    # 上限を大きく超えるリクエストは本文を読む前に拒否する
    if request.content_length > settings.MAX_UPLOAD_BYTES + settings.MAX_TEXT_LENGTH * 4 + 64 * 1024:
        req = get_own_request(user, id)
        return _submit_context(user, req, error=f"ファイルサイズが上限（{settings.MAX_UPLOAD_BYTES // 1024 // 1024}MB）を超えています")

    check_csrf()
    req = get_own_request(user, id)
    if req.status == 'checked':
        return _submit_context(user, req, error="この依頼は確認済みのため、再提出はできません。")

    text_body = (request.forms.getunicode('text_body') or '').strip()
    upload = request.files.get('file')

    if len(text_body) > settings.MAX_TEXT_LENGTH:
        return _submit_context(user, req, error=f"テキストは{settings.MAX_TEXT_LENGTH}文字以内で入力してください。")
    if req.kind == 'text':
        if not text_body:
            return _submit_context(user, req, error="内容を入力してください。")
    elif upload is None or not upload.raw_filename:
        return _submit_context(user, req, error="ファイルを選択してください。")

    file_path = orig_filename = content_type = None
    file_size = 0
    if upload is not None and upload.raw_filename:
        orig_filename = os.path.basename(upload.raw_filename.replace('\\', '/'))[:200]
        ext = os.path.splitext(orig_filename)[1].lower()
        if ext not in settings.all_allowed_extensions():
            return _submit_context(user, req, error="許可されていないファイル形式です。")

        upload.file.seek(0, os.SEEK_END)
        size = upload.file.tell()
        upload.file.seek(0)
        if size > settings.MAX_UPLOAD_BYTES:
            return _submit_context(user, req, error=f"ファイルサイズが上限（{settings.MAX_UPLOAD_BYTES // 1024 // 1024}MB）を超えています")
        if size == 0:
            return _submit_context(user, req, error="空のファイルは提出できません。")

        # 保存名は推測不能な UUID にし、元のファイル名は DB にのみ保存する
        file_path = f"{uuid.uuid4().hex}{ext}"
        upload.save(os.path.join(settings.UPLOAD_DIR, file_path))
        file_size = size
        content_type = (upload.content_type or '')[:100] or None

    with db.atomic():
        Submission.create(
            request=req,
            text_body=text_body or None,
            file_path=file_path,
            orig_filename=orig_filename,
            content_type=content_type,
            file_size=file_size,
            submitted_by_name=user.display_name,
            submitted_by_user=user,
        )
        req.status = 'submitted'
        req.updated_at = datetime.datetime.now()
        req.save()
        Project.update(updated_at=req.updated_at).where(Project.id == req.project_id).execute()
    logger.info("submission: request=%s user=%s file=%s", req.id, user.username, orig_filename)
    redirect(f'/client/projects/{req.project_id}?msg=submitted')


@client_app.get('/submissions/<id:int>/download')
@require_client
def download_own_submission(user, id):
    sub = Submission.get_or_none(Submission.id == id)
    if sub is None or not sub.file_path:
        abort(404)
    if sub.request.project.org_id != user.org_id:
        abort(403)
    res = static_file(os.path.basename(sub.file_path), root=settings.UPLOAD_DIR, download=True)
    if isinstance(res, HTTPResponse) and res.status_code == 200:
        res.set_header('Content-Disposition', content_disposition(sub.orig_filename))
    return res
