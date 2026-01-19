import datetime
import config
# 一時的にDEMO_MODEをオフにする
config.DEMO_MODE = False

from models import db, StaffUser, ClientOrg, ClientUser, Project, ProjectStaff, MaterialRequest, Submission, RevisionComment, SystemSetting, ReminderLog, LoginAttempt
from auth import hash_password

def seed():
    print("Starting data seeding...")
    
    # 既存データの削除（デモ用なのでクリーンに）
    # 外部キー制約がある場合は順番に注意
    tables = [
        Submission, RevisionComment, MaterialRequest, ProjectStaff, 
        Project, ClientUser, ClientOrg, StaffUser, SystemSetting, 
        ReminderLog, LoginAttempt
    ]
    
    # SQLiteはデフォルトで外部キー制約がオフの場合が多いが、一応テーブルを空にする
    for table in tables:
        table.delete().execute()
    
    print("Cleared existing data.")

    # 1. Staff Users
    admin = StaffUser.create(
        username="admin",
        password_hash=hash_password("admin_pass_1234"),
        display_name="管理者 太郎",
        role="staff_admin"
    )
    staff1 = StaffUser.create(
        username="staff1",
        password_hash=hash_password("staff_pass_1234"),
        display_name="スタッフ 花子",
        role="staff_member"
    )
    staff2 = StaffUser.create(
        username="staff2",
        password_hash=hash_password("staff_pass_1234"),
        display_name="佐藤 次郎",
        role="staff_member"
    )
    print("Created staff users.")

    # 2. Client Orgs
    org1 = ClientOrg.create(name="株式会社サンプル")
    org2 = ClientOrg.create(name="デモ・クリエイティブ")
    org3 = ClientOrg.create(name="テック・ソリューションズ")
    print("Created client organizations.")

    # 3. Client Users
    cuser1 = ClientUser.create(
        org=org1,
        username="user1@example.com",
        password_hash=hash_password("user_pass_1234"),
        display_name="サンプル担当者"
    )
    cuser2 = ClientUser.create(
        org=org2,
        username="user2@example.com",
        password_hash=hash_password("user_pass_1234"),
        display_name="デモ担当者"
    )
    cuser3 = ClientUser.create(
        org=org3,
        username="user3@example.com",
        password_hash=hash_password("user_pass_1234"),
        display_name="IT担当 鈴木"
    )
    print("Created client users.")

    # 4. Projects
    proj1 = Project.create(
        org=org1,
        name="コーポレートサイトリニューアル",
        description="2026年度のリニューアルプロジェクトです。ブランディングの刷新を含みます。"
    )
    proj2 = Project.create(
        org=org2,
        name="新製品パンフレット制作",
        description="春の新作ラインナップ用パンフレット。印刷物とPDF配布用。"
    )
    proj3 = Project.create(
        org=org3,
        name="採用特設サイト構築",
        description="新卒・中途採用向けの特設LPおよびインタビュー記事の掲載。"
    )
    print("Created projects.")

    # 5. Project Staff Assignments
    ProjectStaff.create(project=proj1, staff=admin, role="マネージャー")
    ProjectStaff.create(project=proj1, staff=staff1, role="制作担当")
    ProjectStaff.create(project=proj2, staff=staff1, role="メイン担当")
    ProjectStaff.create(project=proj3, staff=admin, role="ディレクター")
    ProjectStaff.create(project=proj3, staff=staff2, role="制作担当")
    print("Assigned staff to projects.")

    # 6. Material Requests
    # Project 1
    req1 = MaterialRequest.create(
        project=proj1,
        title="会社ロゴ（AIデータ）",
        description="高解像度のロゴデータをお願いします。背景透過のもので。",
        kind="other",
        due_date=datetime.date.today() + datetime.timedelta(days=7),
        is_required=True,
        status="pending",
        sort_order=1,
        desired_format="Adobe Illustrator (.ai)",
        reference_url="https://example.com/brand-guidelines"
    )
    req2 = MaterialRequest.create(
        project=proj1,
        title="トップページ用メインビジュアル写真",
        description="横長（16:9）の写真。3枚程度。",
        kind="image",
        due_date=datetime.date.today() + datetime.timedelta(days=14),
        is_required=True,
        status="submitted",
        sort_order=2
    )
    req3 = MaterialRequest.create(
        project=proj1,
        title="代表挨拶文",
        description="400文字程度でお願いします。",
        kind="text",
        due_date=datetime.date.today() + datetime.timedelta(days=5),
        is_required=True,
        status="needs_revision",
        sort_order=3
    )
    req5 = MaterialRequest.create(
        project=proj1,
        title="会社概要パンフレット",
        description="最新版のPDFデータをお願いします。",
        kind="pdf",
        due_date=datetime.date.today() - datetime.timedelta(days=2),
        is_required=True,
        status="checked",
        sort_order=4
    )

    # Project 2
    req4 = MaterialRequest.create(
        project=proj2,
        title="製品スペック表",
        description="ExcelまたはPDFで送付してください。",
        kind="pdf",
        due_date=datetime.date.today() + datetime.timedelta(days=10),
        is_required=True,
        status="pending",
        sort_order=1
    )

    # Project 3
    req6 = MaterialRequest.create(
        project=proj3,
        title="社員インタビュー動画",
        description="MP4形式。1本あたり3分以内。",
        kind="other",
        due_date=datetime.date.today() + datetime.timedelta(days=20),
        is_required=False,
        status="pending",
        sort_order=1
    )
    req7 = MaterialRequest.create(
        project=proj3,
        title="オフィス風景写真",
        description="エントランス、会議室、執務エリアの3箇所。",
        kind="image",
        due_date=datetime.date.today() + datetime.timedelta(days=3),
        is_required=True,
        status="checked",
        sort_order=2
    )
    print("Created material requests.")

    # 7. Submissions
    sub2 = Submission.create(
        request=req2,
        file_path="uploads/demo_image.jpg",
        orig_filename="office_view.jpg",
        content_type="image/jpeg",
        file_size=1024 * 500,
        submitted_by_name="サンプル担当者",
        submitted_by_user=cuser1
    )
    
    sub3 = Submission.create(
        request=req3,
        text_body="弊社は創業以来、お客様の笑顔を第一に...",
        submitted_by_name="サンプル担当者",
        submitted_by_user=cuser1
    )

    sub5 = Submission.create(
        request=req5,
        file_path="uploads/company_profile.pdf",
        orig_filename="company_profile_2025.pdf",
        content_type="application/pdf",
        file_size=1024 * 1200,
        submitted_by_name="サンプル担当者",
        submitted_by_user=cuser1,
        created_at=datetime.datetime.now() - datetime.timedelta(days=3)
    )

    sub7 = Submission.create(
        request=req7,
        file_path="uploads/office_1.jpg",
        orig_filename="entrance.jpg",
        content_type="image/jpeg",
        file_size=1024 * 800,
        submitted_by_name="鈴木次郎",
        submitted_by_user=cuser3
    )
    print("Created submissions.")

    # 8. Revision Comments
    RevisionComment.create(
        request=req3,
        submission=sub3,
        comment_text="もう少し具体的に、今後のビジョンについても触れていただけますでしょうか。",
        created_by="管理者 太郎"
    )
    print("Created revision comments.")

    # 9. Reminder Logs
    ReminderLog.create(
        request=req1,
        staff_user=admin,
        kind="manual",
        message_snapshot="ロゴデータの送付をお願いします。",
        created_at=datetime.datetime.now() - datetime.timedelta(days=1)
    )
    print("Created reminder logs.")

    # 10. Login Attempts
    LoginAttempt.create(
        ip_address="127.0.0.1",
        username="admin",
        is_successful=True
    )
    LoginAttempt.create(
        ip_address="192.168.1.10",
        username="staff1",
        is_successful=False,
        attempt_time=datetime.datetime.now() - datetime.timedelta(minutes=10)
    )
    print("Created login attempts.")

    # 11. System Settings
    SystemSetting.get_or_create(key="site_name", defaults={"value": "SubmitFlow デモサイト"})
    SystemSetting.get_or_create(key="allow_registration", defaults={"value": "false"})
    SystemSetting.get_or_create(key="contact_email", defaults={"value": "support@example.com"})
    print("Set system settings.")

    print("Data seeding completed successfully!")

if __name__ == '__main__':
    seed()
