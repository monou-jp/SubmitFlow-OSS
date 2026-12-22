import datetime
import hashlib
import hmac
import logging
import secrets

from bottle import request, response, redirect, abort
from itsdangerous import URLSafeTimedSerializer, BadSignature, SignatureExpired

from submitflow import settings
from submitflow.models import StaffUser, ClientUser, LoginAttempt, ProjectStaff, DemoModeError

logger = logging.getLogger(__name__)

SESSION_COOKIE = 'sf_session'
CSRF_COOKIE = 'sf_csrf'

# ---------------------------------------------------------------------------
# パスワードポリシー
# ---------------------------------------------------------------------------

_WEAK_PASSWORDS = {
    "password12345", "123456789012", "qwertyuiopas", "password123456",
    "admin12345678", "submitflow123", "password1234", "administrator1",
}


def check_password_strength(password):
    password = password or ""
    if len(password) < settings.PASSWORD_MIN_LENGTH:
        return False, f"パスワードは{settings.PASSWORD_MIN_LENGTH}文字以上である必要があります。"
    if password.lower() in _WEAK_PASSWORDS:
        return False, "このパスワードは脆弱なため使用できません。"
    has_upper = any(c.isupper() for c in password)
    has_lower = any(c.islower() for c in password)
    has_digit = any(c.isdigit() for c in password)
    if not (has_upper and has_lower and has_digit):
        return False, "パスワードには英大文字、英小文字、数字をすべて含める必要があります。"
    return True, ""


# ---------------------------------------------------------------------------
# パスワードハッシュ（PBKDF2-SHA256、ユーザーごとのランダムソルト）
# 形式: "<iterations>$<salt hex>$<key hex>"（v1.0 と同じ形式なので旧ハッシュも検証可能）
# ---------------------------------------------------------------------------

def hash_password(password, iterations=None):
    iterations = iterations or settings.PBKDF2_ITERATIONS
    salt = secrets.token_bytes(16)
    key = hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), salt, iterations)
    return f"{iterations}${salt.hex()}${key.hex()}"


def verify_password(password, stored_hash):
    try:
        iterations, salt_hex, key_hex = stored_hash.split('$')
        iterations = int(iterations)
        salt = bytes.fromhex(salt_hex)
        key = bytes.fromhex(key_hex)
    except (AttributeError, ValueError):
        return False
    new_key = hashlib.pbkdf2_hmac('sha256', (password or "").encode('utf-8'), salt, iterations)
    return hmac.compare_digest(new_key, key)


def needs_rehash(stored_hash):
    """旧形式（反復回数不足・共通ソルト）のハッシュかどうか。"""
    try:
        iterations, salt_hex, _ = stored_hash.split('$')
        if int(iterations) < settings.PBKDF2_ITERATIONS:
            return True
        legacy_salt = (settings.PASSWORD_SALT or "").encode('utf-8').hex()
        return bool(legacy_salt) and salt_hex == legacy_salt
    except (AttributeError, ValueError):
        return True


_dummy_hash = None


def burn_password_check(password):
    """存在しないユーザーでも同等の計算時間をかけ、ユーザー名の推測を防ぐ。"""
    global _dummy_hash
    if _dummy_hash is None:
        _dummy_hash = hash_password(secrets.token_hex(16))
    verify_password(password, _dummy_hash)


def authenticate(model, username, password):
    """認証に成功したユーザーを返す。無効化ユーザーも返すので呼び出し側で is_active を確認すること。"""
    user = model.get_or_none(model.username == (username or ""))
    if user is None:
        burn_password_check(password)
        return None
    if not verify_password(password, user.password_hash):
        return None
    if needs_rehash(user.password_hash):
        old_hash = user.password_hash
        try:
            user.password_hash = hash_password(password)
            user.save()
        except DemoModeError:
            # デモモードでは保存できない。メモリ上の値も元に戻さないと、
            # 発行するセッションの指紋が DB の値と食い違い、直後にログアウトされてしまう。
            user.password_hash = old_hash
    return user


# ---------------------------------------------------------------------------
# セッション（itsdangerous で署名した JSON を Cookie に保存）
# ---------------------------------------------------------------------------

def _serializer():
    return URLSafeTimedSerializer(settings.SECRET_KEY, salt='submitflow-session')


def _password_fingerprint(user):
    """パスワード変更で既存セッションを無効にするための指紋。"""
    return hmac.new(settings.SECRET_KEY.encode('utf-8'), user.password_hash.encode('utf-8'),
                    hashlib.sha256).hexdigest()[:16]


def is_https():
    if request.urlparts.scheme == 'https':
        return True
    if settings.TRUST_PROXY_HEADERS:
        return request.headers.get('X-Forwarded-Proto', '').split(',')[0].strip() == 'https'
    return False


def _cookie_secure():
    if settings.SESSION_COOKIE_SECURE is None:
        return is_https()
    return bool(settings.SESSION_COOKIE_SECURE)


def client_ip():
    if settings.TRUST_PROXY_HEADERS:
        forwarded = request.headers.get('X-Forwarded-For', '')
        if forwarded:
            return forwarded.split(',')[0].strip()
    return request.environ.get('REMOTE_ADDR') or 'unknown'


def set_session(user, role):
    data = {'uid': user.id, 'role': role, 'pv': _password_fingerprint(user)}
    token = _serializer().dumps(data)
    response.set_cookie(SESSION_COOKIE, token, httponly=True, path='/', secure=_cookie_secure(),
                        samesite='Lax', max_age=settings.SESSION_LIFETIME)
    # ログイン時に CSRF トークンも更新する（セッション固定化対策）
    _issue_csrf_token()


def get_session():
    token = request.get_cookie(SESSION_COOKIE)
    if not token:
        return None
    try:
        data = _serializer().loads(token, max_age=settings.SESSION_LIFETIME)
    except (BadSignature, SignatureExpired):
        return None
    if not isinstance(data, dict) or 'uid' not in data or 'role' not in data:
        return None
    return data


def clear_session():
    response.delete_cookie(SESSION_COOKIE, path='/')


def _load_session_user(role, model):
    session = get_session()
    if not session or session.get('role') != role:
        return None
    user = model.get_or_none(model.id == session['uid'])
    if user is None or not user.is_active:
        return None
    if not hmac.compare_digest(session.get('pv', ''), _password_fingerprint(user)):
        return None
    return user


def current_staff():
    return _load_session_user('staff', StaffUser)


def current_client():
    return _load_session_user('client', ClientUser)


# ---------------------------------------------------------------------------
# ログイン試行回数の制限
# ---------------------------------------------------------------------------

def record_login_attempt(username, ip_address, is_successful):
    LoginAttempt.create(
        username=(username or "")[:150],
        ip_address=ip_address or 'unknown',
        is_successful=is_successful,
        attempt_time=datetime.datetime.now(),
    )
    # 古い記録の掃除（1%の確率で実行）
    if secrets.randbelow(100) == 0:
        cutoff = datetime.datetime.now() - datetime.timedelta(days=30)
        LoginAttempt.delete().where(LoginAttempt.attempt_time < cutoff).execute()


def is_login_locked(username, ip_address):
    since = datetime.datetime.now() - datetime.timedelta(seconds=settings.LOGIN_LIMIT_WINDOW)
    attempts = LoginAttempt.select().where(
        (LoginAttempt.username == (username or "")) | (LoginAttempt.ip_address == (ip_address or 'unknown')),
        LoginAttempt.attempt_time > since,
        LoginAttempt.is_successful == False,  # noqa: E712
    ).count()
    return attempts >= settings.LOGIN_LIMIT_ATTEMPTS


# ---------------------------------------------------------------------------
# CSRF 対策（Double Submit Cookie）
# ---------------------------------------------------------------------------

def _issue_csrf_token():
    token = secrets.token_urlsafe(32)
    response.set_cookie(CSRF_COOKIE, token, httponly=True, path='/', secure=_cookie_secure(), samesite='Lax')
    request.environ['submitflow.csrf_token'] = token
    return token


def get_csrf_token():
    token = request.environ.get('submitflow.csrf_token') or request.get_cookie(CSRF_COOKIE)
    if not token:
        token = _issue_csrf_token()
    return token


def check_csrf():
    token = request.forms.get('csrf_token')
    cookie_token = request.get_cookie(CSRF_COOKIE)
    if not token or not cookie_token or not hmac.compare_digest(str(token), str(cookie_token)):
        abort(403, "CSRF token missing or invalid")


# ---------------------------------------------------------------------------
# 認可デコレーター
# ---------------------------------------------------------------------------

def _decorate(loader, login_url, admin_only=False):
    def decorator(callback):
        def wrapper(*args, **kwargs):
            user = loader()
            if user is None:
                clear_session()
                redirect(login_url)
            if admin_only and user.role != 'staff_admin':
                abort(403, "Admin access required")
            kwargs['user'] = user
            return callback(*args, **kwargs)
        wrapper.__name__ = callback.__name__
        wrapper.__doc__ = callback.__doc__
        wrapper.__wrapped__ = callback
        return wrapper
    return decorator


require_staff = _decorate(current_staff, '/staff/login')
require_admin = _decorate(current_staff, '/staff/login', admin_only=True)
require_client = _decorate(current_client, '/client/login')


def is_admin(staff_user):
    return staff_user.role == 'staff_admin'


def can_access_project(staff_user, project):
    if is_admin(staff_user) or not settings.RESTRICT_STAFF_TO_ASSIGNED_PROJECTS:
        return True
    return ProjectStaff.select().where(
        ProjectStaff.project == project, ProjectStaff.staff == staff_user
    ).exists()


def accessible_project_ids(staff_user):
    """閲覧可能な案件IDのリスト。制限なしの場合は None を返す。"""
    if is_admin(staff_user) or not settings.RESTRICT_STAFF_TO_ASSIGNED_PROJECTS:
        return None
    return [ps.project_id for ps in ProjectStaff.select(ProjectStaff.project).where(ProjectStaff.staff == staff_user)]
