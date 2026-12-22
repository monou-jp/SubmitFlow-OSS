# SubmitFlow 設定ファイル
#
# `python manage.py init` を実行すると、このファイルを元に config.py が生成され、
# SECRET_KEY にランダムな値が自動で設定されます。手動でコピーする場合は
#   python -c "import secrets; print(secrets.token_urlsafe(48))"
# で生成した値を SECRET_KEY に設定してください。
#
# ここに書いていない項目は submitflow/settings.py の既定値が使われます。
# 設定できる項目の一覧は docs/configuration.md を参照してください。
# config.py には秘密情報が含まれるため、Git にコミットしたり Web 公開したりしないでください。

# --- セキュリティ（必須） -----------------------------------------------------
SECRET_KEY = "__GENERATE_ME__"

# --- 公開URL -----------------------------------------------------------------
# 催促メール文面に載せる提出URLのベース。例: "https://submit.example.com"
BASE_URL = ""

# --- 動作モード ----------------------------------------------------------------
DEBUG = False          # True にするとエラー詳細の表示・自動リロードが有効になります（本番では False）
DEMO_MODE = False      # True にすると読み取り専用のデモサイトになります

# --- 権限 ---------------------------------------------------------------------
# True にすると、担当者(staff_member)は割り当てられた案件のみ閲覧・操作できます
RESTRICT_STAFF_TO_ASSIGNED_PROJECTS = False

# --- アップロード ---------------------------------------------------------------
MAX_UPLOAD_BYTES = 10 * 1024 * 1024  # 10MB
# ALLOWED_EXTENSIONS = {
#     'image': ['.jpg', '.jpeg', '.png', '.gif', '.webp', '.svg'],
#     'pdf': ['.pdf'],
#     'text': ['.txt', '.md', '.csv'],
#     'other': ['.zip', '.7z', '.rar', '.docx', '.xlsx', '.pptx', '.ai', '.psd', '.eps'],
# }

# --- データ保存先 ----------------------------------------------------------------
# 既定ではプロジェクト直下の data/ に DB・アップロードファイル・ログ・バックアップを保存します。
# CGI で公開ディレクトリ内に設置する場合は、公開ディレクトリの外を指定することを推奨します。
# DATA_DIR = "/home/youruser/submitflow-data"

# --- リバースプロキシ ----------------------------------------------------------------
# nginx 等の背後で動かす場合に True にすると X-Forwarded-For / X-Forwarded-Proto を信頼します。
TRUST_PROXY_HEADERS = False

# --- 催促 ---------------------------------------------------------------------
REMIND_SOON_DAYS = 3
# 利用できる差し込み項目: {project_name} {client_name} {request_title} {due_date} {submit_url}
# REMINDER_TEMPLATE_TEXT = """..."""
