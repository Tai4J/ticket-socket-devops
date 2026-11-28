import os
import tempfile
import unittest
from unittest import mock

import authz


class UsersJsonTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.tmp.cleanup()

    def write_users_file(self, text):
        path = os.path.join(self.tmp.name, "users.json")
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        return path

    def test_unknown_user_is_rejected(self):
        with self.assertRaises(PermissionError):
            authz.require_login("mallory")

    def test_none_user_is_rejected(self):
        with self.assertRaises(PermissionError):
            authz.require_login(None)

    def test_roles_are_read_from_users_json(self):
        roles = authz.load_roles()
        self.assertEqual(roles["alice"], "user")
        self.assertEqual(roles["bob"], "admin")

    def test_normal_user_is_not_admin(self):
        with self.assertRaises(PermissionError):
            authz.require_admin("alice")

    def test_missing_file_rejects_everyone(self):
        missing = os.path.join(self.tmp.name, "nope.json")
        with mock.patch.object(authz, "USERS_FILE", missing):
            with self.assertLogs("authz", level="WARNING"):
                with self.assertRaises(PermissionError):
                    authz.require_login("bob")

    def test_malformed_json_rejects_everyone(self):
        bad = self.write_users_file("{ this is not json")
        with mock.patch.object(authz, "USERS_FILE", bad):
            with self.assertLogs("authz", level="WARNING"):
                with self.assertRaises(PermissionError):
                    authz.require_admin("bob")

    def test_wrong_structure_rejects_everyone(self):
        bad = self.write_users_file('{"users": ["alice", "bob"]}')
        with mock.patch.object(authz, "USERS_FILE", bad):
            with self.assertLogs("authz", level="WARNING"):
                self.assertEqual(authz.load_roles(), {})


if __name__ == "__main__":
    unittest.main()
