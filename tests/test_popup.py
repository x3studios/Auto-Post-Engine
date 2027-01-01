import unittest
from unittest.mock import patch
from modules.browser import BrowserSession


class PopupTests(unittest.TestCase):
    @patch.object(BrowserSession, "_profile_dir", return_value="test-profile")
    @patch("modules.browser.webdriver.Chrome")
    def test_popup_is_limited_to_account_setup(self, chrome, profile):
        chrome.return_value.current_url = "data:,"
        client = BrowserSession()
        for service, host in [("youtube", "accounts.google.com/ServiceLogin?"), ("tiktok", "www.tiktok.com/login")]:
            client.PROFILE = service
            client._launch("chrome", [-700, 40, 560, 720])
            args = chrome.call_args.kwargs["options"].arguments
            self.assertIn("--window-position=-700,40", args)
            self.assertIn("--window-size=560,720", args)
            self.assertTrue(any(a.startswith("--app=https://" + host) for a in args))
            if service == "tiktok":
                self.assertIn("--app=https://www.tiktok.com/login", args)
            chrome.return_value.get.assert_called_with(next(a[6:] for a in args if a.startswith("--app=")))
            self.assertNotIn("--start-maximized", args)
        client._launch("chrome")
        args = chrome.call_args.kwargs["options"].arguments
        self.assertIn("--start-maximized", args)
        self.assertFalse(any(a.startswith("--app=") for a in args))

    def test_tiktok_redirect_verifies_upload_controls(self):
        from modules.uploader import TikTokUploader
        from unittest.mock import Mock
        client=TikTokUploader()
        client.account_popup=True
        driver=client.driver=Mock()
        driver.current_url="https://www.tiktok.com/foryou/"
        driver.window_handles=["popup"]
        driver.get.side_effect=lambda url:setattr(driver,"current_url",url)
        driver.find_elements.return_value=[Mock()]
        self.assertTrue(client.ensure_logged_in())
        driver.get.assert_called_once_with("https://www.tiktok.com/upload")
        self.assertTrue(client.is_logged_in)

    def test_tiktok_login_and_unrelated_pages_are_not_success(self):
        from modules.uploader import TikTokUploader
        from unittest.mock import Mock
        client=TikTokUploader()
        client.account_popup=True
        driver=client.driver=Mock()
        driver.find_elements.return_value=[Mock()]
        for url in ("https://www.tiktok.com/login","https://example.org/upload","https://www.tiktok.com/404"):
            driver.current_url=url
            self.assertFalse(client._on_upload_page())
            client.resume_from_home(client.UPLOAD_URL)
        driver.get.assert_not_called()
        driver.window_handles=[]
        self.assertFalse(client.ensure_logged_in())
