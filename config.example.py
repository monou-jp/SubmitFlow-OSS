import os

# Base directory
BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# Security
# 重要：本番稼働時は必ずランダムな長い文字列に変更してください
SECRET_KEY = "change-this-to-a-very-secret-string"  # itsdangerous & cookie signing
PASSWORD_SALT = "another-secret-salt"
SESSION_LIFETIME = 8 * 3600  # 8時間
LOGIN_LIMIT_ATTEMPTS = 5      # 同一IPまたはユーザーIDでの失敗許容回数
LOGIN_LIMIT_WINDOW = 15 * 60  # ロックアウト期間（秒）

# Database
DB_PATH = os.path.join(BASE_DIR, "data", "app.db")
LOG_DIR = os.path.join(BASE_DIR, "data", "logs")
LOG_PATH = os.path.join(LOG_DIR, "app.log")

# Uploads
UPLOAD_DIR = os.path.join(BASE_DIR, "data", "uploads")
MAX_UPLOAD_BYTES = 10 * 1024 * 1024  # 10MB
ALLOWED_EXTENSIONS = {
    'image': ['.jpg', '.jpeg', '.png', '.gif', '.svg'],
    'pdf': ['.pdf'],
    'text': ['.txt', '.md', '.csv'],
    'other': ['.zip', '.rar', '.7z', '.pdf', '.docx', '.xlsx']
}

# Development
DEBUG = False
DEMO_MODE = False  # Set to True for read-only demo site

# 権限設定
RESTRICT_STAFF_TO_ASSIGNED_PROJECTS = False

# 文言カスタマイズ（初期値）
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

# 催促設定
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

# ディレクトリの自動作成
os.makedirs(os.path.join(BASE_DIR, "data"), exist_ok=True)
os.makedirs(UPLOAD_DIR, exist_ok=True)
os.makedirs(LOG_DIR, exist_ok=True)
