import os
import logging
from bottle import Bottle, redirect, static_file, run, jinja2_view, request, TEMPLATE_PATH
from config import BASE_DIR, DEBUG, LOG_PATH

# Template lookup path
TEMPLATE_PATH.insert(0, os.path.join(BASE_DIR, 'templates'))
from models import init_db
from routes_staff import staff_app
from routes_client import client_app

# Logging Setup
logging.basicConfig(
    filename=LOG_PATH,
    level=logging.INFO if not DEBUG else logging.DEBUG,
    format='%(asctime)s %(levelname)s %(name)s %(message)s'
)
logger = logging.getLogger(__name__)

app = Bottle()

# Mount sub-apps
app.mount('/staff', staff_app)
app.mount('/client', client_app)

# Static files
@app.route('/static/<filename:path>')
def server_static(filename):
    return static_file(filename, root=os.path.join(BASE_DIR, 'static'))

@app.route('/')
@jinja2_view('index.html')
def index():
    return {}

@app.route('/api/version')
def api_version():
    return {
        "version": "1.0",
        "system": "SubmitFlow-OSS",
        "status": "OK"
    }

# Error handlers
@app.error(403)
@staff_app.error(403)
@client_app.error(403)
@jinja2_view('error.html')
def error403(error):
    return {'status': 403, 'message': 'アクセス権限がありません。'}

@app.error(404)
@staff_app.error(404)
@client_app.error(404)
@jinja2_view('error.html')
def error404(error):
    return {'status': 404, 'message': 'ページが見つかりません。'}

@app.error(500)
@staff_app.error(500)
@client_app.error(500)
@jinja2_view('error.html')
def error500(error):
    logger.error(f"500 Error: {error.exception}", exc_info=True)
    return {'status': 500, 'message': 'サーバー内部エラーが発生しました。システム管理者に連絡してください。'}

if __name__ == '__main__':
    # Initialize DB if not exists
    if not os.path.exists(os.path.join(BASE_DIR, 'data', 'app.db')):
        init_db()
        print("Database initialized.")
    
    if os.path.exists("dev.flag"):
        run(app, host='localhost', port=8088, debug=DEBUG, reloader=DEBUG)
    else:
        run(app, server='cgi')
