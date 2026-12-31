import unittest
from modules.update_checks import remaining, reserve


class Preferences(dict):
    def set(self, key, value):
        self[key] = value


class UpdateChecks(unittest.TestCase):
    def test_restarts_and_repeat_clicks(self):
        store = Preferences()
        self.assertEqual(reserve(store, 1000, True), 0)
        self.assertEqual(reserve(store, 1000), 60)
        reopened = Preferences(store)
        self.assertEqual(reserve(reopened, 1059.9), 1)
        self.assertEqual(reserve(reopened, 1060), 0)
        self.assertEqual(reserve(reopened, 1061, True), 86399)
        self.assertEqual(reserve(reopened, 87460, True), 0)

    def test_bad_timestamp_does_not_lock_out_updates(self):
        for last in [None, "bad", 0, 1200]:
            self.assertEqual(remaining(last, 1000), 0)
