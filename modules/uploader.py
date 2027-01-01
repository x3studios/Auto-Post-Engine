"""TikTok uploader.

Uses a persistent browser profile. The user signs in once in the browser
window; the app never stores a password.
"""

import os
import time

from selenium.webdriver.common.by import By
from selenium.common.exceptions import InvalidSessionIdException, NoSuchWindowException, WebDriverException
from selenium.webdriver.common.keys import Keys

from modules.browser import BrowserSession, SELENIUM_AVAILABLE

CAPTION_SELECTORS = [
    "div[contenteditable='true'][data-text='true']",
    "div.public-DraftEditor-content",
    "[data-e2e*='caption'] [contenteditable='true']",
    "[data-e2e='caption-input']",
]
POST_SELECTORS = [
    "[data-e2e='post-button']",
    "button[data-e2e='post_video_button']",
]


class TikTokUploader(BrowserSession):
    PROFILE = "tiktok"
    UPLOAD_URL = "https://www.tiktok.com/upload"
    LOGIN_TIMEOUT = 240  # seconds to wait for manual sign-in

    def __init__(self, browser_type="auto"):
        super().__init__(browser_type)
        self.is_logged_in = False

    # ------------------------------------------------------------------ login
    def _on_upload_page(self):
        from urllib.parse import urlsplit
        url = urlsplit(self.driver.current_url or "")
        if (url.scheme != "https" or url.hostname not in ("www.tiktok.com", "tiktok.com")
                or url.path.rstrip("/") not in ("/upload", "/creator-center/upload", "/tiktokstudio/upload")):
            return False
        def ready():
            return any(self.driver.find_elements(By.CSS_SELECTOR, selector)
                       for selector in ("input[type='file']", *CAPTION_SELECTORS))
        if ready():
            return True
        for frame in self.driver.find_elements(By.CSS_SELECTOR, "iframe[src*='upload']"):
            src = urlsplit(frame.get_attribute("src") or "")
            if src.scheme != "https" or src.hostname not in ("www.tiktok.com","tiktok.com"):
                continue
            try:
                self.driver.switch_to.frame(frame)
                if ready():
                    return True
            finally:
                self.driver.switch_to.default_content()
        return False

    def ensure_logged_in(self, progress_callback=None):
        """Return True when the upload page is open and the user is signed in."""
        def report(pct, msg):
            if progress_callback:
                progress_callback(pct, msg)

        if self.is_logged_in:
            return True
        try:
            if not self.account_popup:
                self.driver.get(self.UPLOAD_URL)
        except Exception as e:
            self.last_error = f"Could not open TikTok: {str(e).splitlines()[0][:150]}"
            report(0, self.last_error)
            return False


        report(0, "TikTok sign-in needed. Sign in inside the browser window...")
        end = time.time() + self.LOGIN_TIMEOUT
        while time.time() < end and not self.cancelled:
            try:
                handles = self.driver.window_handles
                if not handles:
                    self.last_error = "Sign-in window closed."
                    return False
                self.resume_from_home(self.UPLOAD_URL)
                if self._on_upload_page():
                    self.is_logged_in = True
                    report(0, "TikTok sign-in complete.")
                    return True
            except (InvalidSessionIdException, NoSuchWindowException):
                self.last_error = "Sign-in window closed."
                return False
            except WebDriverException:
                # Navigation can briefly invalidate the current document.
                pass
            time.sleep(1.5)
        if self.cancelled:
            self.last_error = "Cancelled."
        else:
            self.last_error = "TikTok sign-in timed out."
        report(0, self.last_error)
        return False

    # ------------------------------------------------------------------ upload
    def upload_video(self, file_path, caption, progress_callback=None):
        """Upload one video. Returns True when TikTok accepted the post."""
        self.last_error = None

        def report(pct, msg):
            if progress_callback:
                progress_callback(pct, msg)

        if self.cancelled:
            return False
        if not SELENIUM_AVAILABLE:
            self.last_error = "Selenium is not installed."
            report(0, self.last_error)
            return False

        abs_path = os.path.abspath(file_path)
        if not os.path.isfile(abs_path):
            self.last_error = f"File not found: {os.path.basename(file_path)}"
            report(0, self.last_error)
            return False

        if not self.driver and not self.start(progress_callback):
            return False
        if not self.ensure_logged_in(progress_callback):
            return False

        try:
            report(15, "Opening TikTok upload page...")
            self.driver.get(self.UPLOAD_URL)
            if not self.wait_for_any(["input[type='file']"], timeout=25):
                # Try inside iframes
                for iframe in self.driver.find_elements(By.TAG_NAME, "iframe"):
                    try:
                        self.driver.switch_to.frame(iframe)
                        if self.driver.find_elements(By.CSS_SELECTOR, "input[type='file']"):
                            break
                        self.driver.switch_to.default_content()
                    except Exception:
                        self.driver.switch_to.default_content()

            file_input = self.wait_for_any(["input[type='file']"], timeout=15)
            if not file_input:
                self.last_error = "Could not find the TikTok upload field."
                report(0, self.last_error)
                return False

            report(25, "Uploading video to TikTok...")
            try:
                file_input.send_keys(abs_path)
            except Exception:
                # Hidden input: make it visible, then send the file.
                self.driver.execute_script(
                    "arguments[0].style.display='block';"
                    "arguments[0].style.visibility='visible';"
                    "arguments[0].style.opacity='1';",
                    file_input,
                )
                file_input.send_keys(abs_path)

            report(45, "Waiting for TikTok to process the video...")
            editor = self.wait_for_any(CAPTION_SELECTORS, timeout=120, visible=True)
            if not editor:
                self.last_error = "TikTok did not show the caption editor."
                report(0, self.last_error)
                return False

            report(60, "Setting caption...")
            text = (caption or "").strip()
            if not text or len(text) > 2200 or not self.set_editor(editor, text):
                self.last_error = "Caption is empty, too long or does not match. Posting stopped."
                report(0, self.last_error)
                return False
            report(75, "Publishing...")
            button = self.wait_for_any(POST_SELECTORS, timeout=15, visible=True)
            if not button:
                # Fall back to a button whose text is "Post".
                for btn in self.driver.find_elements(By.TAG_NAME, "button"):
                    try:
                        if btn.is_displayed() and btn.text.strip().lower() == "post":
                            button = btn
                            break
                    except Exception:
                        continue
            if not button:
                self.last_error = "Could not find the Post button. Click Post in the browser."
                report(0, self.last_error)
                return False
            try:
                self.driver.execute_script("arguments[0].scrollIntoView(true);", button)
                time.sleep(0.4)
                if not self.editor_matches(editor, text) or not button.is_enabled():
                    self.last_error = "Caption changed or Post is disabled. Posting stopped."
                    return False
                button.click()
            except Exception as e:
                self.last_error = f"Could not click Post: {str(e).splitlines()[0][:120]}"
                report(0, self.last_error)
                return False

            report(90, "Waiting for TikTok to confirm the post...")
            def confirmed():
                return any(el.is_displayed() for el in self.driver.find_elements(
                    By.XPATH, "//*[@data-e2e='upload-success' or normalize-space(.)='Upload another video'"
                    " or normalize-space(.)='Your video has been uploaded']"))
            if not self.wait_until(confirmed, timeout=60):
                self.last_error = "Post unconfirmed. Check TikTok before retrying."
                return False
            self.published_url=""
            try:
                from modules.channels import video_key
                for link in self.driver.find_elements(By.CSS_SELECTOR,"[data-e2e='upload-success'] a[href*='/video/']"):
                    href=link.get_attribute("href") or ""
                    if video_key(href).startswith(("yt:","tt:")):
                        self.published_url=href
                        break
            except Exception:
                pass
            report(100, "Uploaded to TikTok.")
            return True

        except Exception as e:
            self.last_error = f"TikTok upload error: {str(e).splitlines()[0][:150]}"
            report(0, self.last_error)
            return False
