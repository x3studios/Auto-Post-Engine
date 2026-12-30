"""YouTube uploader (YouTube Studio).

Uses a persistent browser profile. The user signs in to Google once in the
browser window; the app never stores a password.
"""

import os
import time

from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys

from modules.browser import BrowserSession, SELENIUM_AVAILABLE

TITLE_SELECTORS = [
    "ytcp-textarea#title-textarea #textbox",
    "#title-textarea #textbox",
    "#title-textarea div[contenteditable='true']",
    "#textbox",
]
DESCRIPTION_SELECTORS = [
    "ytcp-textarea#description-textarea #textbox",
    "#description-textarea #textbox",
    "#description-textarea div[contenteditable='true']",
]
NEXT_SELECTORS = [
    "#next-button",
    "ytcp-button#next-button button",
]
DONE_SELECTORS = [
    "#done-button",
    "ytcp-button#done-button button",
]
VISIBILITY_SELECTORS = {
    "public": [
        "tp-yt-paper-radio-button[name='PUBLIC']",
        "tp-yt-paper-radio-button[name='PUBLIC'] #radioLabel",
    ],
    "unlisted": [
        "tp-yt-paper-radio-button[name='UNLISTED']",
        "tp-yt-paper-radio-button[name='UNLISTED'] #radioLabel",
    ],
    "private": [
        "tp-yt-paper-radio-button[name='PRIVATE']",
        "tp-yt-paper-radio-button[name='PRIVATE'] #radioLabel",
    ],
}


class YouTubeUploader(BrowserSession):
    PROFILE = "youtube"
    STUDIO_URL = "https://studio.youtube.com"
    UPLOAD_URL = "https://www.youtube.com/upload"
    LOGIN_TIMEOUT = 300

    def __init__(self, browser_type="auto", visibility="public"):
        super().__init__(browser_type)
        self.visibility = visibility if visibility in VISIBILITY_SELECTORS else "public"
        self.is_logged_in = False

    # ------------------------------------------------------------------ helpers
    def _click(self, element):
        try:
            self.driver.execute_script("arguments[0].scrollIntoView({block:'center'});", element)
        except Exception:
            pass
        time.sleep(0.25)
        try:
            element.click()
        except Exception:
            self.driver.execute_script("arguments[0].click();", element)

    def _signed_in(self):
        url = self.driver.current_url or ""
        if "accounts.google.com" in url or "ServiceLogin" in url:
            return False
        return "studio.youtube.com" in url

    # ------------------------------------------------------------------ login
    def ensure_logged_in(self, progress_callback=None):
        def report(msg):
            if progress_callback:
                progress_callback(0, msg)

        if self.is_logged_in:
            return True
        try:
            self.driver.get(self.STUDIO_URL)
        except Exception as e:
            self.last_error = f"Could not open YouTube Studio: {str(e).splitlines()[0][:150]}"
            report(self.last_error)
            return False

        self.sleep(3)
        if self._signed_in():
            self.is_logged_in = True
            return True

        report("YouTube sign-in needed. Sign in with Google inside the browser window...")
        end = time.time() + self.LOGIN_TIMEOUT
        while time.time() < end and not self.cancelled:
            try:
                if self._signed_in():
                    self.is_logged_in = True
                    report("YouTube sign-in complete.")
                    return True
            except Exception:
                pass
            time.sleep(1.5)
        if self.cancelled:
            self.last_error = "Cancelled."
        else:
            self.last_error = "YouTube sign-in timed out."
        report(self.last_error)
        return False

    # ------------------------------------------------------------------ upload
    def upload_video(self, file_path, title, description="", progress_callback=None):
        """Upload one video to YouTube. Returns True on success."""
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
            report(10, "Opening YouTube upload page...")
            self.driver.get(self.UPLOAD_URL)
            time.sleep(2)

            report(15, "Selecting the video file...")
            file_input = self.wait_for_any(["input[type='file']"], timeout=30)
            if not file_input:
                self.driver.get(self.STUDIO_URL)
                self.sleep(3)
                file_input = self.wait_for_any(["input[type='file']"], timeout=15)
            if not file_input:
                self.last_error = "Could not find the YouTube upload field."
                report(0, self.last_error)
                return False
            file_input.send_keys(abs_path)

            report(30, "Waiting for YouTube upload dialog...")
            title_box = self.wait_for_any(TITLE_SELECTORS, timeout=90, visible=True)
            if not title_box:
                self.last_error = "YouTube did not show the video details form."
                report(0, self.last_error)
                return False

            report(45, "Setting title and description...")
            clean_title = (title or "Untitled").strip()[:100]
            try:
                self._click(title_box)
                time.sleep(0.3)
                title_box.send_keys(Keys.CONTROL, "a")
                title_box.send_keys(Keys.DELETE)
                title_box.send_keys(clean_title)
            except Exception:
                # Contenteditable fallback via JS
                self.driver.execute_script(
                    "arguments[0].innerText = arguments[1];"
                    "arguments[0].dispatchEvent(new Event('input', {bubbles:true}));",
                    title_box,
                    clean_title,
                )

            if description:
                desc_box = self.wait_for_any(DESCRIPTION_SELECTORS, timeout=8, visible=True)
                if desc_box:
                    try:
                        self._click(desc_box)
                        time.sleep(0.3)
                        desc_box.send_keys(description.strip()[:4900])
                    except Exception:
                        pass

            # Step through the wizard: details -> video elements -> checks -> visibility
            report(60, "Reviewing YouTube options...")
            for _ in range(4):
                if self.cancelled:
                    self.last_error = "Cancelled."
                    return False
                radio = self.wait_for_any(
                    VISIBILITY_SELECTORS[self.visibility], timeout=4, visible=True
                )
                if radio:
                    break
                nxt = self.wait_for_any(NEXT_SELECTORS, timeout=8, visible=True)
                if not nxt:
                    break
                self._click(nxt)
                time.sleep(1.2)

            report(75, "Choosing visibility...")
            # Made for kids (if the question is shown, choose "not made for kids")
            kids = self.wait_for_any(
                ["tp-yt-paper-radio-button[name='VIDEO_MADE_FOR_KIDS_NOT_MFK']"],
                timeout=2, visible=True,
            )
            if kids:
                self._click(kids)

            radio = self.wait_for_any(
                VISIBILITY_SELECTORS[self.visibility], timeout=10, visible=True
            )
            if radio:
                self._click(radio)
                time.sleep(0.6)

            report(85, "Saving and publishing...")
            done = self.wait_for_any(DONE_SELECTORS, timeout=15, visible=True)
            if not done:
                self.last_error = "Could not find the YouTube Done button."
                report(0, self.last_error)
                return False
            self._click(done)

            report(95, "Waiting for YouTube to finish publishing...")
            end = time.time() + 90
            while time.time() < end and not self.cancelled:
                try:
                    dialog = self.driver.find_elements(By.CSS_SELECTOR, "ytcp-uploads-dialog")
                    if not dialog or not dialog[0].is_displayed():
                        break
                    text = dialog[0].text.lower()
                    if "published" in text or "checks complete" in text or "processing" in text:
                        # Give YouTube a moment, then accept close.
                        time.sleep(4)
                        break
                except Exception:
                    pass
                time.sleep(1.5)

            if self.cancelled:
                self.last_error = "Cancelled."
                return False
            report(100, "Uploaded to YouTube.")
            return True

        except Exception as e:
            self.last_error = f"YouTube upload error: {str(e).splitlines()[0][:150]}"
            report(0, self.last_error)
            return False
