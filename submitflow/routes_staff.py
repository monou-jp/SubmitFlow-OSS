import csv
import datetime
import io
import logging
import os
import tempfile
import zipfile

from bottle import Bottle, request, redirect, abort, static_file, response, HTTPResponse
from peewee import fn, IntegrityError

from submitflow import settings
from submitflow.models import (
    db, ClientOrg, ClientUser, Project, MaterialRequest, Submission, StaffUser, RevisionComment,
    ReminderLog, ProjectStaff, SystemSetting, STATUSES, KINDS, STAFF_ROLES,
)
from submitflow.auth import (
    require_staff, require_admin, check_csrf, hash_password, set_session, clear_session,
    can_access_project, accessible_project_ids, is_login_locked, record_login_attempt,
    check_password_strength, authenticate, verify_password, client_ip, is_admin,
)
from submitflow.web import (
    view, base_context, form_value, form_values, parse_date, parse_int, is_safe_url, redirect_back,
    sanitize_filename, content_disposition, csv_safe, build_reminder_message, delete_request,
    delete_project, summarize, project_summaries, latest_submissions,
)

logger = logging.getLogger(__name__)

staff_app = Bottle()

LOGIN_CONTEXT = {'portal_name': '制作担当者', 'login_path': '/staff/login', 'url_home': '/staff'}


def staff_context(user, **kwargs):
    ctx = base_context(user=user, url_home='/staff/', url_logout='/staff/logout', is_staff=True)
    # サイドバーのバッジ用の件数
    today = datetime.date.today()
    visible = restrict_requests(MaterialRequest.select(), user)
    ctx['nav_counts'] = {
        'awaiting': visible.where(MaterialRequest.status == 'submitted').count(),
        'overdue': visible.where((MaterialRequest.due_date < today) & (MaterialRequest.status != 'checked')).count(),
    }
    ctx.update(kwargs)
    return ctx


def visible_projects(user):
    query = Project.select(Project, ClientOrg).join(ClientOrg)
    ids = accessible_project_ids(user)
    if ids is not None:
        query = query.where(Project.id.in_(ids))
    return query


def get_or_404(model, pk):
    obj = model.get_or_none(model.id == pk)
    if obj is None:
        abort(404)
    return obj


def get_project_or_403(user, project_id):
    project = get_or_404(Project, project_id)
    if not can_access_project(user, project):
        abort(403, "Access denied to this project")
    return project


def get_request_or_403(user, request_id):
    req = get_or_404(MaterialRequest, request_id)
    if not can_access_project(user, req.project):
        abort(403)
    return req


def require_admin_role(user):
    if not is_admin(user):
        abort(403, "Admin access required")


def restrict_requests(query, user):
    ids = accessible_project_ids(user)
    if ids is None:
        return query
    return query.where(MaterialRequest.project.in_(ids))


# ---------------------------------------------------------------------------
# ログイン / ログアウト / アカウント
# ---------------------------------------------------------------------------

@staff_app.get('/login')
@view('login.html')
def login_get():
    return base_context(**LOGIN_CONTEXT)


@staff_app.post('/login')
@view('login.html')
def login_post():
    check_csrf()
    username = form_value('username', max_length=150)
    password = request.forms.getunicode('password') or ''
    ip_address = client_ip()

    if is_login_locked(username, ip_address):
        return base_context(error='ログイン試行回数が上限を超えました。しばらく時間をおいてから再度お試しください。', **LOGIN_CONTEXT)

    user = authenticate(StaffUser, username, password)
    if user and user.is_active:
        record_login_attempt(username, ip_address, True)
        set_session(user, 'staff')
        logger.info("staff login: %s from %s", username, ip_address)
        redirect('/staff')

    record_login_attempt(username, ip_address, False)
    # 無効化されたアカウントかどうかは区別せずに返す（アカウントの存在を推測させない）
    return base_context(error='ユーザー名またはパスワードが違います', **LOGIN_CONTEXT)


@staff_app.post('/logout')
def logout():
    check_csrf()
    clear_session()
    redirect('/staff/login')


@staff_app.get('/account')
@require_staff
@view('account.html')
def account_get(user):
    return staff_context(user, account_path='/staff/account')


@staff_app.post('/account/password')
@require_staff
@view('account.html')
def account_change_password(user):
    check_csrf()
    current = request.forms.getunicode('current_password') or ''
    new = request.forms.getunicode('new_password') or ''
    confirm = request.forms.getunicode('new_password_confirm') or ''
    if not verify_password(current, user.password_hash):
        return staff_context(user, account_path='/staff/account', error='現在のパスワードが正しくありません。')
    if new != confirm:
        return staff_context(user, account_path='/staff/account', error='新しいパスワードが一致しません。')
    ok, msg = check_password_strength(new)
    if not ok:
        return staff_context(user, account_path='/staff/account', error=msg)
    user.password_hash = hash_password(new)
    user.updated_at = datetime.datetime.now()
    user.save()
    set_session(user, 'staff')  # 他の端末のセッションは無効になる
    redirect('/staff/account?msg=password_changed')


# ---------------------------------------------------------------------------
# ダッシュボード
# ---------------------------------------------------------------------------

@staff_app.get('/')
@require_staff
@view('staff/index.html')
def index(user):
    today = datetime.date.today()
    soon = today + datetime.timedelta(days=settings.REMIND_SOON_DAYS)
    base = restrict_requests(MaterialRequest.select(MaterialRequest, Project, ClientOrg)
                             .join(Project).join(ClientOrg), user)
    open_ = base.where(MaterialRequest.status != 'checked')

    awaiting = list(base.where(MaterialRequest.status == 'submitted')
                    .order_by(MaterialRequest.updated_at.asc()).limit(20))
    attention = list(open_.where(MaterialRequest.due_date <= soon)
                     .where(MaterialRequest.status != 'submitted')
                     .order_by(MaterialRequest.due_date.asc()).limit(10))
    stats = {
        'awaiting': base.where(MaterialRequest.status == 'submitted').count(),
        'overdue': open_.where(MaterialRequest.due_date < today).count(),
        'soon': open_.where((MaterialRequest.due_date >= today) & (MaterialRequest.due_date <= soon)).count(),
        'needs_revision': base.where(MaterialRequest.status == 'needs_revision').count(),
        'pending': base.where(MaterialRequest.status == 'pending').count(),
    }

    recent = Submission.select(Submission, MaterialRequest, Project).join(MaterialRequest).join(Project)
    ids = accessible_project_ids(user)
    if ids is not None:
        recent = recent.where(MaterialRequest.project.in_(ids))
    recent_submissions = list(recent.order_by(Submission.created_at.desc()).limit(8))

    projects = list(visible_projects(user).order_by(Project.updated_at.desc()))
    summaries = project_summaries([p.id for p in projects])
    active_projects = [p for p in projects if summaries[p.id]['total'] == 0
                       or summaries[p.id]['checked'] < summaries[p.id]['total']][:6]

    return staff_context(user, stats=stats, awaiting=awaiting, attention=attention,
                         recent_submissions=recent_submissions, active_projects=active_projects,
                         summaries=summaries, orgs=ClientOrg.select().order_by(ClientOrg.name.asc()),
                         active_page='staff_index')


# ---------------------------------------------------------------------------
# クライアント組織
# ---------------------------------------------------------------------------

@staff_app.get('/clients')
@require_staff
@view('staff/clients.html')
def clients_list(user):
    q = (request.query.getunicode('q') or '').strip()
    orgs = ClientOrg.select().order_by(ClientOrg.name.asc())
    if q:
        orgs = orgs.where(ClientOrg.name.contains(q))
    orgs = list(orgs)
    user_counts = dict(ClientUser.select(ClientUser.org, fn.COUNT(ClientUser.id))
                       .group_by(ClientUser.org).tuples())
    project_counts = dict(Project.select(Project.org, fn.COUNT(Project.id))
                          .group_by(Project.org).tuples())
    return staff_context(user, orgs=orgs, q=q, user_counts=user_counts, project_counts=project_counts,
                         active_page='staff_clients')


@staff_app.post('/clients/new')
@require_staff
def client_create(user):
    check_csrf()
    name = form_value('name', max_length=200)
    if not name:
        redirect('/staff/clients')
    org = ClientOrg.create(name=name)
    redirect(f'/staff/clients/{org.id}/users?msg=created')


@staff_app.post('/clients/<id:int>/edit')
@require_staff
def client_edit(user, id):
    check_csrf()
    org = get_or_404(ClientOrg, id)
    name = form_value('name', max_length=200)
    if name:
        org.name = name
        org.updated_at = datetime.datetime.now()
        org.save()
    redirect(f'/staff/clients/{id}/users?msg=saved')


@staff_app.post('/clients/<id:int>/delete')
@require_staff
def client_delete(user, id):
    check_csrf()
    require_admin_role(user)
    org = get_or_404(ClientOrg, id)
    if org.projects.count() > 0:
        abort(400, "案件が残っているため削除できません。先に案件を削除してください。")
    with db.atomic():
        user_ids = [u.id for u in org.users]
        if user_ids:
            Submission.update(submitted_by_user=None).where(Submission.submitted_by_user.in_(user_ids)).execute()
        ClientUser.delete().where(ClientUser.org == org).execute()
        ClientOrg.delete().where(ClientOrg.id == org.id).execute()
    redirect('/staff/clients?msg=deleted')


def _org_context(user, org, **kwargs):
    projects = list(Project.select().where(Project.org == org).order_by(Project.created_at.desc()))
    ids = accessible_project_ids(user)
    if ids is not None:
        projects = [p for p in projects if p.id in ids]
    return staff_context(user, org=org, projects=projects,
                         summaries=project_summaries([p.id for p in projects]),
                         users=list(org.users.order_by(ClientUser.created_at.asc())),
                         active_page='staff_clients', **kwargs)


@staff_app.get('/clients/<id:int>/users')
@require_staff
@view('staff/client_users.html')
def client_users_list(user, id):
    org = get_or_404(ClientOrg, id)
    return _org_context(user, org)


@staff_app.post('/clients/<id:int>/users/new')
@require_staff
@view('staff/client_users.html')
def client_user_create(user, id):
    check_csrf()
    org = get_or_404(ClientOrg, id)
    username = form_value('username', max_length=150)
    display_name = form_value('display_name', max_length=100)
    password = request.forms.getunicode('password') or ''

    if not username or not display_name:
        return _org_context(user, org, error='ユーザー名と表示名は必須です。')
    ok, msg = check_password_strength(password)
    if not ok:
        return _org_context(user, org, error=msg)
    try:
        with db.atomic():
            ClientUser.create(org=org, username=username, password_hash=hash_password(password),
                              display_name=display_name)
    except IntegrityError:
        return _org_context(user, org, error="このユーザー名は既に使用されています。")
    redirect(f'/staff/clients/{id}/users?msg=user_created')


@staff_app.post('/clients/users/<uid:int>/toggle')
@require_staff
def client_user_toggle(user, uid):
    check_csrf()
    cuser = get_or_404(ClientUser, uid)
    cuser.is_active = not cuser.is_active
    cuser.updated_at = datetime.datetime.now()
    cuser.save()
    redirect(f'/staff/clients/{cuser.org_id}/users?msg=saved')


@staff_app.post('/clients/users/<uid:int>/reset_password')
@require_staff
@view('staff/client_users.html')
def client_user_reset_password(user, uid):
    check_csrf()
    cuser = get_or_404(ClientUser, uid)
    password = request.forms.getunicode('password') or ''
    ok, msg = check_password_strength(password)
    if not ok:
        return _org_context(user, cuser.org, error=msg)
    cuser.password_hash = hash_password(password)
    cuser.updated_at = datetime.datetime.now()
    cuser.save()
    redirect(f'/staff/clients/{cuser.org_id}/users?msg=password_changed')


# ---------------------------------------------------------------------------
# 案件
# ---------------------------------------------------------------------------

PROJECT_FILTERS = {
    'active': '進行中',
    'awaiting': '確認待ちあり',
    'overdue': '期限超過あり',
    'done': '完了',
    'all': 'すべて',
}


@staff_app.get('/projects')
@require_staff
@view('staff/projects.html')
def projects_list(user):
    q = (request.query.getunicode('q') or '').strip()
    org_id = parse_int(request.query.get('org'))
    status_filter = request.query.get('filter') or 'active'
    if status_filter not in PROJECT_FILTERS:
        status_filter = 'active'

    query = visible_projects(user).order_by(Project.updated_at.desc())
    if q:
        query = query.where(Project.name.contains(q) | ClientOrg.name.contains(q))
    if org_id:
        query = query.where(Project.org == org_id)
    projects = list(query)
    summaries = project_summaries([p.id for p in projects])

    def is_done(p):
        s = summaries[p.id]
        return s['total'] > 0 and s['checked'] == s['total']

    filters = {
        'active': lambda p: not is_done(p),
        'awaiting': lambda p: summaries[p.id]['submitted'] > 0,
        'overdue': lambda p: summaries[p.id]['overdue'] > 0,
        'done': is_done,
        'all': lambda p: True,
    }
    counts = {k: sum(1 for p in projects if f(p)) for k, f in filters.items()}
    projects = [p for p in projects if filters[status_filter](p)]
    orgs = ClientOrg.select().order_by(ClientOrg.name.asc())
    return staff_context(user, projects=projects, orgs=orgs, summaries=summaries, q=q, org_id=org_id,
                         status_filter=status_filter, filter_labels=PROJECT_FILTERS, filter_counts=counts,
                         active_page='staff_projects')


@staff_app.post('/projects/new')
@require_staff
def project_create(user):
    check_csrf()
    name = form_value('name', max_length=200)
    description = form_value('description', max_length=5000)
    org = ClientOrg.get_or_none(ClientOrg.id == parse_int(form_value('org_id')))
    if not name or org is None:
        redirect('/staff/projects')
    with db.atomic():
        project = Project.create(name=name, org=org, description=description or None)
        # 担当者のみ閲覧可の設定時は、作成者を自動的に担当者にする（作成直後に見えなくなるのを防ぐ）
        if not is_admin(user):
            ProjectStaff.create(project=project, staff=user)
    redirect(f'/staff/projects/{project.id}?msg=created')


@staff_app.get('/projects/<id:int>')
@require_staff
@view('staff/project_detail.html')
def project_detail(user, id):
    project = get_project_or_403(user, id)
    requests = list(project.requests.order_by(MaterialRequest.sort_order.asc(), MaterialRequest.created_at.asc()))
    all_staffs = StaffUser.select().where(StaffUser.is_active == True)  # noqa: E712
    assigned = [ps.staff for ps in project.assigned_staffs]
    return staff_context(user, project=project, requests=requests, all_staffs=all_staffs,
                         assigned=assigned, assigned_staff_ids=[s.id for s in assigned],
                         summary=summarize(requests), latest=latest_submissions([r.id for r in requests]),
                         kinds=KINDS, active_page='staff_projects')


@staff_app.post('/projects/<id:int>/edit')
@require_staff
def project_edit(user, id):
    check_csrf()
    project = get_project_or_403(user, id)
    name = form_value('name', max_length=200)
    if name:
        project.name = name
        project.description = form_value('description', max_length=5000) or None
        project.updated_at = datetime.datetime.now()
        project.save()
    redirect(f'/staff/projects/{id}?msg=saved')


@staff_app.post('/projects/<id:int>/delete')
@require_staff
def project_delete(user, id):
    check_csrf()
    require_admin_role(user)
    project = get_project_or_403(user, id)
    delete_project(project)
    logger.info("project deleted: id=%s by %s", id, user.username)
    redirect('/staff/projects?msg=deleted')


@staff_app.post('/projects/<id:int>/assign_staff')
@require_staff
def project_assign_staff(user, id):
    check_csrf()
    require_admin_role(user)
    project = get_or_404(Project, id)
    staff_ids = {parse_int(v) for v in form_values('staff_ids')}
    staffs = StaffUser.select().where(StaffUser.id.in_([s for s in staff_ids if s is not None]))
    with db.atomic():
        ProjectStaff.delete().where(ProjectStaff.project == project).execute()
        for s in staffs:
            ProjectStaff.create(project=project, staff=s)
    redirect(f'/staff/projects/{id}?msg=saved')


# ---------------------------------------------------------------------------
# 提出依頼（MaterialRequest）
# ---------------------------------------------------------------------------

def _read_request_form():
    """提出依頼フォームを検証し (値の dict, エラーメッセージ) を返す。"""
    data = {
        'title': form_value('title', max_length=200),
        'description': form_value('description', max_length=10000),
        'kind': form_value('kind'),
        'is_required': form_value('is_required') == '1',
        'internal_note': form_value('internal_note', max_length=10000) or None,
        'desired_format': form_value('desired_format', max_length=200) or None,
        'reference_url': form_value('reference_url', max_length=1000) or None,
    }
    if not data['title']:
        return data, 'タイトルは必須です。'
    if data['kind'] not in KINDS:
        return data, '種別が不正です。'
    if data['reference_url'] and not is_safe_url(data['reference_url']):
        return data, '参考URLは http:// または https:// で始まるURLを入力してください。'
    try:
        data['due_date'] = parse_date(form_value('due_date'))
    except ValueError:
        return data, '期限の日付形式が不正です。'
    return data, None


@staff_app.post('/projects/<id:int>/requests/new')
@require_staff
def request_create(user, id):
    check_csrf()
    project = get_project_or_403(user, id)
    data, error = _read_request_form()
    if error:
        abort(400, error)
    max_order = MaterialRequest.select(fn.Max(MaterialRequest.sort_order)).where(
        MaterialRequest.project == project).scalar() or 0
    MaterialRequest.create(project=project, sort_order=max_order + 1, **data)
    Project.update(updated_at=datetime.datetime.now()).where(Project.id == project.id).execute()
    redirect(f'/staff/projects/{id}?msg=created')


@staff_app.get('/requests/<id:int>')
@require_staff
@view('staff/request_detail.html')
def request_detail(user, id):
    req = get_request_or_403(user, id)
    submissions = list(req.submissions.order_by(Submission.created_at.desc(), Submission.id.desc()))
    events = [{'type': 'submission', 'at': s.created_at, 'obj': s} for s in submissions]
    events += [{'type': 'revision', 'at': c.created_at, 'obj': c} for c in req.revision_comments]
    events += [{'type': 'reminder', 'at': r.created_at, 'obj': r} for r in req.reminder_logs]
    events.sort(key=lambda e: e['at'], reverse=True)
    return staff_context(user, req=req, kinds=KINDS, events=events,
                         latest=submissions[0] if submissions else None,
                         submission_count=len(submissions), active_page='staff_projects')


@staff_app.post('/requests/<id:int>/edit')
@require_staff
def request_edit(user, id):
    check_csrf()
    req = get_request_or_403(user, id)
    data, error = _read_request_form()
    if error:
        abort(400, error)
    for key, value in data.items():
        setattr(req, key, value)
    req.updated_at = datetime.datetime.now()
    req.save()
    redirect(f'/staff/requests/{id}?msg=saved')


@staff_app.post('/requests/<id:int>/delete')
@require_staff
def request_delete(user, id):
    check_csrf()
    req = get_request_or_403(user, id)
    project_id = req.project_id
    delete_request(req)
    redirect(f'/staff/projects/{project_id}?msg=deleted')


@staff_app.post('/requests/<id:int>/status')
@require_staff
def request_update_status(user, id):
    check_csrf()
    req = get_request_or_403(user, id)
    new_status = form_value('status')
    if new_status not in STATUSES:
        abort(400, "不正なステータスです。")

    with db.atomic():
        if new_status == 'needs_revision':
            comment_text = form_value('comment', max_length=10000)
            if not comment_text:
                redirect(f'/staff/requests/{id}')
            latest_sub = req.submissions.order_by(Submission.created_at.desc()).first()
            RevisionComment.create(request=req, submission=latest_sub, comment_text=comment_text,
                                   created_by=user.display_name)
        req.status = new_status
        req.updated_at = datetime.datetime.now()
        req.save()
    msg = {'checked': 'checked', 'needs_revision': 'revision'}.get(new_status, 'status')
    if form_value('next') == 'dashboard':
        redirect(f'/staff/?msg={msg}')
    redirect(f'/staff/requests/{id}?msg={msg}')


@staff_app.post('/requests/<id:int>/update_due')
@require_staff
def update_due(user, id):
    check_csrf()
    req = get_request_or_403(user, id)
    try:
        req.due_date = parse_date(form_value('due_date'))
    except ValueError:
        abort(400, '期限の日付形式が不正です。')
    req.updated_at = datetime.datetime.now()
    req.save()
    redirect_back(f'/staff/requests/{id}', '/staff/', msg='saved')


def _move_request(user, id, direction):
    check_csrf()
    req = get_request_or_403(user, id)
    if direction == 'up':
        other = MaterialRequest.select().where(
            (MaterialRequest.project == req.project) & (MaterialRequest.sort_order < req.sort_order)
        ).order_by(MaterialRequest.sort_order.desc()).first()
    else:
        other = MaterialRequest.select().where(
            (MaterialRequest.project == req.project) & (MaterialRequest.sort_order > req.sort_order)
        ).order_by(MaterialRequest.sort_order.asc()).first()
    if other:
        with db.atomic():
            req.sort_order, other.sort_order = other.sort_order, req.sort_order
            req.save()
            other.save()
    redirect(f'/staff/projects/{req.project_id}')


@staff_app.post('/requests/<id:int>/move_up')
@require_staff
def request_move_up(user, id):
    _move_request(user, id, 'up')


@staff_app.post('/requests/<id:int>/move_down')
@require_staff
def request_move_down(user, id):
    _move_request(user, id, 'down')


# ---------------------------------------------------------------------------
# 催促
# ---------------------------------------------------------------------------

REMINDER_FILTERS = {
    'all': 'すべて',
    'overdue': '期限超過',
    'soon': '期限間近',
    'needs_revision': '要修正',
    'pending': '未提出',
}


@staff_app.get('/reminders')
@require_staff
@view('staff/reminders.html')
def reminders_list(user):
    filter_type = request.query.getunicode('filter') or 'all'
    if filter_type not in REMINDER_FILTERS:
        filter_type = 'all'
    today = datetime.date.today()
    soon_deadline = today + datetime.timedelta(days=settings.REMIND_SOON_DAYS)
    # 催促の対象はクライアントの対応待ち（未提出・要修正）の依頼
    base = restrict_requests(
        MaterialRequest.select(MaterialRequest, Project, ClientOrg).join(Project).join(ClientOrg)
        .where(MaterialRequest.status.in_(['pending', 'needs_revision'])), user)
    conditions = {
        'all': None,
        'overdue': MaterialRequest.due_date < today,
        'soon': (MaterialRequest.due_date >= today) & (MaterialRequest.due_date <= soon_deadline),
        'needs_revision': MaterialRequest.status == 'needs_revision',
        'pending': MaterialRequest.status == 'pending',
    }
    counts = {k: (base.where(c) if c is not None else base).count() for k, c in conditions.items()}
    query = base.where(conditions[filter_type]) if conditions[filter_type] is not None else base

    requests = list(query.order_by(MaterialRequest.due_date.asc(nulls='last'), MaterialRequest.id.asc()))
    for req in requests:
        try:
            req.generated_message = build_reminder_message(req)
        except (KeyError, IndexError, ValueError) as e:
            req.generated_message = f"文面生成エラー（REMINDER_TEMPLATE_TEXT を確認してください）: {e}"
        req.last_reminder = req.reminder_logs.order_by(ReminderLog.created_at.desc()).first()
        req.reminder_count = req.reminder_logs.count()

    return staff_context(user, requests=requests, filter_type=filter_type, filter_labels=REMINDER_FILTERS,
                         filter_counts=counts, active_page='staff_reminders')


@staff_app.post('/requests/<id:int>/remind_mark')
@require_staff
def remind_mark(user, id):
    check_csrf()
    req = get_request_or_403(user, id)
    try:
        message = build_reminder_message(req)
    except (KeyError, IndexError, ValueError):
        message = None
    ReminderLog.create(request=req, staff_user=user, message_snapshot=message)
    redirect_back('/staff/reminders', '/staff/', msg='reminded')


# ---------------------------------------------------------------------------
# ダウンロード / エクスポート
# ---------------------------------------------------------------------------

@staff_app.get('/submissions/<id:int>/download')
@require_staff
def download_submission(user, id):
    sub = get_or_404(Submission, id)
    if not can_access_project(user, sub.request.project):
        abort(403)
    if not sub.file_path:
        abort(404, "File not found")
    res = static_file(os.path.basename(sub.file_path), root=settings.UPLOAD_DIR, download=True)
    if isinstance(res, HTTPResponse) and res.status_code == 200:
        res.set_header('Content-Disposition', content_disposition(sub.orig_filename))
    return res


@staff_app.get('/projects/<id:int>/download.zip')
@require_staff
def project_download_zip(user, id):
    project = get_project_or_403(user, id)

    statuses = [s for s in request.query.decode().getall('status') if s in STATUSES]
    if not statuses:
        statuses = ['submitted', 'checked', 'needs_revision']
    required_only = request.query.get('required') == '1'

    query = MaterialRequest.select().where(MaterialRequest.project == project,
                                           MaterialRequest.status.in_(statuses))
    if required_only:
        query = query.where(MaterialRequest.is_required == True)  # noqa: E712

    # 閉じると自動削除される一時ファイルに書き出す（WSGI サーバーがレスポンス送信後に close する）
    temp = tempfile.TemporaryFile()
    used_names = set()
    with zipfile.ZipFile(temp, 'w', zipfile.ZIP_DEFLATED) as zf:
        for req in query.order_by(MaterialRequest.sort_order.asc()):
            latest_sub = req.submissions.order_by(Submission.created_at.desc()).first()
            if not latest_sub:
                continue
            base_name = f"{req.sort_order:02d}_{req.title}__{latest_sub.created_at.strftime('%Y%m%d_%H%M%S')}"

            def unique(name):
                root, ext = os.path.splitext(name)
                candidate, n = name, 2
                while candidate in used_names:
                    candidate = f"{root}_{n}{ext}"
                    n += 1
                used_names.add(candidate)
                return candidate

            if latest_sub.file_path:
                full_path = os.path.join(settings.UPLOAD_DIR, os.path.basename(latest_sub.file_path))
                if os.path.isfile(full_path):
                    ext = os.path.splitext(latest_sub.orig_filename or '')[1]
                    zf.write(full_path, unique(sanitize_filename(base_name + ext)))
            if latest_sub.text_body:
                zf.writestr(unique(sanitize_filename(base_name + ".txt")), latest_sub.text_body.encode('utf-8'))

    size = temp.tell()
    temp.seek(0)
    ReminderLog.create(request=None, staff_user=user, kind='export_zip',
                       message_snapshot=f"Project: {project.name} (ID: {project.id})")

    response.content_type = 'application/zip'
    response.set_header('Content-Length', str(size))
    response.set_header('Content-Disposition', content_disposition(f"{project.name}_submissions.zip"))
    return temp


@staff_app.get('/projects/<id:int>/export.csv')
@require_staff
def project_export_csv(user, id):
    project = get_project_or_403(user, id)
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        'project_name', 'client_org_name', 'request_id', 'request_title', 'kind',
        'is_required', 'due_date', 'status', 'latest_submitted_at',
        'latest_submitter_label', 'latest_file_name', 'latest_file_size',
        'latest_text_length', 'last_reminded_at',
    ])
    for req in project.requests.order_by(MaterialRequest.sort_order.asc()):
        latest_sub = req.submissions.order_by(Submission.created_at.desc()).first()
        last_remind = req.reminder_logs.order_by(ReminderLog.created_at.desc()).first()
        writer.writerow([csv_safe(v) for v in [
            project.name,
            project.org.name,
            req.id,
            req.title,
            req.kind,
            'Yes' if req.is_required else 'No',
            req.due_date or '',
            req.status,
            latest_sub.created_at.strftime('%Y-%m-%d %H:%M:%S') if latest_sub else '',
            latest_sub.submitted_by_name if latest_sub else '',
            latest_sub.orig_filename if latest_sub and latest_sub.orig_filename else '',
            latest_sub.file_size if latest_sub and latest_sub.file_size else '',
            len(latest_sub.text_body) if latest_sub and latest_sub.text_body else '',
            last_remind.created_at.strftime('%Y-%m-%d %H:%M:%S') if last_remind else '',
        ]])

    ReminderLog.create(request=None, staff_user=user, kind='export_csv', message_snapshot=f"Project: {project.name}")
    response.content_type = 'text/csv; charset=utf-8'
    response.set_header('Content-Disposition', content_disposition(f"{project.name}_export.csv"))
    # Excel で文字化けしないよう BOM 付き UTF-8
    return output.getvalue().encode('utf-8-sig')


@staff_app.get('/projects/<id:int>/export.html')
@require_staff
@view('staff/export_html.html')
def project_export_html(user, id):
    project = get_project_or_403(user, id)
    requests = project.requests.order_by(MaterialRequest.sort_order.asc())
    ReminderLog.create(request=None, staff_user=user, kind='export_html', message_snapshot=f"Project: {project.name}")
    return staff_context(user, project=project, requests=requests)


# ---------------------------------------------------------------------------
# スタッフユーザー管理（管理者のみ）
# ---------------------------------------------------------------------------

def _users_context(user, **kwargs):
    all_users = StaffUser.select().order_by(StaffUser.created_at.desc())
    return staff_context(user, all_users=all_users, active_page='staff_users', **kwargs)


@staff_app.get('/users')
@require_admin
@view('staff/users.html')
def staff_users_list(user):
    return _users_context(user)


@staff_app.post('/users/new')
@require_admin
@view('staff/users.html')
def staff_user_create(user):
    check_csrf()
    username = form_value('username', max_length=150)
    display_name = form_value('display_name', max_length=100)
    password = request.forms.getunicode('password') or ''
    role = form_value('role') or 'staff_member'

    if not username or not display_name:
        return _users_context(user, error='ユーザー名と表示名は必須です。')
    if role not in STAFF_ROLES:
        return _users_context(user, error='ロールが不正です。')
    ok, msg = check_password_strength(password)
    if not ok:
        return _users_context(user, error=msg)
    try:
        with db.atomic():
            StaffUser.create(username=username, display_name=display_name,
                             password_hash=hash_password(password), role=role)
    except IntegrityError:
        return _users_context(user, error="このユーザー名は既に使用されています。")
    redirect('/staff/users?msg=user_created')


@staff_app.post('/users/<id:int>/toggle')
@require_admin
def staff_user_toggle(user, id):
    check_csrf()
    target = get_or_404(StaffUser, id)
    if target.id == user.id:
        abort(400, "自分自身を無効化することはできません。")
    target.is_active = not target.is_active
    target.updated_at = datetime.datetime.now()
    target.save()
    redirect('/staff/users?msg=saved')


@staff_app.post('/users/<id:int>/role')
@require_admin
def staff_user_role(user, id):
    check_csrf()
    target = get_or_404(StaffUser, id)
    role = form_value('role')
    if role not in STAFF_ROLES:
        abort(400, "ロールが不正です。")
    if target.id == user.id and role != 'staff_admin':
        abort(400, "自分自身の管理者権限は外せません。")
    target.role = role
    target.updated_at = datetime.datetime.now()
    target.save()
    redirect('/staff/users?msg=saved')


@staff_app.post('/users/<id:int>/reset_password')
@require_admin
@view('staff/users.html')
def staff_user_reset_password(user, id):
    check_csrf()
    target = get_or_404(StaffUser, id)
    new_password = request.forms.getunicode('password') or ''
    ok, msg = check_password_strength(new_password)
    if not ok:
        return _users_context(user, error=msg)
    target.password_hash = hash_password(new_password)
    target.updated_at = datetime.datetime.now()
    target.save()
    if target.id == user.id:
        set_session(target, 'staff')
    redirect('/staff/users?msg=password_changed')


# ---------------------------------------------------------------------------
# システム設定（管理者のみ）
# ---------------------------------------------------------------------------

@staff_app.get('/settings')
@require_admin
@view('staff/settings.html')
def settings_get(user):
    return staff_context(user, active_page='staff_settings', default_labels=settings.UI_LABELS)


@staff_app.post('/settings/labels')
@require_admin
def settings_post_labels(user):
    check_csrf()
    with db.atomic():
        for key in settings.UI_LABELS.keys():
            val = form_value(f'label_{key}', max_length=100)
            setting_key = f'UI_LABEL_{key}'
            if val and val != settings.UI_LABELS[key]:
                setting, created = SystemSetting.get_or_create(key=setting_key, defaults={'value': val})
                if not created:
                    setting.value = val
                    setting.save()
            else:
                # 空欄または初期値と同じ場合は、初期値に戻す
                SystemSetting.delete().where(SystemSetting.key == setting_key).execute()
    redirect('/staff/settings?msg=saved')
