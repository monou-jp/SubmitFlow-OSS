import datetime
from peewee import *
from config import DB_PATH, DEMO_MODE

db = SqliteDatabase(DB_PATH)

class DemoModeError(Exception):
    pass

class BaseModel(Model):
    class Meta:
        database = db

    def save(self, *args, **kwargs):
        import config
        if config.DEMO_MODE and not isinstance(self, (LoginAttempt, StaffUser)):
            # We allow initial setup or specific tables if needed, 
            # but generally block all saves in demo mode.
            # However, for demo, we might want to allow login attempts logs?
            # We allow LoginAttempt for rate limiting even in demo mode.
            raise DemoModeError("Demo mode: Data modification is not allowed.")
        return super(BaseModel, self).save(*args, **kwargs)

    def delete_instance(self, *args, **kwargs):
        import config
        if config.DEMO_MODE and not isinstance(self, LoginAttempt):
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

def init_db():
    from auth import hash_password
    from config import DEFAULT_ADMIN_USER, DEFAULT_ADMIN_PASSWORD
    db.connect()
    db.create_tables([
        StaffUser, ClientOrg, ClientUser, Project, ProjectStaff, 
        MaterialRequest, Submission, RevisionComment, ReminderLog,
        SystemSetting, LoginAttempt
    ])
    
    # Create default admin if not exists
    if StaffUser.select().count() == 0:
        StaffUser.create(
            username=DEFAULT_ADMIN_USER,
            password_hash=hash_password(DEFAULT_ADMIN_PASSWORD),
            display_name="System Administrator",
            role="staff_admin"
        )
        print(f"Default admin user '{DEFAULT_ADMIN_USER}' created.")

    db.close()

class LoginAttempt(BaseModel):
    ip_address = CharField()
    username = CharField()
    attempt_time = DateTimeField(default=datetime.datetime.now)
    is_successful = BooleanField(default=False)

if __name__ == '__main__':
    init_db()
