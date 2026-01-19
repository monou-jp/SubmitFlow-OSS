import os
import uuid
import datetime
import zipfile
import tempfile
import csv
import io
import re
import urllib.parse
from bottle import Bottle, request, redirect, abort, static_file, jinja2_view, response
from peewee import fn
from models import ClientOrg, ClientUser, Project, MaterialRequest, Submission, StaffUser, RevisionComment, ReminderLog, ProjectStaff, SystemSetting, LoginAttempt
from auth import (
    require_staff, require_admin, check_csrf, get_csrf_token, hash_password,
    verify_password, set_session, clear_session, can_access_project,
    is_login_locked, record_login_attempt, check_password_strength
)
from config import UPLOAD_DIR, ALLOWED_EXTENSIONS, REMIND_SOON_DAYS, REMINDER_TEMPLATE_TEXT, UI_LABELS, DEMO_MODE

staff_app = Bottle()
view = jinja2_view

# Helper for templates
def staff_context(user, **kwargs):
    def get_due_status(due_date, status):
        if status == 'checked' or not due_date:
            return None
        today = datetime.date.today()
        if due_date < today:
            return 'overdue'
        if (due_date - today).days <= REMIND_SOON_DAYS:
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
        'url_home': '/staff',
        'url_logout': '/staff/logout',
        'csrf_token': get_csrf_token(),
        'get_due_status': get_due_status,
        'today': datetime.date.today(),
        'remind_soon_days': REMIND_SOON_DAYS,
        'ui_labels': labels,
        'RevisionComment': RevisionComment,
        'ReminderLog': ReminderLog,
        'demo_mode': DEMO_MODE,
        'active_page': kwargs.get('active_page')
    }
    ctx.update(kwargs)
    return ctx

def sanitize_filename(name):
    """ファイル名に使えない文字をサニタイズする"""
    if not name:
        return "unnamed"
    # 制御文字の削除と長さの制限
    name = "".join(c for c in name if c.isprintable())
    # 改行コードなどが含まれる可能性があるため、再度置換
    name = re.sub(r'[\r\n\t]', '_', name)
    name = re.sub(r'[\\/*?:"<>|]', '_', name)
    return name[:100]

@staff_app.get('/login')
@view('login.html')
def login_get():
    return {'portal_name': '制作担当者', 'login_path': '/staff/login', 'url_home': '/staff', 'csrf_token': get_csrf_token(), 'demo_mode': DEMO_MODE}

@staff_app.post('/login')
@view('login.html')
def login_post():
    username = request.forms.decode().get('username')
    password = request.forms.decode().get('password')
    ip_address = request.environ.get('REMOTE_ADDR')

    if is_login_locked(username, ip_address):
        return {'portal_name': '制作担当者', 'login_path': '/staff/login', 'url_home': '/staff', 'csrf_token': get_csrf_token(), 'error': 'ログイン試行回数が上限を超えました。しばらく時間をおいてから再度お試しください。', 'demo_mode': DEMO_MODE}

    user = None
    try:
        user = StaffUser.get(StaffUser.username == username)
    except StaffUser.DoesNotExist:
        # Prevent username enumeration by always checking password
        verify_password(password, "100000$dummy$dummy")

    if user and verify_password(password, user.password_hash):
        if not user.is_active:
            return {'portal_name': '制作担当者', 'login_path': '/staff/login', 'url_home': '/staff', 'csrf_token': get_csrf_token(), 'error': 'このアカウントは無効化されています', 'demo_mode': DEMO_MODE}
        record_login_attempt(username, ip_address, True)
        set_session(user.id, 'staff')
        redirect('/staff')

    record_login_attempt(username, ip_address, False)
    return {'portal_name': '制作担当者', 'login_path': '/staff/login', 'url_home': '/staff', 'csrf_token': get_csrf_token(), 'error': 'ユーザー名またはパスワードが違います', 'demo_mode': DEMO_MODE}

@staff_app.get('/logout')
def logout():
    clear_session()
    redirect('/staff/login')

@staff_app.get('/')
@require_staff
@view('staff/index.html')
def index(user):
    from config import RESTRICT_STAFF_TO_ASSIGNED_PROJECTS
    filter_type = request.query.decode().get('filter')
    
    # Base query for requests based on staff permissions
    if user.role == 'staff_admin' or not RESTRICT_STAFF_TO_ASSIGNED_PROJECTS:
        query = MaterialRequest.select()
    else:
        # Filter by assigned projects
        assigned_project_ids = [ps.project.id for ps in user.assigned_projects]
        query = MaterialRequest.select().where(MaterialRequest.project.in_(assigned_project_ids))

    today = datetime.date.today()
    
    # Statistics (should also be filtered if restricted)
    if user.role == 'staff_admin' or not RESTRICT_STAFF_TO_ASSIGNED_PROJECTS:
        stats_query = MaterialRequest.select()
    else:
        assigned_project_ids = [ps.project.id for ps in user.assigned_projects]
        stats_query = MaterialRequest.select().where(MaterialRequest.project.in_(assigned_project_ids))

    stats = {
        'overdue': stats_query.where((MaterialRequest.due_date < today) & (MaterialRequest.status != 'checked')).count(),
        'soon': stats_query.where((MaterialRequest.due_date >= today) & (MaterialRequest.due_date <= today + datetime.timedelta(days=REMIND_SOON_DAYS)) & (MaterialRequest.status != 'checked')).count(),
        'needs_revision': stats_query.where(MaterialRequest.status == 'needs_revision').count(),
        'pending': stats_query.where(MaterialRequest.status == 'pending').count(),
    }

    if filter_type == 'overdue':
        query = query.where((MaterialRequest.due_date < today) & (MaterialRequest.status != 'checked'))
    elif filter_type == 'needs_revision':
        query = query.where(MaterialRequest.status == 'needs_revision')
    
    material_requests = query.order_by(MaterialRequest.due_date.asc())
    
    # Recent submissions (also filter)
    if user.role == 'staff_admin' or not RESTRICT_STAFF_TO_ASSIGNED_PROJECTS:
        recent_submissions = Submission.select().order_by(Submission.created_at.desc()).limit(10)
    else:
        assigned_project_ids = [ps.project.id for ps in user.assigned_projects]
        recent_submissions = Submission.select().join(MaterialRequest).where(MaterialRequest.project.in_(assigned_project_ids)).order_by(Submission.created_at.desc()).limit(10)

    return staff_context(user, material_requests=material_requests, recent_submissions=recent_submissions, filter_type=filter_type, stats=stats, active_page='staff_index')

# Client Org Management
@staff_app.get('/clients')
@require_staff
@view('staff/clients.html')
def clients_list(user):
    orgs = ClientOrg.select()
    return staff_context(user, orgs=orgs, active_page='staff_clients')

@staff_app.post('/clients/new')
@require_staff
def client_create(user):
    check_csrf()
    name = request.forms.decode().get('name')
    ClientOrg.create(name=name)
    redirect('/staff/clients')

# Project Management
@staff_app.get('/projects')
@require_staff
@view('staff/projects.html')
def projects_list(user):
    from config import RESTRICT_STAFF_TO_ASSIGNED_PROJECTS
    if user.role == 'staff_admin' or not RESTRICT_STAFF_TO_ASSIGNED_PROJECTS:
        projects = Project.select()
    else:
        assigned_project_ids = [ps.project.id for ps in user.assigned_projects]
        projects = Project.select().where(Project.id.in_(assigned_project_ids))
    
    orgs = ClientOrg.select()
    return staff_context(user, projects=projects, orgs=orgs, active_page='staff_projects')

@staff_app.post('/projects/new')
@require_staff
def project_create(user):
    check_csrf()
    name = request.forms.decode().get('name')
    org_id = request.forms.decode().get('org_id')
    p = Project.create(name=name, org=org_id)
    # Admin is not necessarily assigned, but if restricted, 
    # the creator should probably be assigned if they are a member.
    # For now, admin can see all anyway.
    redirect('/staff/projects')

@staff_app.get('/projects/<id:int>')
@require_staff
@view('staff/project_detail.html')
def project_detail(user, id):
    try:
        project = Project.get_by_id(id)
    except Project.DoesNotExist:
        abort(404)
    if not can_access_project(user, project):
        abort(403, "Access denied to this project")
    
    requests = project.requests.order_by(MaterialRequest.sort_order.asc(), MaterialRequest.created_at.asc())
    all_staffs = StaffUser.select().where(StaffUser.is_active == True)
    assigned_staff_ids = [ps.staff.id for ps in project.assigned_staffs]
    
    return staff_context(user, project=project, requests=requests, all_staffs=all_staffs, assigned_staff_ids=assigned_staff_ids, active_page='staff_projects')

@staff_app.post('/projects/<id:int>/assign_staff')
@require_staff
def project_assign_staff(user, id):
    check_csrf()
    try:
        project = Project.get_by_id(id)
    except Project.DoesNotExist:
        abort(404)
    # Only admin or already assigned staff can change assignments? 
    # Usually admin. Let's allow staff_admin only for changing assignments.
    if user.role != 'staff_admin':
        abort(403, "Only admins can change assignments")
    
    staff_ids = request.forms.decode().getall('staff_ids')
    
    # Remove old assignments
    ProjectStaff.delete().where(ProjectStaff.project == project).execute()
    
    # Add new assignments
    for s_id in staff_ids:
        ProjectStaff.create(project=project, staff=s_id)
    
    redirect(f'/staff/projects/{id}')

# Material Request Management
@staff_app.post('/projects/<id:int>/requests/new')
@require_staff
def request_create(user, id):
    check_csrf()
    try:
        project = Project.get_by_id(id)
    except Project.DoesNotExist:
        abort(404)
    if not can_access_project(user, project):
        abort(403)
        
    # Get max sort_order
    max_order = MaterialRequest.select(fn.Max(MaterialRequest.sort_order)).where(MaterialRequest.project == id).scalar() or 0
    MaterialRequest.create(
        project=id,
        title=request.forms.decode().get('title'),
        description=request.forms.decode().get('description'),
        kind=request.forms.decode().get('kind'),
        due_date=request.forms.decode().get('due_date') or None,
        is_required=request.forms.decode().get('is_required') == '1',
        internal_note=request.forms.decode().get('internal_note'),
        desired_format=request.forms.decode().get('desired_format'),
        reference_url=request.forms.decode().get('reference_url'),
        sort_order=max_order + 1
    )
    redirect(f'/staff/projects/{id}')

@staff_app.get('/projects/<id:int>/download.zip')
@require_staff
def project_download_zip(user, id):
    try:
        project = Project.get_by_id(id)
    except Project.DoesNotExist:
        abort(404)
    if not can_access_project(user, project):
        abort(403)
    
    # Query parameters for filtering
    status_filter = request.query.decode().get('status', 'submitted,checked,needs_revision').split(',')
    required_only = request.query.decode().get('required') == '1'
    
    query = MaterialRequest.select().where(MaterialRequest.project == project)
    if status_filter:
        query = query.where(MaterialRequest.status.in_(status_filter))
    if required_only:
        query = query.where(MaterialRequest.is_required == True)
    
    requests = query.order_by(MaterialRequest.sort_order.asc())
    
    # Create ZIP in a temporary file
    temp = tempfile.NamedTemporaryFile(delete=False)
    try:
        with zipfile.ZipFile(temp, 'w', zipfile.ZIP_DEFLATED) as zf:
            for req in requests:
                # Get the latest submission
                latest_sub = req.submissions.order_by(Submission.created_at.desc()).first()
                if not latest_sub:
                    continue
                
                # Naming rule: <sort_order>_<request_title>__<submitted_at>.<ext>
                base_name = f"{req.sort_order:02d}_{req.title}"
                submitted_at_str = latest_sub.created_at.strftime('%Y%m%d_%H%M%S')
                
                if latest_sub.file_path:
                    ext = os.path.splitext(latest_sub.orig_filename)[1]
                    filename = sanitize_filename(f"{base_name}__{submitted_at_str}{ext}")
                    full_path = os.path.join(UPLOAD_DIR, latest_sub.file_path)
                    if os.path.exists(full_path):
                        # Force CP437 for ASCII-only filenames or use UTF-8 (flag 0x800)
                        # zipfile handles unicode by encoding to UTF-8 and setting the flag 0x800
                        zf.write(full_path, filename)
                
                if latest_sub.text_body:
                    filename = sanitize_filename(f"{base_name}__{submitted_at_str}.txt")
                    zf.writestr(filename, latest_sub.text_body.encode('utf-8'))
        
        temp.close()
        
        # Log the action
        ReminderLog.create(
            request=None, # Not specific to one request
            staff_user=user,
            kind='export_zip',
            message_snapshot=f"Project: {project.name} (ID: {project.id})"
        )
        
        zip_name = sanitize_filename(f"{project.name}_submissions.zip")
        # Ensure filename is properly encoded for Content-Disposition (RFC 6266)
        encoded_zip_name = urllib.parse.quote(zip_name)
        res = static_file(os.path.basename(temp.name), root=os.path.dirname(temp.name), download=zip_name)
        res.set_header('Content-Disposition', f"attachment; filename*=UTF-8''{encoded_zip_name}")
        return res
    finally:
        # Note: In a real CGI environment, deleting might be tricky if static_file hasn't finished.
        # But bottle's static_file reads it. 
        # For simplicity in this OSS version, we don't immediately delete, 
        # or we hope the OS handles temp files. 
        # Actually, static_file opens the file.
        pass

@staff_app.get('/projects/<id:int>/export.csv')
@require_staff
def project_export_csv(user, id):
    try:
        project = Project.get_by_id(id)
    except Project.DoesNotExist:
        abort(404)
    if not can_access_project(user, project):
        abort(403)
    requests = project.requests.order_by(MaterialRequest.sort_order.asc())
    
    output = io.StringIO()
    # Need to handle BOM for Japanese Excel
    output.write('\ufeff')
    writer = csv.writer(output)
    
    header = [
        'project_name', 'client_org_name', 'request_id', 'request_title', 'kind', 
        'is_required', 'due_date', 'status', 'latest_submitted_at', 
        'latest_submitter_label', 'latest_file_name', 'latest_file_size', 
        'latest_text_length', 'last_reminded_at'
    ]
    writer.writerow(header)
    
    for req in requests:
        latest_sub = req.submissions.order_by(Submission.created_at.desc()).first()
        last_remind = req.reminder_logs.order_by(ReminderLog.created_at.desc()).first()
        
        row = [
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
            last_remind.created_at.strftime('%Y-%m-%d %H:%M:%S') if last_remind else ''
        ]
        writer.writerow(row)
    
    # Log the action
    ReminderLog.create(
        request=None,
        staff_user=user,
        kind='export_csv',
        message_snapshot=f"Project: {project.name}"
    )
    
    filename = sanitize_filename(f"{project.name}_export.csv")
    encoded_filename = urllib.parse.quote(filename)
    response.content_type = 'text/csv; charset=utf-8'
    response.set_header('Content-Disposition', f"attachment; filename*=UTF-8''{encoded_filename}")
    return output.getvalue().encode('utf-8-sig')

@staff_app.get('/projects/<id:int>/export.html')
@require_staff
@view('staff/export_html.html')
def project_export_html(user, id):
    try:
        project = Project.get_by_id(id)
    except Project.DoesNotExist:
        abort(404)
    if not can_access_project(user, project):
        abort(403)
    requests = project.requests.order_by(MaterialRequest.sort_order.asc())
    
    # Log the action
    ReminderLog.create(
        request=None,
        staff_user=user,
        kind='export_html',
        message_snapshot=f"Project: {project.name}"
    )
    
    return staff_context(user, project=project, requests=requests, Submission=Submission)

@staff_app.get('/requests/<id:int>')
@require_staff
@view('staff/request_detail.html')
def request_detail(user, id):
    try:
        req = MaterialRequest.get_by_id(id)
    except MaterialRequest.DoesNotExist:
        abort(404)
    if not can_access_project(user, req.project):
        abort(403)
    return staff_context(user, req=req, Submission=Submission)

@staff_app.post('/requests/<id:int>/status')
@require_staff
def request_update_status(user, id):
    check_csrf()
    try:
        req = MaterialRequest.get_by_id(id)
    except MaterialRequest.DoesNotExist:
        abort(404)
    if not can_access_project(user, req.project):
        abort(403)
    new_status = request.forms.decode().get('status')
    
    if new_status == 'needs_revision':
        comment_text = request.forms.decode().get('comment')
        if not comment_text:
            # In a real app we might want to return an error to the view
            redirect(f'/staff/requests/{id}')
            return
        
        # Latest submission to associate with (optional)
        latest_sub = req.submissions.order_by(Submission.created_at.desc()).first()
        
        RevisionComment.create(
            request=req,
            submission=latest_sub,
            comment_text=comment_text,
            created_by=user.display_name
        )
    
    req.status = new_status
    req.save()
    redirect(f'/staff/requests/{id}')

@staff_app.get('/reminders')
@require_staff
@view('staff/reminders.html')
def reminders_list(user):
    from config import RESTRICT_STAFF_TO_ASSIGNED_PROJECTS
    filter_type = request.query.decode().get('filter', 'all')
    today = datetime.date.today()
    
    if user.role == 'staff_admin' or not RESTRICT_STAFF_TO_ASSIGNED_PROJECTS:
        query = MaterialRequest.select().where(MaterialRequest.status != 'checked')
    else:
        assigned_project_ids = [ps.project.id for ps in user.assigned_projects]
        query = MaterialRequest.select().where(MaterialRequest.status != 'checked', MaterialRequest.project.in_(assigned_project_ids))
    
    if filter_type == 'overdue':
        query = query.where(MaterialRequest.due_date < today)
    elif filter_type == 'soon':
        soon_deadline = today + datetime.timedelta(days=REMIND_SOON_DAYS)
        query = query.where((MaterialRequest.due_date >= today) & (MaterialRequest.due_date <= soon_deadline))
    elif filter_type == 'needs_revision':
        query = query.where(MaterialRequest.status == 'needs_revision')
    elif filter_type == 'pending':
        query = query.where(MaterialRequest.status == 'pending')
    
    requests = query.order_by(MaterialRequest.due_date.asc())
    
    # Prepare messages
    base_url = f"{request.urlparts.scheme}://{request.urlparts.netloc}"
    
    for req in requests:
        # Generate message
        try:
            submit_url = f"{base_url}/p/{req.project.id}" # Simplification for reminder link
            req.generated_message = REMINDER_TEMPLATE_TEXT.format(
                project_name=req.project.name,
                client_name=req.project.org.name,
                request_title=req.title,
                due_date=req.due_date or "未設定",
                submit_url=submit_url
            )
        except Exception as e:
            req.generated_message = f"文面生成エラー: {e}"
        
        # Last reminder info
        last_log = req.reminder_logs.order_by(ReminderLog.created_at.desc()).first()
        req.last_reminder = last_log

    return staff_context(user, requests=requests, filter_type=filter_type, active_page='staff_reminders')

@staff_app.post('/requests/<id:int>/remind_mark')
@require_staff
def remind_mark(user, id):
    check_csrf()
    try:
        req = MaterialRequest.get_by_id(id)
    except MaterialRequest.DoesNotExist:
        abort(404)
    if not can_access_project(user, req.project):
        abort(403)
    
    # Optional: capture snapshot of the message
    base_url = f"{request.urlparts.scheme}://{request.urlparts.netloc}"
    submit_url = f"{base_url}/p/{req.project.id}"
    message = REMINDER_TEMPLATE_TEXT.format(
        project_name=req.project.name,
        client_name=req.project.org.name,
        request_title=req.title,
        due_date=req.due_date or "未設定",
        submit_url=submit_url
    )

    ReminderLog.create(
        request=req,
        staff_user=user,
        message_snapshot=message
    )
    
    # If it was an AJAX call, we might return JSON, but for simplicity redirecting back
    redirect(request.headers.get('Referer', '/staff/reminders'))

@staff_app.post('/requests/<id:int>/update_due')
@require_staff
def update_due(user, id):
    check_csrf()
    try:
        req = MaterialRequest.get_by_id(id)
    except MaterialRequest.DoesNotExist:
        abort(404)
    if not can_access_project(user, req.project):
        abort(403)
    new_due = request.forms.decode().get('due_date')
    req.due_date = new_due or None
    req.save()
    redirect(request.headers.get('Referer', f'/staff/requests/{id}'))

@staff_app.post('/requests/<id:int>/move_up')
@require_staff
def request_move_up(user, id):
    try:
        req = MaterialRequest.get_by_id(id)
    except MaterialRequest.DoesNotExist:
        abort(404)
    if not can_access_project(user, req.project):
        abort(403)
    # Find the one just above it
    prev_req = MaterialRequest.select().where(
        (MaterialRequest.project == req.project) & 
        (MaterialRequest.sort_order < req.sort_order)
    ).order_by(MaterialRequest.sort_order.desc()).first()
    
    if prev_req:
        # Swap
        old_order = req.sort_order
        req.sort_order = prev_req.sort_order
        prev_req.sort_order = old_order
        req.save()
        prev_req.save()
    
    redirect(f'/staff/projects/{req.project.id}')

@staff_app.post('/requests/<id:int>/move_down')
@require_staff
def request_move_down(user, id):
    try:
        req = MaterialRequest.get_by_id(id)
    except MaterialRequest.DoesNotExist:
        abort(404)
    if not can_access_project(user, req.project):
        abort(403)
    # Find the one just below it
    next_req = MaterialRequest.select().where(
        (MaterialRequest.project == req.project) & 
        (MaterialRequest.sort_order > req.sort_order)
    ).order_by(MaterialRequest.sort_order.asc()).first()
    
    if next_req:
        # Swap
        old_order = req.sort_order
        req.sort_order = next_req.sort_order
        next_req.sort_order = old_order
        req.save()
        next_req.save()
    
    redirect(f'/staff/projects/{req.project.id}')

@staff_app.get('/submissions/<id:int>/download')
@require_staff
def download_submission(user, id):
    try:
        sub = Submission.get_by_id(id)
    except Submission.DoesNotExist:
        abort(404)
    if not can_access_project(user, sub.request.project):
        abort(403)
    if not sub.file_path:
        abort(404, "File not found")
    
    # Path traversal protection
    filename = os.path.basename(sub.file_path)
    
    # Sanitize original filename for the header
    safe_orig_filename = sanitize_filename(sub.orig_filename)
    encoded_filename = urllib.parse.quote(safe_orig_filename)
    
    res = static_file(filename, root=UPLOAD_DIR, download=safe_orig_filename)
    res.set_header('Content-Disposition', f"attachment; filename*=UTF-8''{encoded_filename}")
    return res

# Staff Management (Admin only)
@staff_app.get('/users')
@require_admin
@view('staff/users.html')
def staff_users_list(user):
    all_users = StaffUser.select().order_by(StaffUser.created_at.desc())
    return staff_context(user, all_users=all_users, active_page='staff_users')

@staff_app.post('/users/new')
@require_admin
@view('staff/users.html')
def staff_user_create(user):
    check_csrf()
    username = request.forms.decode().get('username')
    display_name = request.forms.decode().get('display_name')
    password = request.forms.decode().get('password')
    role = request.forms.decode().get('role', 'staff_member')
    
    ok, msg = check_password_strength(password)
    if not ok:
        all_users = StaffUser.select().order_by(StaffUser.created_at.desc())
        return staff_context(user, all_users=all_users, error=msg)

    try:
        StaffUser.create(
            username=username,
            display_name=display_name,
            password_hash=hash_password(password),
            role=role
        )
    except:
        all_users = StaffUser.select().order_by(StaffUser.created_at.desc())
        return staff_context(user, all_users=all_users, error="ユーザー名が既に使用されている可能性があります")
    redirect('/staff/users')

@staff_app.post('/users/<id:int>/toggle')
@require_admin
def staff_user_toggle(user, id):
    try:
        target = StaffUser.get_by_id(id)
    except StaffUser.DoesNotExist:
        abort(404)
    if target.id == user.id:
        abort(400, "Cannot deactivate yourself")
    target.is_active = not target.is_active
    target.save()
    redirect('/staff/users')

@staff_app.post('/users/<id:int>/reset_password')
@require_admin
@view('staff/users.html')
def staff_user_reset_password(user, id):
    check_csrf()
    try:
        target = StaffUser.get_by_id(id)
    except StaffUser.DoesNotExist:
        abort(404)
    new_password = request.forms.decode().get('password')
    if new_password:
        ok, msg = check_password_strength(new_password)
        if not ok:
            all_users = StaffUser.select().order_by(StaffUser.created_at.desc())
            return staff_context(user, all_users=all_users, error=msg)
        target.password_hash = hash_password(new_password)
        target.save()
    redirect('/staff/users')

# System Settings (Admin only)
@staff_app.get('/settings')
@require_admin
@view('staff/settings.html')
def settings_get(user):
    return staff_context(user, active_page='staff_settings')

@staff_app.post('/settings/labels')
@require_admin
def settings_post_labels(user):
    check_csrf()
    for key in UI_LABELS.keys():
        val = request.forms.decode().get(f'label_{key}')
        if val:
            setting, created = SystemSetting.get_or_create(key=f'UI_LABEL_{key}', defaults={'value': val})
            if not created:
                setting.value = val
                setting.save()
    redirect('/staff/settings')

# Client User Management (Helper to create users for an org)
@staff_app.get('/clients/<id:int>/users')
@require_staff
@view('staff/client_users.html')
def client_users_list(user, id):
    try:
        org = ClientOrg.get_by_id(id)
    except ClientOrg.DoesNotExist:
        abort(404)
    return staff_context(user, org=org)

@staff_app.post('/clients/<id:int>/users/new')
@require_staff
@view('staff/client_users.html')
def client_user_create(user, id):
    check_csrf()
    try:
        org = ClientOrg.get_by_id(id)
    except ClientOrg.DoesNotExist:
        abort(404)
    username = request.forms.decode().get('username')
    password = request.forms.decode().get('password')
    display_name = request.forms.decode().get('display_name')

    ok, msg = check_password_strength(password)
    if not ok:
        return staff_context(user, org=org, error=msg)

    try:
        ClientUser.create(
            org=org,
            username=username,
            password_hash=hash_password(password),
            display_name=display_name
        )
    except:
        return staff_context(user, org=org, error="ユーザー名が既に使用されている可能性があります")
    redirect(f'/staff/clients/{id}/users')

@staff_app.post('/clients/users/<uid:int>/toggle')
@require_staff
def client_user_toggle(user, uid):
    check_csrf()
    try:
        cuser = ClientUser.get_by_id(uid)
    except ClientUser.DoesNotExist:
        abort(404)
    cuser.is_active = not cuser.is_active
    cuser.save()
    redirect(f'/staff/clients/{cuser.org.id}/users')
