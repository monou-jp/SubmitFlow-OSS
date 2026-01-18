import sys
import os
import shutil
import datetime
import argparse
from models import init_db, StaffUser, db
from auth import hash_password, check_password_strength
from config import BASE_DIR, DB_PATH, UPLOAD_DIR

def create_admin(username, display_name, password):
    # Check if already exists
    if StaffUser.select().where(StaffUser.username == username).exists():
        print(f"Error: User {username} already exists.")
        return

    # Check password
    ok, msg = check_password_strength(password)
    if not ok:
        print(f"Error: {msg}")
        return

    StaffUser.create(
        username=username,
        display_name=display_name,
        password_hash=hash_password(password),
        role='staff_admin'
    )
    print(f"Admin user {username} created successfully.")

def backup():
    timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_dir = os.path.join(BASE_DIR, "backups", timestamp)
    os.makedirs(backup_dir, exist_ok=True)

    # Backup SQLite
    if os.path.exists(DB_PATH):
        shutil.copy2(DB_PATH, os.path.join(backup_dir, "app.db"))
        print(f"Database backed up to {os.path.join(backup_dir, 'app.db')}")
    else:
        print("Warning: Database file not found.")

    # Backup Uploads
    if os.path.exists(UPLOAD_DIR):
        # Create a zip of uploads
        shutil.make_archive(os.path.join(backup_dir, "uploads"), 'zip', UPLOAD_DIR)
        print(f"Uploads backed up to {os.path.join(backup_dir, 'uploads.zip')}")
    else:
        print("Warning: Uploads directory not found.")

    print(f"\nBackup completed: {backup_dir}")

def restore(path):
    if not os.path.exists(path):
        print(f"Error: Path {path} does not exist.")
        return

    # Confirm
    print(f"WARNING: This will overwrite current database and uploads from {path}.")
    confirm = input("Continue? (y/N): ")
    if confirm.lower() != 'y':
        print("Aborted.")
        return

    # Restore DB
    db_backup = os.path.join(path, "app.db")
    if os.path.exists(db_backup):
        db.close()
        shutil.copy2(db_backup, DB_PATH)
        print("Database restored.")
    
    # Restore Uploads
    uploads_zip = os.path.join(path, "uploads.zip")
    if os.path.exists(uploads_zip):
        if os.path.exists(UPLOAD_DIR):
            shutil.rmtree(UPLOAD_DIR)
        os.makedirs(UPLOAD_DIR, exist_ok=True)
        shutil.unpack_archive(uploads_zip, UPLOAD_DIR, 'zip')
        print("Uploads restored.")

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='SubmitFlow Management Tool')
    subparsers = parser.add_subparsers(dest='command')

    subparsers.add_parser('init-db', help='Initialize the database')

    parser_admin = subparsers.add_parser('create-admin', help='Create an admin user')
    parser_admin.add_argument('--username', required=True)
    parser_admin.add_argument('--display-name', required=True)
    parser_admin.add_argument('--password', required=True)

    subparsers.add_parser('backup', help='Backup database and uploads')

    subparsers.add_parser('seed', help='Insert dummy seed data for demo/testing')

    parser_restore = subparsers.add_parser('restore', help='Restore from a backup directory')
    parser_restore.add_argument('--from', dest='path', required=True)

    args = parser.parse_args()

    if args.command == 'init-db':
        if not os.path.exists(os.path.dirname(DB_PATH)):
            os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
        init_db()
        print("Database initialized.")
    elif args.command == 'create-admin':
        create_admin(args.username, args.display_name, args.password)
    elif args.command == 'backup':
        backup()
    elif args.command == 'seed':
        from seed_data import seed
        seed()
    elif args.command == 'restore':
        restore(args.path)
    else:
        parser.print_help()
