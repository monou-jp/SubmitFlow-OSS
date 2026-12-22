import datetime
import unittest

from helpers import AppTestCase

from submitflow import settings
from submitflow.auth import (
    hash_password, verify_password, check_password_strength, needs_rehash, is_login_locked,
    record_login_attempt,
)
from submitflow.web import csv_safe, sanitize_filename, is_safe_url, due_status


class TestPasswords(unittest.TestCase):
    def test_hash_and_verify(self):
        h = hash_password("Str0ngPassword!", iterations=1000)
        self.assertTrue(verify_password("Str0ngPassword!", h))
        self.assertFalse(verify_password("wrong", h))

    def test_salt_is_unique_per_hash(self):
        self.assertNotEqual(hash_password("same", 1000), hash_password("same", 1000))

    def test_invalid_hash_is_rejected(self):
        self.assertFalse(verify_password("x", "100000$dummy$dummy"))
        self.assertFalse(verify_password("x", None))

    def test_legacy_hash_still_verifies_and_needs_rehash(self):
        import hashlib
        salt = b"another-secret-salt"
        key = hashlib.pbkdf2_hmac('sha256', b"OldPassw0rd!!", salt, 100000)
        legacy = f"100000${salt.hex()}${key.hex()}"
        self.assertTrue(verify_password("OldPassw0rd!!", legacy))
        self.assertTrue(needs_rehash(legacy))

    def test_password_strength(self):
        self.assertFalse(check_password_strength("short")[0])
        self.assertFalse(check_password_strength("password12345")[0])
        self.assertFalse(check_password_strength("onlylowercase123")[0])
        self.assertTrue(check_password_strength("A_very_long_and_Strong_Password_123")[0])


class TestHelpers(unittest.TestCase):
    def test_csv_safe(self):
        self.assertEqual(csv_safe("=HYPERLINK(1)"), "'=HYPERLINK(1)")
        self.assertEqual(csv_safe("@SUM"), "'@SUM")
        self.assertEqual(csv_safe("normal"), "normal")
        self.assertEqual(csv_safe(10), 10)

    def test_sanitize_filename(self):
        self.assertEqual(sanitize_filename("../../etc/passwd"), "_.._etc_passwd")
        self.assertEqual(sanitize_filename("a\r\nb.txt"), "ab.txt")
        self.assertEqual(sanitize_filename('a:b*c?.txt'), "a_b_c_.txt")
        self.assertEqual(sanitize_filename(""), "unnamed")

    def test_is_safe_url(self):
        self.assertTrue(is_safe_url("https://example.com/a"))
        self.assertFalse(is_safe_url("javascript:alert(1)"))
        self.assertFalse(is_safe_url("//evil.example.com"))

    def test_due_status(self):
        today = datetime.date.today()
        self.assertEqual(due_status(today - datetime.timedelta(days=1), 'pending'), 'overdue')
        self.assertEqual(due_status(today + datetime.timedelta(days=1), 'pending'), 'near')
        self.assertIsNone(due_status(today - datetime.timedelta(days=1), 'checked'))


class TestLockout(AppTestCase):
    def test_lockout_after_limit(self):
        for _ in range(settings.LOGIN_LIMIT_ATTEMPTS - 1):
            record_login_attempt("testuser", "10.0.0.1", False)
            self.assertFalse(is_login_locked("testuser", "10.0.0.1"))
        record_login_attempt("testuser", "10.0.0.1", False)
        self.assertTrue(is_login_locked("testuser", "10.0.0.1"))
        # 別IPでも同じユーザー名ならロック
        self.assertTrue(is_login_locked("testuser", "10.0.0.2"))


if __name__ == '__main__':
    unittest.main()
