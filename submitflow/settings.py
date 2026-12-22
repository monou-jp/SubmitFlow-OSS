"""SubmitFlow の設定値。

読み込み順（後勝ち）:
  1. このファイルに書かれた既定値
  2. プロジェクト直下の ``config.py``（環境変数 ``SUBMITFLOW_CONFIG`` で別パスを指定可）
  3. ``SUBMITFLOW_`` で始まる環境変数（Docker などでの利用を想定）

アプリケーション内からは ``from submitflow import settings`` として
``settings.SECRET_KEY`` のように実行時に参照してください。
"""
import importlib.util
import os

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# ---------------------------------------------------------------------------
# 既定値
# ---------------------------------------------------------------------------

# セキュリティ
SECRET_KEY = ""                 # 必須。`python manage.py init` で自動生成されます
SESSION_LIFETIME = 8 * 3600     # セッション有効期間（秒）
SESSION_COOKIE_SECURE = None    # None=HTTPSアクセス時のみSecure属性を付与 / True / False
LOGIN_LIMIT_ATTEMPTS = 5        # 同一IPまたは同一ユーザー名での失敗許容回数
LOGIN_LIMIT_WINDOW = 15 * 60    # 失敗回数を数える期間＝ロック時間（秒）
PASSWORD_MIN_LENGTH = 12
PBKDF2_ITERATIONS = 600000
TRUST_PROXY_HEADERS = False     # リバースプロキシ配下で X-Forwarded-For / -Proto を信頼する

# 公開URL（例: "https://submit.example.com"）。催促文面に載せるURLに使用します。
# 未設定の場合はアクセス中のURLから推測します。
BASE_URL = ""

# パス
DATA_DIR = None                 # None の場合 BASE_DIR/data
DB_PATH = None                  # None の場合 DATA_DIR/app.db
UPLOAD_DIR = None               # None の場合 DATA_DIR/uploads
LOG_DIR = None                  # None の場合 DATA_DIR/logs
LOG_PATH = None                 # None の場合 LOG_DIR/app.log
BACKUP_DIR = None               # None の場合 DATA_DIR/backups

# アップロード
MAX_UPLOAD_BYTES = 10 * 1024 * 1024  # 10MB
MAX_TEXT_LENGTH = 50000              # テキスト提出の最大文字数
ALLOWED_EXTENSIONS = {
    'image': ['.jpg', '.jpeg', '.png', '.gif', '.webp', '.svg'],
    'pdf': ['.pdf'],
    'text': ['.txt', '.md', '.csv'],
    'other': ['.zip', '.7z', '.rar', '.docx', '.xlsx', '.pptx', '.ai', '.psd', '.eps'],
}

# 動作モード
DEBUG = False
DEMO_MODE = False                # True で読み取り専用のデモサイトとして動作

# 権限: True にすると、担当者(staff_member)は割り当てられた案件のみ閲覧できます
RESTRICT_STAFF_TO_ASSIGNED_PROJECTS = False

# 文言カスタマイズ（初期値。管理画面の「システム設定」から上書きできます）
UI_LABELS = {
    "request_list_title": "提出依頼一覧",
    "required_label": "必須",
    "optional_label": "任意",
    "status_pending": "未提出",
    "status_submitted": "提出済",
    "status_needs_revision": "要修正",
    "status_checked": "確認済",
    "material_label": "素材・原稿",
}

# 催促
REMIND_SOON_DAYS = 3
REMINDER_TEMPLATE_TEXT = """【催促】素材提出のお願い（{project_name}）

{client_name}様

お世話になっております。
以下の素材の提出期限が近づいている、もしくは過ぎております。
ご確認のほど、よろしくお願いいたします。

■対象素材
{request_title}
期限: {due_date}

■提出URL
{submit_url}

以上、よろしくお願いいたします。"""

# 開発サーバー
DEV_HOST = "127.0.0.1"
DEV_PORT = 8088

# 旧バージョンとの互換用（v1.0 のパスワードハッシュは全ユーザー共通ソルトでした）
PASSWORD_SALT = ""

# 安全でないと判断する SECRET_KEY（v1.0 の config.example.py の初期値など）
INSECURE_SECRET_KEYS = {
    "",
    "change-this-to-a-very-secret-string",
    "change-me",
    "secret",
}

# ---------------------------------------------------------------------------
# config.py / 環境変数による上書き
# ---------------------------------------------------------------------------

CONFIG_FILE = os.environ.get("SUBMITFLOW_CONFIG") or os.path.join(BASE_DIR, "config.py")
CONFIG_LOADED = False

_ENV_BOOL = {"DEBUG", "DEMO_MODE", "RESTRICT_STAFF_TO_ASSIGNED_PROJECTS", "TRUST_PROXY_HEADERS"}
_ENV_INT = {"SESSION_LIFETIME", "LOGIN_LIMIT_ATTEMPTS", "LOGIN_LIMIT_WINDOW", "MAX_UPLOAD_BYTES",
            "MAX_TEXT_LENGTH", "REMIND_SOON_DAYS", "DEV_PORT", "PBKDF2_ITERATIONS"}
_ENV_STR = {"SECRET_KEY", "BASE_URL", "DATA_DIR", "DB_PATH", "UPLOAD_DIR", "LOG_DIR", "LOG_PATH",
            "BACKUP_DIR", "DEV_HOST"}


def _parse_bool(value):
    return str(value).strip().lower() in ("1", "true", "yes", "on")


def _load_config_file(path):
    global CONFIG_LOADED
    if not os.path.isfile(path):
        return
    spec = importlib.util.spec_from_file_location("submitflow_user_config", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    g = globals()
    for key in dir(module):
        if key.isupper():
            g[key] = getattr(module, key)
    CONFIG_LOADED = True


def _load_env():
    g = globals()
    for key in _ENV_BOOL | _ENV_INT | _ENV_STR:
        raw = os.environ.get("SUBMITFLOW_" + key)
        if raw is None:
            continue
        if key in _ENV_BOOL:
            g[key] = _parse_bool(raw)
        elif key in _ENV_INT:
            g[key] = int(raw)
        else:
            g[key] = raw


def resolve_paths():
    """未指定のパスを DATA_DIR から導出する。テストで DATA_DIR を差し替えた後にも呼び出す。"""
    g = globals()
    data_dir = g["DATA_DIR"] or os.path.join(BASE_DIR, "data")
    g["DATA_DIR"] = data_dir
    g["DB_PATH"] = g["DB_PATH"] or os.path.join(data_dir, "app.db")
    g["UPLOAD_DIR"] = g["UPLOAD_DIR"] or os.path.join(data_dir, "uploads")
    g["LOG_DIR"] = g["LOG_DIR"] or os.path.join(data_dir, "logs")
    g["LOG_PATH"] = g["LOG_PATH"] or os.path.join(g["LOG_DIR"], "app.log")
    g["BACKUP_DIR"] = g["BACKUP_DIR"] or os.path.join(data_dir, "backups")


_DENY_HTACCESS = """# SubmitFlow: このディレクトリへのWebアクセスを禁止します
<IfModule mod_authz_core.c>
    Require all denied
</IfModule>
<IfModule !mod_authz_core.c>
    Order allow,deny
    Deny from all
</IfModule>
"""


def ensure_dirs():
    """データ用ディレクトリを作成し、Apache 用のアクセス拒否 .htaccess を置く。"""
    for path in (DATA_DIR, UPLOAD_DIR, LOG_DIR, os.path.dirname(DB_PATH)):
        os.makedirs(path, exist_ok=True)
    htaccess = os.path.join(DATA_DIR, ".htaccess")
    if not os.path.exists(htaccess):
        try:
            with open(htaccess, "w", encoding="utf-8") as f:
                f.write(_DENY_HTACCESS)
        except OSError:
            pass


def is_secret_key_secure():
    key = SECRET_KEY or ""
    return key not in INSECURE_SECRET_KEYS and len(key) >= 32


def all_allowed_extensions():
    exts = set()
    for values in ALLOWED_EXTENSIONS.values():
        exts.update(e.lower() for e in values)
    return exts


_load_config_file(CONFIG_FILE)
_load_env()
resolve_paths()
