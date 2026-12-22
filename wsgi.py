"""WSGI サーバー用エントリーポイント。

例:
    waitress-serve --listen=0.0.0.0:8088 wsgi:application
    gunicorn -w 2 -b 0.0.0.0:8088 wsgi:application
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from submitflow.app import create_app  # noqa: E402

application = create_app()
