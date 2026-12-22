#!/usr/bin/env python3
"""SubmitFlow 管理コマンド。

    python manage.py init                 # config.py の生成（SECRET_KEY 自動生成）と DB 初期化
    python manage.py create-admin         # 管理者ユーザーの作成（パスワードは対話入力）
    python manage.py reset-password       # パスワードの再設定
    python manage.py runserver            # 開発用サーバーの起動
    python manage.py check                # 設定の確認
    python manage.py backup / restore     # バックアップ / リストア
    python manage.py seed                 # デモ用データの投入（既存データは削除されます）

詳しくは `python manage.py <command> --help` を参照してください。
"""
import argparse
import datetime
import getpass
import os
import secrets
import shutil
import sys

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE_DIR)
CONFIG_PATH = os.path.join(BASE_DIR, 'config.py')
CONFIG_EXAMPLE_PATH = os.path.join(BASE_DIR, 'config.example.py')
SECRET_PLACEHOLDER = '__GENERATE_ME__'


def confirm(message, assume_yes=False):
    if assume_yes:
        return True
    try:
        return input(f"{message} (y/N): ").strip().lower() == 'y'
    except EOFError:
        return False


def prompt_password(password=None):
    from submitflow.auth import check_password_strength
    if password is None:
        while True:
            password = getpass.getpass("パスワード: ")
            again = getpass.getpass("パスワード（確認）: ")
            if password != again:
                print("パスワードが一致しません。もう一度入力してください。")
                continue
            break
    ok, msg = check_password_strength(password)
    if not ok:
        print(f"Error: {msg}")
        return None
    return password


# ---------------------------------------------------------------------------
# commands
# ---------------------------------------------------------------------------

def cmd_init(args):
    if os.path.exists(CONFIG_PATH):
        print(f"config.py は既に存在します: {CONFIG_PATH}")
    else:
        with open(CONFIG_EXAMPLE_PATH, encoding='utf-8') as f:
            content = f.read()
        if SECRET_PLACEHOLDER not in content:
            sys.exit("config.example.py に SECRET_KEY のプレースホルダーが見つかりません。")
        content = content.replace(SECRET_PLACEHOLDER, secrets.token_urlsafe(48), 1)
        with open(CONFIG_PATH, 'w', encoding='utf-8') as f:
            f.write(content)
        try:
            os.chmod(CONFIG_PATH, 0o600)
        except OSError:
            pass
        print(f"config.py を作成しました（SECRET_KEY を自動生成しました）: {CONFIG_PATH}")

    # config.py を作成した後で設定を読み込む
    from submitflow import settings
    from submitflow.models import init_database, init_db, StaffUser
    init_database()
    init_db()
    print(f"データベースを初期化しました: {settings.DB_PATH}")

    if StaffUser.select().count() == 0:
        print("\n管理者ユーザーがまだありません。次のコマンドで作成してください:")
        print("  python manage.py create-admin --username admin --display-name \"管理者\"")


def cmd_init_db(args):
    from submitflow import settings
    from submitflow.models import init_database, init_db
    init_database()
    init_db()
    print(f"Database initialized: {settings.DB_PATH}")


def cmd_create_admin(args):
    from submitflow.models import init_database, init_db, StaffUser
    from submitflow.auth import hash_password
    init_database()
    init_db()
    if StaffUser.select().where(StaffUser.username == args.username).exists():
        sys.exit(f"Error: ユーザー {args.username} は既に存在します。")
    password = prompt_password(args.password)
    if password is None:
        sys.exit(1)
    StaffUser.create(username=args.username, display_name=args.display_name,
                     password_hash=hash_password(password), role='staff_admin')
    print(f"管理者ユーザー {args.username} を作成しました。")


def cmd_reset_password(args):
    from submitflow.models import init_database, StaffUser, ClientUser
    from submitflow.auth import hash_password
    init_database()
    model = ClientUser if args.client else StaffUser
    user = model.get_or_none(model.username == args.username)
    if user is None:
        sys.exit(f"Error: ユーザー {args.username} が見つかりません。")
    password = prompt_password(args.password)
    if password is None:
        sys.exit(1)
    user.password_hash = hash_password(password)
    user.is_active = True
    user.save()
    from submitflow.models import LoginAttempt
    LoginAttempt.delete().where(LoginAttempt.username == args.username).execute()
    print(f"{args.username} のパスワードを再設定しました（ログインロックも解除しました）。")


def cmd_check(args):
    from submitflow import settings
    problems = 0
    print(f"config.py: {'読み込み済み' if settings.CONFIG_LOADED else '見つかりません（既定値と環境変数で動作）'}")
    if settings.is_secret_key_secure():
        print("[OK]   SECRET_KEY")
    else:
        print("[NG]   SECRET_KEY が未設定または短すぎます（python manage.py init で生成できます）")
        problems += 1
    if settings.DEBUG:
        print("[WARN] DEBUG=True です。本番環境では False にしてください。")
    if settings.DEMO_MODE:
        print("[INFO] DEMO_MODE=True（読み取り専用）で動作します。")
    if not settings.BASE_URL:
        print("[INFO] BASE_URL が未設定です（催促文面のURLはアクセス中のURLから推測されます）")
    for label, path in (("DATA_DIR", settings.DATA_DIR), ("UPLOAD_DIR", settings.UPLOAD_DIR),
                        ("LOG_DIR", settings.LOG_DIR)):
        if os.path.isdir(path) and os.access(path, os.W_OK):
            print(f"[OK]   {label}: {path}")
        else:
            print(f"[NG]   {label} が存在しないか書き込めません: {path}")
            problems += 1
    if os.path.exists(settings.DB_PATH):
        print(f"[OK]   DB: {settings.DB_PATH}")
    else:
        print(f"[NG]   DB がありません（python manage.py init を実行してください）: {settings.DB_PATH}")
        problems += 1
    sys.exit(1 if problems else 0)


def cmd_runserver(args):
    from bottle import run
    from submitflow import settings
    from submitflow.app import create_app, ConfigurationError
    try:
        app = create_app()
    except ConfigurationError as e:
        sys.exit(f"[SubmitFlow] {e}")
    host = args.host or settings.DEV_HOST
    port = args.port or settings.DEV_PORT
    print(f"SubmitFlow: http://{host}:{port}/ (Ctrl+C で停止)")
    run(app, host=host, port=port, server=args.server, debug=settings.DEBUG,
        reloader=settings.DEBUG and args.server == 'wsgiref')


def cmd_backup(args):
    from submitflow import settings
    timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_dir = os.path.join(args.dest or settings.BACKUP_DIR, timestamp)
    os.makedirs(backup_dir, exist_ok=True)

    if os.path.exists(settings.DB_PATH):
        # 稼働中でも整合性のあるコピーを取るため SQLite のバックアップ API を使う
        import sqlite3
        src = sqlite3.connect(settings.DB_PATH)
        dst = sqlite3.connect(os.path.join(backup_dir, "app.db"))
        with dst:
            src.backup(dst)
        src.close()
        dst.close()
        print(f"Database backed up to {os.path.join(backup_dir, 'app.db')}")
    else:
        print("Warning: Database file not found.")

    if os.path.exists(settings.UPLOAD_DIR):
        shutil.make_archive(os.path.join(backup_dir, "uploads"), 'zip', settings.UPLOAD_DIR)
        print(f"Uploads backed up to {os.path.join(backup_dir, 'uploads.zip')}")
    else:
        print("Warning: Uploads directory not found.")
    print(f"\nBackup completed: {backup_dir}")


def cmd_restore(args):
    from submitflow import settings
    path = args.path
    if not os.path.isdir(path):
        sys.exit(f"Error: {path} が見つかりません。")
    if not confirm(f"現在のデータベースとアップロードファイルを {path} の内容で上書きします。続行しますか？", args.yes):
        print("中止しました。")
        return

    db_backup = os.path.join(path, "app.db")
    if os.path.exists(db_backup):
        os.makedirs(os.path.dirname(settings.DB_PATH), exist_ok=True)
        shutil.copy2(db_backup, settings.DB_PATH)
        print("Database restored.")

    uploads_zip = os.path.join(path, "uploads.zip")
    if os.path.exists(uploads_zip):
        if os.path.exists(settings.UPLOAD_DIR):
            shutil.rmtree(settings.UPLOAD_DIR)
        os.makedirs(settings.UPLOAD_DIR, exist_ok=True)
        shutil.unpack_archive(uploads_zip, settings.UPLOAD_DIR, 'zip')
        print("Uploads restored.")


def cmd_seed(args):
    if not confirm("既存のデータをすべて削除し、デモ用データを投入します。続行しますか？", args.yes):
        print("中止しました。")
        return
    from submitflow.models import init_database, init_db
    from submitflow.seed import seed
    init_database()
    init_db()
    seed()


def build_parser():
    parser = argparse.ArgumentParser(description='SubmitFlow Management Tool')
    sub = parser.add_subparsers(dest='command')

    p = sub.add_parser('init', help='config.py を生成（SECRET_KEY 自動生成）し DB を初期化する')
    p.set_defaults(func=cmd_init)

    p = sub.add_parser('init-db', help='DB のテーブルを作成する')
    p.set_defaults(func=cmd_init_db)

    p = sub.add_parser('create-admin', help='管理者ユーザーを作成する')
    p.add_argument('--username', required=True)
    p.add_argument('--display-name', required=True)
    p.add_argument('--password', help='省略すると対話入力（シェル履歴に残らないので推奨）')
    p.set_defaults(func=cmd_create_admin)

    p = sub.add_parser('reset-password', help='ユーザーのパスワードを再設定する')
    p.add_argument('--username', required=True)
    p.add_argument('--client', action='store_true', help='クライアントユーザーを対象にする')
    p.add_argument('--password', help='省略すると対話入力')
    p.set_defaults(func=cmd_reset_password)

    p = sub.add_parser('check', help='設定を確認する')
    p.set_defaults(func=cmd_check)

    p = sub.add_parser('runserver', help='開発用サーバーを起動する')
    p.add_argument('--host')
    p.add_argument('--port', type=int)
    p.add_argument('--server', default='wsgiref', help='bottle のサーバーアダプタ名（waitress など）')
    p.set_defaults(func=cmd_runserver)

    p = sub.add_parser('backup', help='DB とアップロードファイルをバックアップする')
    p.add_argument('--dest', help='保存先ディレクトリ（既定: data/backups）')
    p.set_defaults(func=cmd_backup)

    p = sub.add_parser('restore', help='バックアップから復元する')
    p.add_argument('--from', dest='path', required=True)
    p.add_argument('--yes', '-y', action='store_true', help='確認をスキップする')
    p.set_defaults(func=cmd_restore)

    p = sub.add_parser('seed', help='デモ用データを投入する（既存データは削除されます）')
    p.add_argument('--yes', '-y', action='store_true', help='確認をスキップする')
    p.set_defaults(func=cmd_seed)
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, 'func', None):
        parser.print_help()
        return
    args.func(args)


if __name__ == '__main__':
    main()
