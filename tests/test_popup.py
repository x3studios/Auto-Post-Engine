import unittest
from unittest.mock import patch
from modules.browser import BrowserSession


class PopupTests(unittest.TestCase):
    @patch.object(BrowserSession, "_profile_dir", return_value="test-profile")
    @patch("modules.browser.webdriver.Chrome")
    def test_popup_is_limited_to_account_setup(self, chrome, profile):
        client = BrowserSession()
        for service, host in [("youtube", "studio.youtube.com"), ("tiktok", "www.tiktok.com")]:
            client.PROFILE = service
            client._launch("chrome", [-700, 40, 560, 720])
            args = chrome.call_args.kwargs["options"].arguments
            self.assertIn("--window-position=-700,40", args)
            self.assertIn("--window-size=560,720", args)
            self.assertTrue(any(a.startswith("--app=https://" + host) for a in args))
            self.assertNotIn("--start-maximized", args)
        client._launch("chrome")
        args = chrome.call_args.kwargs["options"].arguments
        self.assertIn("--start-maximized", args)
        self.assertFalse(any(a.startswith("--app=") for a in args))
