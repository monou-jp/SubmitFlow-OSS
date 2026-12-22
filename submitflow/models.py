import datetime
from peewee import *

from submitflow import settings

# 実際のファイルパスは init_database() で設定する（テストで差し替えられるように遅延初期化）
db = SqliteDatabase(None)

STATUSES = ('pending', 'submitted', 'checked', 'needs_revision')
KINDS = ('image', 'text', 'pdf', 'other')
STAFF_ROLES = ('staff_admin', 'staff_member')

class DemoModeError(Exception):
    pass

class BaseModel(Model):
    class Meta:
        database = db

    def save(self, *args, **kwargs):
        # デモモードではログイン試行の記録（レート制限用）以外の保存を禁止する
        if settings.DEMO_MODE and not isinstance(self, LoginAttempt):
            raise DemoModeError("Demo mode: Data modification is not allowed.")
        return super(BaseModel, self).save(*args, **kwargs)

    def delete_instance(self, *args, **kwargs):
        if settings.DEMO_MODE and not isinstance(self, LoginAttempt):
            raise DemoModeError("Demo mode: Data deletion is not allowed.")
        return super(BaseModel, self).delete_instance(*args, **kwargs)

class StaffUser(BaseModel):
    username = CharField(unique=True)
    password_hash = CharField()
    display_name = CharField()
    role = CharField(default='staff_member')  # staff_admin / staff_member
    is_active = BooleanField(default=True)
    created_at = DateTimeField(default=datetime.datetime.now)
    updated_at = DateTimeField(default=datetime.datetime.now)

class ClientOrg(BaseModel):
    name = CharField()
    created_at = DateTimeField(default=datetime.datetime.now)
    updated_at = DateTimeField(default=datetime.datetime.now)

class ClientUser(BaseModel):
    org = ForeignKeyField(ClientOrg, backref='users')
    username = CharField(unique=True)
    password_hash = CharField()
    display_name = CharField()
    is_active = BooleanField(default=True)
    created_at = DateTimeField(default=datetime.datetime.now)
    updated_at = DateTimeField(default=datetime.datetime.now)

class Project(BaseModel):
    org = ForeignKeyField(ClientOrg, backref='projects')
    name = CharField()
    description = TextField(null=True)
    created_at = DateTimeField(default=datetime.datetime.now)
    updated_at = DateTimeField(default=datetime.datetime.now)

class ProjectStaff(BaseModel):
    project = ForeignKeyField(Project, backref='assigned_staffs')
    staff = ForeignKeyField(StaffUser, backref='assigned_projects')
    role = CharField(null=True)

class MaterialRequest(BaseModel):
    project = ForeignKeyField(Project, backref='requests')
    title = CharField()
    description = TextField()
    kind = CharField()  # image/text/pdf/other
    due_date = DateField(null=True)
    is_required = BooleanField(default=True)
    internal_note = TextField(null=True)
    status = CharField(default='pending')  # pending/submitted/checked/needs_revision
    sort_order = IntegerField(default=0)
    desired_format = CharField(null=True) # v0.5
    reference_url = CharField(null=True) # v0.5
    created_at = DateTimeField(default=datetime.datetime.now)
    updated_at = DateTimeField(default=datetime.datetime.now)

class Submission(BaseModel):
    request = ForeignKeyField(MaterialRequest, backref='submissions')
    text_body = TextField(null=True)
    file_path = CharField(null=True)
    orig_filename = CharField(null=True)
    content_type = CharField(null=True)
    file_size = IntegerField(null=True)
    submitted_by_name = CharField()
    submitted_by_user = ForeignKeyField(ClientUser, backref='submissions', null=True) # v0.5
    created_at = DateTimeField(default=datetime.datetime.now)

class SystemSetting(BaseModel): # v0.5
    key = CharField(unique=True)
    value = TextField()

class RevisionComment(BaseModel):
    request = ForeignKeyField(MaterialRequest, backref='revision_comments')
    submission = ForeignKeyField(Submission, backref='revision_comments', null=True)
    comment_text = TextField()
    created_by = CharField()  # staff name
    created_at = DateTimeField(default=datetime.datetime.now)

class ReminderLog(BaseModel):
    request = ForeignKeyField(MaterialRequest, backref='reminder_logs', null=True)
    staff_user = ForeignKeyField(StaffUser, backref='reminder_logs')
    kind = CharField(default='manual')
    message_snapshot = TextField(null=True)
    created_at = DateTimeField(default=datetime.datetime.now)

class LoginAttempt(BaseModel):
    ip_address = CharField(index=True)
    username = CharField(index=True)
    attempt_time = DateTimeField(default=datetime.datetime.now, index=True)
    is_successful = BooleanField(default=False)


ALL_MODELS = [
    StaffUser, ClientOrg, ClientUser, Project, ProjectStaff,
    MaterialRequest, Submission, RevisionComment, ReminderLog,
    SystemSetting, LoginAttempt,
]


def init_database(path=None):
    """DB ファイルのパスを設定する（接続はまだ行わない）。"""
    db.init(path or settings.DB_PATH, pragmas={'foreign_keys': 1})
    return db


def init_db():
    """テーブルを作成する（既存テーブルはそのまま）。管理者ユーザーは作成しない。"""
    if db.database is None:
        init_database()
    settings.ensure_dirs()
    db.create_tables(ALL_MODELS, safe=True)


if __name__ == '__main__':
    init_db()
