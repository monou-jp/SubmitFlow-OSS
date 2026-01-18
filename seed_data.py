import datetime
from models import db, StaffUser, ClientOrg, ClientUser, Project, ProjectStaff, MaterialRequest, Submission, RevisionComment, SystemSetting
from auth import hash_password

def seed():
    print("Starting data seeding...")
    
    # 既存データの削除（デモ用なのでクリーンに）
    # 外部キー制約がある場合は順番に注意
    tables = [Submission, RevisionComment, MaterialRequest, ProjectStaff, Project, ClientUser, ClientOrg, StaffUser, SystemSetting]
    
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
    print("Created staff users.")

    # 2. Client Orgs
    org1 = ClientOrg.create(name="株式会社サンプル")
    org2 = ClientOrg.create(name="デモ・クリエイティブ")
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
    print("Created client users.")

    # 4. Projects
    proj1 = Project.create(
        org=org1,
        name="コーポレートサイトリニューアル",
        description="2026年度のリニューアルプロジェクトです。"
    )
    proj2 = Project.create(
        org=org2,
        name="新製品パンフレット制作",
        description="春の新作ラインナップ用パンフレット。"
    )
    print("Created projects.")

    # 5. Project Staff Assignments
    ProjectStaff.create(project=proj1, staff=admin, role="マネージャー")
    ProjectStaff.create(project=proj1, staff=staff1, role="制作担当")
    ProjectStaff.create(project=proj2, staff=staff1, role="メイン担当")
    print("Assigned staff to projects.")

    # 6. Material Requests
    req1 = MaterialRequest.create(
        project=proj1,
        title="会社ロゴ（AIデータ）",
        description="高解像度のロゴデータをお願いします。背景透過のもので。",
        kind="other",
        due_date=datetime.date.today() + datetime.timedelta(days=7),
        is_required=True,
        status="pending",
        sort_order=1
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
    print("Created submissions.")

    # 8. Revision Comments
    RevisionComment.create(
        request=req3,
        submission=sub3,
        comment_text="もう少し具体的に、今後のビジョンについても触れていただけますでしょうか。",
        created_by="管理者 太郎"
    )
    print("Created revision comments.")

    # 9. System Settings
    SystemSetting.get_or_create(key="site_name", defaults={"value": "SubmitFlow"})
    SystemSetting.get_or_create(key="allow_registration", defaults={"value": "false"})
    print("Set system settings.")

    print("Data seeding completed successfully!")

if __name__ == '__main__':
    seed()
