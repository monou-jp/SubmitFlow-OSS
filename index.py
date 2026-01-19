#!/usr/local/bin/python3

import os
import logging
from bottle import Bottle, redirect, static_file, run, jinja2_view, request, TEMPLATE_PATH, response, abort
from config import BASE_DIR, DEBUG, LOG_PATH, DEMO_MODE

# Template lookup path
TEMPLATE_PATH.insert(0, os.path.join(BASE_DIR, 'templates'))
from models import init_db, DemoModeError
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

# Demo mode hook
@app.hook('before_request')
def block_write_methods():
    if DEMO_MODE:
        if request.method in ['POST', 'PUT', 'DELETE', 'PATCH']:
            # Allow login since it's needed for the demo
            if request.path in ['/staff/login', '/client/login']:
                return
            
            # For JSON/API requests
            if request.is_xhr or 'application/json' in request.headers.get('Accept', ''):
                response.status = 403
                return {"error": "Demo mode: Data modification is not allowed."}
            
            # For regular form submissions
            abort(403, "デモモードのため、データの作成・更新・削除は制限されています。")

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
    return {'demo_mode': DEMO_MODE}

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
    message = 'アクセス権限がありません。'
    if DEMO_MODE and "デモモード" in str(error.body):
        message = error.body
    return {'status': 403, 'message': message, 'demo_mode': DEMO_MODE}

@app.error(404)
@staff_app.error(404)
@client_app.error(404)
@jinja2_view('error.html')
def error404(error):
    return {'status': 404, 'message': 'ページが見つかりません。', 'demo_mode': DEMO_MODE}

@app.error(500)
@staff_app.error(500)
@client_app.error(500)
@jinja2_view('error.html')
def error500(error):
    logger.error(f"500 Error: {error.exception}", exc_info=True)
    return {'status': 500, 'message': 'サーバー内部エラーが発生しました。システム管理者に連絡してください。', 'demo_mode': DEMO_MODE}

if __name__ == '__main__':
    # Initialize DB if not exists
    if not os.path.exists(os.path.join(BASE_DIR, 'data', 'app.db')):
        init_db()
        print("Database initialized.")
    
    if os.path.exists("dev.flag"):
        run(app, host='localhost', port=8088, debug=DEBUG, reloader=DEBUG)
    else:
        run(app, server='cgi')
