import unittest

from app.create_admin import AdminSetupError, demote_admin, make_admin, reset_password
from app.models.user import User
from app.services.auth import verify_password

from tests.db_helpers import make_test_session

STRONG_PASSWORD = "correct-horse-battery-staple"


class CreateAdminTests(unittest.TestCase):
    def setUp(self):
        self.db = make_test_session()

    def tearDown(self):
        self.db.close()

    def _add_user(self, username="alice", role="user"):
        self.db.add(User(username=username, email=f"{username}@example.com", role=role))
        self.db.commit()

    def _role(self, username):
        return self.db.query(User).filter(User.username == username).one().role

    def test_promotes_an_existing_user(self):
        self._add_user()
        self.assertEqual(make_admin(self.db, "alice"), "promoted")
        self.assertEqual(self._role("alice"), "admin")

    def test_existing_admin_is_left_unchanged(self):
        self._add_user(role="admin")
        self.assertEqual(make_admin(self.db, "alice"), "unchanged")

    def test_unknown_user_without_email_is_an_error(self):
        with self.assertRaises(AdminSetupError):
            make_admin(self.db, "nobody")

    def test_creates_a_new_admin_with_a_hashed_password(self):
        outcome = make_admin(self.db, "bob", "bob@example.com", STRONG_PASSWORD, "Bob B.")
        self.assertEqual(outcome, "created")
        bob = self.db.query(User).filter(User.username == "bob").one()
        self.assertEqual(bob.role, "admin")
        self.assertEqual(bob.full_name, "Bob B.")
        self.assertNotEqual(bob.hashed_password, STRONG_PASSWORD)
        self.assertTrue(verify_password(STRONG_PASSWORD, bob.hashed_password))

    def test_new_admin_must_meet_the_registration_password_policy(self):
        with self.assertRaises(AdminSetupError):
            make_admin(self.db, "bob", "bob@example.com", "too-short")
        self.assertEqual(self.db.query(User).count(), 0)

    def test_new_admin_cannot_reuse_an_existing_email(self):
        self._add_user("alice")
        with self.assertRaises(AdminSetupError):
            make_admin(self.db, "bob", "alice@example.com", STRONG_PASSWORD)

    def test_demote_removes_admin_rights(self):
        self._add_user(role="admin")
        self.assertEqual(demote_admin(self.db, "alice"), "demoted")
        self.assertEqual(self._role("alice"), "user")
        self.assertEqual(demote_admin(self.db, "alice"), "unchanged")


    def test_reset_password_sets_a_new_hash_and_makes_admin(self):
        make_admin(self.db, "bob", "bob@example.com", STRONG_PASSWORD)
        demote_admin(self.db, "bob")
        self.assertEqual(reset_password(self.db, "bob", "a-brand-new-password"), "reset")
        bob = self.db.query(User).filter(User.username == "bob").one()
        self.assertEqual(bob.role, "admin")
        self.assertTrue(verify_password("a-brand-new-password", bob.hashed_password))
        self.assertFalse(verify_password(STRONG_PASSWORD, bob.hashed_password))

    def test_reset_password_refuses_unknown_users_and_short_passwords(self):
        with self.assertRaises(AdminSetupError):
            reset_password(self.db, "nobody", "a-brand-new-password")
        make_admin(self.db, "bob", "bob@example.com", STRONG_PASSWORD)
        with self.assertRaises(AdminSetupError):
            reset_password(self.db, "bob", "short")
        bob = self.db.query(User).filter(User.username == "bob").one()
        self.assertTrue(verify_password(STRONG_PASSWORD, bob.hashed_password))  # unchanged

if __name__ == "__main__":
    unittest.main()
