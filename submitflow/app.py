import logging
import os

from bottle import Bottle, request, response, abort, static_file

from submitflow import settings, __version__
from submitflow.models import init_database, init_db, db
from submitflow.web import view, base_context

logger = logging.getLogger(__name__)

STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'static')

CONTENT_SECURITY_POLICY = (
    "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
    "font-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'none'; "
    "form-action 'self'; frame-ancestors 'none'"
)

# デモモードでも許可する POST
DEMO_ALLOWED_POSTS = {'/staff/login', '/client/login', '/staff/logout', '/client/logout'}


class ConfigurationError(RuntimeError):
    pass


def check_configuration():
    """起動時に致命的な設定ミスを検出する。"""
    if not settings.is_secret_key_secure():
        if settings.DEBUG:
            logger.warning("SECRET_KEY is insecure. This is allowed only because DEBUG=True.")
        else:
            raise ConfigurationError(
                "SECRET_KEY が未設定または安全ではありません（32文字以上のランダムな文字列が必要です）。\n"
                "`python manage.py init` を実行して config.py を生成するか、"
                "環境変数 SUBMITFLOW_SECRET_KEY を設定してください。"
            )


def setup_logging():
    root = logging.getLogger()
    if any(getattr(h, '_submitflow', False) for h in root.handlers):
        return
    try:
        handler = logging.FileHandler(settings.LOG_PATH, encoding='utf-8')
    except OSError:
        handler = logging.StreamHandler()
    handler._submitflow = True
    handler.setFormatter(logging.Formatter('%(asctime)s %(levelname)s %(name)s %(message)s'))
    root.addHandler(handler)
    root.setLevel(logging.DEBUG if settings.DEBUG else logging.INFO)


def _register_error_handlers(target):
    @target.error(400)
    @view('error.html')
    def error400(error):
        message = error.body if isinstance(error.body, str) and error.body else '不正なリクエストです。'
        return base_context(status=400, message=message)

    @target.error(403)
    @view('error.html')
    def error403(error):
        message = 'アクセス権限がありません。'
        if settings.DEMO_MODE and "デモモード" in str(error.body):
            message = error.body
        elif "CSRF" in str(error.body):
            message = '画面の有効期限が切れたか、不正なリクエストです。ページを再読み込みしてからもう一度お試しください。'
        return base_context(status=403, message=message)

    @target.error(404)
    @view('error.html')
    def error404(error):
        return base_context(status=404, message='ページが見つかりません。')

    @target.error(405)
    @view('error.html')
    def error405(error):
        return base_context(status=405, message='許可されていない操作です。')

    @target.error(500)
    @view('error.html')
    def error500(error):
        logger.error("500 Error: %s\n%s", error.exception, error.traceback)
        return base_context(status=500, message='サーバー内部エラーが発生しました。システム管理者に連絡してください。')


_app = None


def create_app(check_config=True):
    """設定を検証し DB を初期化したうえで WSGI アプリを返す。

    ルーティングは一度だけ組み立てて使い回す（設定値は各リクエスト時に参照される）。
    """
    global _app
    if check_config:
        check_configuration()
    settings.ensure_dirs()
    setup_logging()
    if db.database is None:
        init_database()
    init_db()
    if _app is None:
        _app = _build_app()
    return _app


def _build_app():
    from submitflow.routes_staff import staff_app
    from submitflow.routes_client import client_app

    app = Bottle()

    @app.hook('before_request')
    def block_write_methods():
        if settings.DEMO_MODE and request.method in ('POST', 'PUT', 'DELETE', 'PATCH'):
            if request.path in DEMO_ALLOWED_POSTS:
                return
            abort(403, "デモモードのため、データの作成・更新・削除は制限されています。")

    @app.hook('after_request')
    def security_headers():
        response.set_header('X-Content-Type-Options', 'nosniff')
        response.set_header('X-Frame-Options', 'DENY')
        # 画面はインラインスクリプト・インラインスタイルを使わない設計のため、厳しい CSP をかけられる
        response.set_header('Content-Security-Policy', CONTENT_SECURITY_POLICY)
        response.set_header('Referrer-Policy', 'same-origin')
        if request.path.startswith(('/staff', '/client')):
            response.set_header('Cache-Control', 'no-store')

    # マウントしたサブアプリ内のエラーにも同じエラーページを使う
    # （before/after_request フックは親アプリ側で全リクエストに適用される）
    for sub in (staff_app, client_app):
        if not getattr(sub, '_submitflow_errors', False):
            _register_error_handlers(sub)
            sub._submitflow_errors = True
    _register_error_handlers(app)

    app.mount('/staff/', staff_app)
    app.mount('/client/', client_app)

    @app.route('/static/<filename:path>')
    def server_static(filename):
        return static_file(filename, root=STATIC_DIR)

    @app.route('/')
    @view('index.html')
    def index():
        return base_context()

    @app.route('/staff')
    def staff_root():
        from bottle import redirect
        redirect('/staff/')

    @app.route('/client')
    def client_root():
        from bottle import redirect
        redirect('/client/')

    @app.route('/api/version')
    def api_version():
        return {"version": __version__, "system": "SubmitFlow-OSS", "status": "OK"}

    return app
