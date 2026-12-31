import unittest
from modules.destinations import destination


class DestinationTests(unittest.TestCase):
    def test_verified_accounts_are_isolated(self):
        accounts = {"youtube · 2 · auto": "verified", "tiktok · default · edge": "verified"}
        self.assertEqual(destination(accounts, "default", "auto"), "none")
        self.assertEqual(destination(accounts, "2", "auto"), "youtube")
        self.assertEqual(destination(accounts, "default", "edge"), "tiktok")
        accounts["youtube · default · edge"] = "verified"
        self.assertEqual(destination(accounts, "default", "edge"), "both")
        del accounts["tiktok · default · edge"]
        self.assertEqual(destination(accounts, "default", "edge"), "youtube")
