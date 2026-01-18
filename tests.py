import unittest
import os
import shutil
import datetime
from models import db, StaffUser, ClientOrg, ClientUser, LoginAttempt, init_db
from auth import hash_password, verify_password, check_password_strength, check_csrf
from config import BASE_DIR

class TestSubmitFlow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Use a test database
        cls.test_db_path = os.path.join(BASE_DIR, "data", "test.db")
        if os.path.exists(cls.test_db_path):
            os.remove(cls.test_db_path)
        
        # Patch DB_PATH in models would be cleaner, but we'll just swap the database object
        cls.test_db = cls.test_db = db
        cls.test_db.init(cls.test_db_path)
        init_db()

    def setUp(self):
        # Clear tables
        LoginAttempt.delete().execute()
        ClientUser.delete().execute()
        StaffUser.delete().execute()
        ClientOrg.delete().execute()

    def test_password_hashing(self):
        pwd = "strong_password_123"
        h = hash_password(pwd)
        self.assertTrue(verify_password(pwd, h))
        self.assertFalse(verify_password("wrong_password", h))

    def test_password_strength(self):
        self.assertFalse(check_password_strength("short")[0])
        self.assertFalse(check_password_strength("password12345")[0]) # Blacklisted
        self.assertFalse(check_password_strength("onlylowercase123")[0]) # Missing uppercase
        self.assertTrue(check_password_strength("A_very_long_and_Strong_Password_123")[0])

    def test_auth_lockout(self):
        from auth import is_login_locked, record_login_attempt
        username = "testuser"
        ip = "127.0.0.1"
        
        for _ in range(4):
            record_login_attempt(username, ip, False)
            self.assertFalse(is_login_locked(username, ip))
            
        record_login_attempt(username, ip, False) # 5th fail
        self.assertTrue(is_login_locked(username, ip))
        
        record_login_attempt(username, ip, True) # Success (should not happen if locked, but testing the logic)
        # Even after success, if there are many fails in the window, it might still be locked
        # but record_login_attempt(..., True) doesn't clear fails in this simple impl.
        # That's fine as per requirements.

    def test_staff_role_logic(self):
        admin = StaffUser.create(username="admin", password_hash="h", display_name="A", role="staff_admin")
        member = StaffUser.create(username="member", password_hash="h", display_name="M", role="staff_member")
        
        self.assertEqual(admin.role, "staff_admin")
        self.assertEqual(member.role, "staff_member")

if __name__ == '__main__':
    unittest.main()
