import hashlib
import secrets
import hmac
import datetime
import time
from bottle import request, response, redirect
from itsdangerous import URLSafeSerializer, BadSignature
from config import SECRET_KEY, PASSWORD_SALT, SESSION_LIFETIME, LOGIN_LIMIT_ATTEMPTS, LOGIN_LIMIT_WINDOW
from models import StaffUser, ClientUser, LoginAttempt

# Password Policy
def check_password_strength(password):
    if len(password) < 12:
        return False, "パスワードは12文字以上である必要があります。"
    
    # Common weak passwords blacklist
    blacklist = [
        "password12345", "123456789012", "qwertyuiopas",
        "password123456", "admin12345678", "SubmitFlow123"
    ]
    if password.lower() in blacklist:
        return False, "このパスワードは脆弱なため使用できません。"
    
    # Check for character variety
    has_upper = any(c.isupper() for c in password)
    has_lower = any(c.islower() for c in password)
    has_digit = any(c.isdigit() for c in password)
    
    if not (has_upper and has_lower and has_digit):
        return False, "パスワードには英大文字、英小文字、数字をすべて含める必要があります。"

    return True, ""

# Password Hashing
def hash_password(password):
    iterations = 100000
    salt = PASSWORD_SALT.encode('utf-8')
    key = hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), salt, iterations)
    return f"{iterations}${salt.hex()}${key.hex()}"

def verify_password(password, stored_hash):
    try:
        parts = stored_hash.split('$')
        if len(parts) != 3:
            return False
        iterations = int(parts[0])
        salt = bytes.fromhex(parts[1])
        key = bytes.fromhex(parts[2])
        new_key = hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), salt, iterations)
        return hmac.compare_digest(new_key, key)
    except Exception:
        return False

# Session Management using itsdangerous
serializer = URLSafeSerializer(SECRET_KEY)

def set_session(user_id, role):
    expires_at = int(time.time()) + SESSION_LIFETIME
    data = {'user_id': user_id, 'role': role, 'expires_at': expires_at, 'ts': secrets.token_hex(8)}
    token = serializer.dumps(data)
    
    # Use secure=True if not in debug mode (assumes HTTPS in production)
    from config import DEBUG
    secure = not DEBUG
    
    response.set_cookie('session', token, secret=SECRET_KEY, httponly=True, path='/', secure=secure, samesite='Lax')

def get_session():
    token = request.get_cookie('session', secret=SECRET_KEY)
    if not token:
        return None
    try:
        data = serializer.loads(token)
        # Check expiration
        if 'expires_at' in data and time.time() > data['expires_at']:
            return None
        return data
    except BadSignature:
        return None

def clear_session():
    response.delete_cookie('session', path='/')

# Rate Limiting / Brute Force Protection
def record_login_attempt(username, ip_address, is_successful):
    LoginAttempt.create(
        username=username,
        ip_address=ip_address,
        is_successful=is_successful,
        attempt_time=datetime.datetime.now()
    )

def is_login_locked(username, ip_address):
    since = datetime.datetime.now() - datetime.timedelta(seconds=LOGIN_LIMIT_WINDOW)
    attempts = LoginAttempt.select().where(
        (LoginAttempt.username == username) | (LoginAttempt.ip_address == ip_address),
        LoginAttempt.attempt_time > since,
        LoginAttempt.is_successful == False
    ).count()
    return attempts >= LOGIN_LIMIT_ATTEMPTS

# CSRF Protection
def get_csrf_token():
    token = request.get_cookie('csrf_token')
    if not token:
        token = secrets.token_urlsafe(32)
        from config import DEBUG
        secure = not DEBUG
        response.set_cookie('csrf_token', token, httponly=True, path='/', secure=secure, samesite='Lax')
    return token

def check_csrf():
    token = request.forms.decode().get('csrf_token')
    cookie_token = request.get_cookie('csrf_token')
    if not token or not cookie_token or not hmac.compare_digest(token, cookie_token):
        from bottle import abort
        abort(403, "CSRF token missing or invalid")

# Auth Decorators
def require_staff(callback):
    def wrapper(*args, **kwargs):
        if 'user' in kwargs:
             return callback(*args, **kwargs)
        session = get_session()
        if not session or session.get('role') != 'staff':
            redirect('/staff/login')
        user = None
        try:
            user = StaffUser.get_by_id(session['user_id'])
        except StaffUser.DoesNotExist:
            clear_session()
            redirect('/staff/login')
        
        if not user.is_active:
            clear_session()
            redirect('/staff/login')
        kwargs['user'] = user
        return callback(*args, **kwargs)
    wrapper.__wrapped__ = callback
    return wrapper

def require_admin(callback):
    def wrapper(*args, **kwargs):
        if 'user' in kwargs:
             return callback(*args, **kwargs)
        session = get_session()
        if not session or session.get('role') != 'staff':
            redirect('/staff/login')
        user = None
        try:
            user = StaffUser.get_by_id(session['user_id'])
        except StaffUser.DoesNotExist:
            clear_session()
            redirect('/staff/login')
        
        if not user.is_active or user.role != 'staff_admin':
            from bottle import abort
            abort(403, "Admin access required")
        kwargs['user'] = user
        return callback(*args, **kwargs)
    wrapper.__wrapped__ = callback
    return wrapper

def require_client(callback):
    def wrapper(*args, **kwargs):
        if 'user' in kwargs:
             return callback(*args, **kwargs)
        session = get_session()
        if not session or session.get('role') != 'client':
            redirect('/client/login')
        user = None
        try:
            user = ClientUser.get_by_id(session['user_id'])
        except ClientUser.DoesNotExist:
            clear_session()
            redirect('/client/login')
        
        if not user.is_active:
            clear_session()
            redirect('/client/login')
        kwargs['user'] = user
        return callback(*args, **kwargs)
    wrapper.__wrapped__ = callback
    return wrapper

def can_access_project(staff_user, project):
    from config import RESTRICT_STAFF_TO_ASSIGNED_PROJECTS
    from models import ProjectStaff
    if staff_user.role == 'staff_admin':
        return True
    if not RESTRICT_STAFF_TO_ASSIGNED_PROJECTS:
        return True
    return ProjectStaff.select().where(ProjectStaff.project == project, ProjectStaff.staff == staff_user).exists()
