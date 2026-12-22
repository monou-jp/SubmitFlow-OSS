#!/usr/bin/env python3
"""SubmitFlow のエントリーポイント。

- CGI として呼び出された場合（環境変数 GATEWAY_INTERFACE がある場合）は CGI で応答します。
- コマンドラインから実行した場合は開発用サーバーを起動します（`python index.py`）。

レンタルサーバー等で 1 行目の Python のパスが異なる場合は書き換えてください。
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from bottle import run  # noqa: E402

from submitflow import settings  # noqa: E402
from submitflow.app import create_app, ConfigurationError  # noqa: E402


def main():
    is_cgi = 'GATEWAY_INTERFACE' in os.environ
    try:
        app = create_app()
    except ConfigurationError as e:
        if is_cgi:
            sys.stdout.write("Status: 500 Internal Server Error\r\nContent-Type: text/plain; charset=utf-8\r\n\r\n")
            sys.stdout.write("SubmitFlow configuration error. See server logs.\n")
            sys.stderr.write(str(e) + "\n")
            return
        sys.exit(f"[SubmitFlow] {e}")

    if is_cgi:
        run(app, server='cgi', quiet=True)
    else:
        print(f"SubmitFlow: http://{settings.DEV_HOST}:{settings.DEV_PORT}/ (Ctrl+C で停止)")
        run(app, host=settings.DEV_HOST, port=settings.DEV_PORT, debug=settings.DEBUG,
            reloader=settings.DEBUG, quiet=False)


if __name__ == '__main__':
    main()
