import sys
from models import init_db, StaffUser, ClientOrg, ClientUser, Project, MaterialRequest
from auth import hash_password
import os

def setup():
    print("--- SubmitFlow Setup ---")
    
    # Ensure data dir exists
    if not os.path.exists('data'):
        os.makedirs('data')
        
    init_db()
    print("Database tables created.")

    # Create admin user
    username = input("Enter staff username [admin]: ") or "admin"
    password = input("Enter staff password: ")
    display_name = input("Enter staff display name [Administrator]: ") or "Administrator"
    
    if not password:
        print("Error: Password is required.")
        return

    StaffUser.create(
        username=username,
        password_hash=hash_password(password),
        display_name=display_name,
        role='staff_admin'
    )
    print(f"Staff user '{username}' created.")

    # Optional: Create sample data
    create_sample = input("Create sample data? (y/N): ").lower() == 'y'
    if create_sample:
        org = ClientOrg.create(name="サンプル株式会社")
        ClientUser.create(
            org=org,
            username="client",
            password_hash=hash_password("client123"),
            display_name="クライアント担当者"
        )
        proj = Project.create(org=org, name="コーポレートサイト制作")
        MaterialRequest.create(
            project=proj,
            title="会社ロゴデータ",
            description="高解像度のロゴデータ（aiまたはpng）を提出してください。",
            kind="image",
            is_required=True
        )
        MaterialRequest.create(
            project=proj,
            title="代表挨拶原稿",
            description="Webサイトに掲載する代表挨拶のテキストを入稿してください。",
            kind="text",
            is_required=True
        )
        print("Sample data created (Client: client / client123).")

    print("\nSetup complete. Run 'python app.py' to start the server.")

if __name__ == '__main__':
    setup()
