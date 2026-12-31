import unittest
from unittest.mock import patch
from modules.browser import BrowserSession


class PopupTests(unittest.TestCase):
    @patch.object(BrowserSession, "_profile_dir", return_value="test-profile")
    @patch("modules.browser.webdriver.Chrome")
    def test_popup_is_limited_to_account_setup(self, chrome, profile):
        chrome.return_value.current_url = "data:,"
        client = BrowserSession()
        for service, host in [("youtube", "accounts.google.com/ServiceLogin?"), ("tiktok", "www.tiktok.com/login/phone-or-email/email-username?")]:
            client.PROFILE = service
            client._launch("chrome", [-700, 40, 560, 720])
            args = chrome.call_args.kwargs["options"].arguments
            self.assertIn("--window-position=-700,40", args)
            self.assertIn("--window-size=560,720", args)
            self.assertTrue(any(a.startswith("--app=https://" + host) for a in args))
            chrome.return_value.get.assert_called_with(next(a[6:] for a in args if a.startswith("--app=")))
            self.assertNotIn("--start-maximized", args)
        client._launch("chrome")
        args = chrome.call_args.kwargs["options"].arguments
        self.assertIn("--start-maximized", args)
        self.assertFalse(any(a.startswith("--app=") for a in args))
