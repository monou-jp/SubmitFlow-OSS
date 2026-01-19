import os
import uuid
import datetime
from bottle import Bottle, request, redirect, abort, jinja2_view
from models import Project, MaterialRequest, Submission, ClientUser, RevisionComment, SystemSetting, LoginAttempt
from auth import (
    require_client, check_csrf, get_csrf_token, verify_password, set_session,
    clear_session, is_login_locked, record_login_attempt
)
from config import UPLOAD_DIR, MAX_UPLOAD_BYTES, ALLOWED_EXTENSIONS, UI_LABELS, DEMO_MODE

client_app = Bottle()
view = jinja2_view

def client_context(user, **kwargs):
    def get_due_status(due_date, status):
        if status == 'checked' or not due_date:
            return None
        today = datetime.date.today()
        if due_date < today:
            return 'overdue'
        if (due_date - today).days <= 3:
            return 'near'
        return None

    # Get DB labels if available
    labels = UI_LABELS.copy()
    try:
        db_settings = SystemSetting.select()
        for s in db_settings:
            if s.key.startswith('UI_LABEL_'):
                label_key = s.key.replace('UI_LABEL_', '')
                labels[label_key] = s.value
    except:
        pass

    ctx = {
        'user': user,
        'url_home': '/client',
        'url_logout': '/client/logout',
        'csrf_token': get_csrf_token(),
        'get_due_status': get_due_status,
        'today': datetime.date.today(),
        'ui_labels': labels,
        'RevisionComment': RevisionComment,
        'demo_mode': DEMO_MODE,
        'active_page': kwargs.get('active_page')
    }
    ctx.update(kwargs)
    return ctx

@client_app.get('/login')
@view('login.html')
def login_get():
    return {'portal_name': 'クライアント様', 'login_path': '/client/login', 'url_home': '/client', 'csrf_token': get_csrf_token(), 'demo_mode': DEMO_MODE}

@client_app.post('/login')
@view('login.html')
def login_post():
    username = request.forms.decode().get('username')
    password = request.forms.decode().get('password')
    ip_address = request.environ.get('REMOTE_ADDR')

    if is_login_locked(username, ip_address):
        return {'portal_name': 'クライアント様', 'login_path': '/client/login', 'url_home': '/client', 'csrf_token': get_csrf_token(), 'error': 'ログイン試行回数が上限を超えました。しばらく時間をおいてから再度お試しください。', 'demo_mode': DEMO_MODE}

    user = None
    try:
        user = ClientUser.get(ClientUser.username == username)
    except ClientUser.DoesNotExist:
        # Prevent username enumeration by always checking password
        verify_password(password, "100000$dummy$dummy")

    if user and verify_password(password, user.password_hash):
        if not user.is_active:
            return {'portal_name': 'クライアント様', 'login_path': '/client/login', 'url_home': '/client', 'csrf_token': get_csrf_token(), 'error': 'このアカウントは無効化されています', 'demo_mode': DEMO_MODE}
        record_login_attempt(username, ip_address, True)
        set_session(user.id, 'client')
        redirect('/client')

    record_login_attempt(username, ip_address, False)
    return {'portal_name': 'クライアント様', 'login_path': '/client/login', 'url_home': '/client', 'csrf_token': get_csrf_token(), 'error': 'ユーザー名またはパスワードが違います', 'demo_mode': DEMO_MODE}

@client_app.get('/logout')
def logout():
    clear_session()
    redirect('/client/login')

@client_app.get('/')
@require_client
@view('client/index.html')
def index(user):
    projects = Project.select().where(Project.org == user.org)
    return client_context(user, projects=projects, active_page='client_index')

@client_app.get('/projects/<id:int>')
@require_client
@view('client/project_detail.html')
def project_detail(user, id):
    try:
        project = Project.get_by_id(id)
    except Project.DoesNotExist:
        abort(404)
    if project.org != user.org:
        abort(403)
    requests = project.requests.order_by(MaterialRequest.sort_order.asc(), MaterialRequest.created_at.asc())
    return client_context(user, project=project, requests=requests, active_page='client_index')

@client_app.get('/requests/<id:int>')
@require_client
@view('client/request_submit.html')
def request_detail(user, id):
    try:
        req = MaterialRequest.get_by_id(id)
    except MaterialRequest.DoesNotExist:
        abort(404)
    if req.project.org != user.org:
        abort(403)
    return client_context(user, req=req, Submission=Submission, active_page='client_index')

@client_app.post('/requests/<id:int>/submit')
@view('client/request_submit.html')
@require_client
def request_submit(user, id):
    check_csrf()
    try:
        req = MaterialRequest.get_by_id(id)
    except MaterialRequest.DoesNotExist:
        abort(404)
    if req.project.org != user.org:
        abort(403)

    text_body = request.forms.decode().get('text_body')
    upload = request.files.get('file')
    
    file_path = None
    orig_filename = None
    content_type = None
    file_size = 0

    if upload:
        orig_filename = upload.filename
        ext = os.path.splitext(orig_filename)[1].lower()
        
        # Simple extension check
        allowed = False
        for kind, exts in ALLOWED_EXTENSIONS.items():
            if ext in exts:
                allowed = True
                break
        
        if not allowed:
            return client_context(user, req=req, error="許可されていないファイル形式です", Submission=Submission)

        # Size check
        # upload.file is a SpooledTemporaryFile or similar
        upload.file.seek(0, 2) # seek to end
        size = upload.file.tell()
        upload.file.seek(0) # reset
        if size > MAX_UPLOAD_BYTES:
            return client_context(user, req=req, error=f"ファイルサイズが上限（{MAX_UPLOAD_BYTES//1024//1024}MB）を超えています", Submission=Submission)
        
        # Save file with UUID
        filename = f"{uuid.uuid4()}{ext}"
        file_path = filename
        full_path = os.path.join(UPLOAD_DIR, filename)
        upload.save(full_path)
        file_size = os.path.getsize(full_path)
        content_type = upload.content_type

    Submission.create(
        request=req,
        text_body=text_body,
        file_path=file_path,
        orig_filename=orig_filename,
        content_type=content_type,
        file_size=file_size,
        submitted_by_name=user.display_name,
        submitted_by_user=user
    )

    req.status = 'submitted'
    req.save()

    redirect(f'/client/projects/{req.project.id}')
