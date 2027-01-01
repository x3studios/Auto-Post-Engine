"""Shared browser automation helpers.

Sign-in uses a persistent browser profile per site. The user signs in once
in the browser window; the session is remembered. No passwords are stored
by the app.
"""

import os
import time

try:
    import winreg
except ImportError:  # not on Windows
    winreg = None

try:
    from selenium import webdriver
    from selenium.webdriver.common.by import By
    from selenium.webdriver.support.ui import WebDriverWait
    SELENIUM_AVAILABLE = True
except ImportError:
    SELENIUM_AVAILABLE = False

from modules.paths import data_dir
from modules.metadata import clean_text
from selenium.webdriver.common.keys import Keys


BROWSER_NAMES = ("auto", "chrome", "edge", "brave")


def _find_binary(name):
    if os.name != "nt":
        return None
    paths = {
        "chrome": [
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
            os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
        ],
        "edge": [
            r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        ],
        "brave": [
            r"C:\Program Files\BraveSoftware\Brave-Browser\Application\brave.exe",
            r"C:\Program Files (x86)\BraveSoftware\Brave-Browser\Application\brave.exe",
            os.path.expandvars(r"%LOCALAPPDATA%\BraveSoftware\Brave-Browser\Application\brave.exe"),
        ],
    }.get(name, [])
    for p in paths:
        if p and os.path.isfile(p):
            return p
    return None


def _default_browser():
    if winreg is None:
        return None
    try:
        key_path = r"Software\Microsoft\Windows\Shell\Associations\UrlAssociations\https\UserChoice"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path) as key:
            prog_id, _ = winreg.QueryValueEx(key, "ProgId")
        if "Chrome" in prog_id:
            return "chrome"
        if "Brave" in prog_id:
            return "brave"
        if "Edge" in prog_id or "MSEdge" in prog_id:
            return "edge"
    except OSError:
        pass
    return None


class BrowserSession:
    """One Selenium browser with its own persistent profile."""

    PROFILE = "default"

    def __init__(self, browser_type="auto"):
        self.account_popup = False
        self.slot = "default"
        self.driver = None
        self.browser_type = browser_type if browser_type in BROWSER_NAMES else "auto"
        self.cancelled = False
        self.last_error = None

    # ------------------------------------------------------------------ control
    def cancel(self):
        self.cancelled = True

    def reset(self):
        self.cancelled = False
        self.last_error = None
        if self.driver:
            try:
                self.driver.current_window_handle
            except Exception:
                self.close()

    def set_browser_preference(self, browser_type):
        if browser_type in BROWSER_NAMES:
            if self.browser_type != browser_type:
                self.close()
            self.browser_type = browser_type

    def close(self):
        self.account_popup = False
        self.is_logged_in = False
        if self.driver:
            try:
                self.driver.quit()
            except Exception:
                pass
            self.driver = None

    # ------------------------------------------------------------------ startup
    def select_profile(self, slot):
        if slot not in ("default","2","3","4","5"):
            raise ValueError("Invalid account slot")
        if self.slot != slot:
            self.close()
            self.slot = slot

    def _profile_dir(self):
        path = os.path.join(data_dir(), "browser_profiles", self.PROFILE)
        if self.slot != "default":
            path += "-" + self.slot
        os.makedirs(path, exist_ok=True)
        return path

    def _candidates(self):
        ordered = []
        if self.browser_type != "auto":
            ordered.append(self.browser_type)
        default = _default_browser()
        if default and default not in ordered:
            ordered.append(default)
        for name in ("chrome", "edge", "brave"):
            if name not in ordered:
                ordered.append(name)
        return ordered

    def _launch(self, name, popup=None):
        binary = _find_binary(name)
        if name != "chrome" and not binary:
            return None
        opts = webdriver.EdgeOptions() if name == "edge" else webdriver.ChromeOptions()
        if binary:
            opts.binary_location = binary
        opts.add_argument(f"--user-data-dir={self._profile_dir()}")
        if popup is not None:
            x, y, width, height = map(int, popup)
            # Only the provider owns the form and authentication redirects.
            url = {
                "youtube": "https://accounts.google.com/ServiceLogin?service=youtube&continue=https%3A%2F%2Fstudio.youtube.com%2F",
                "tiktok": "https://www.tiktok.com/login",
            }[self.PROFILE]
            opts.add_argument(f"--app={url}")
            opts.add_argument(f"--window-size={width},{height}")
            opts.add_argument(f"--window-position={x},{y}")
        else:
            opts.add_argument("--start-maximized")
        opts.add_argument("--disable-notifications")
        opts.add_argument("--no-first-run")
        opts.add_argument("--no-default-browser-check")
        driver = webdriver.Edge(options=opts) if name == "edge" else webdriver.Chrome(options=opts)
        if popup is not None:
            try:
                if driver.current_url in ("about:blank", "data:,", "chrome://newtab/", "edge://newtab/"):
                    driver.get(url)
            except Exception:
                driver.quit()
                raise
        return driver

    def resume_from_home(self, destination):
        """Some provider flows finish on the home page instead of the requested return URL."""
        if not self.account_popup:
            return
        from urllib.parse import urlsplit
        current = urlsplit(self.driver.current_url)
        hosts = {"youtube": ("www.youtube.com", "youtube.com"),
                 "tiktok": ("www.tiktok.com", "tiktok.com")}
        home = current.path.rstrip("/") in ("", "/foryou")
        if self.PROFILE == "tiktok":
            home = home or current.path.rstrip("/") == "/following"
        if current.scheme == "https" and current.hostname in hosts[self.PROFILE] and home:
            self.account_popup = False
            self.driver.get(destination)

    def start(self, progress_callback=None, *, popup=None):
        """Start a browser. Returns True on success."""
        def report(msg):
            if progress_callback:
                progress_callback(None, msg)

        if self.driver:
            return True
        if not SELENIUM_AVAILABLE:
            self.last_error = "Selenium is not installed."
            report(self.last_error)
            return False

        errors = []
        for name in self._candidates():
            if self.cancelled:
                break
            report(f"Starting {name.title()}...")
            try:
                driver = self._launch(name) if popup is None else self._launch(name, popup)
                if driver:
                    self.account_popup = popup is not None
                    self.driver = driver
                    self.browser_type = name
                    return True
            except Exception as e:
                errors.append(f"{name}: {str(e).splitlines()[0][:120]}")
        self.last_error = (
            "Could not start a browser. Install Chrome, Edge or Brave. "
            + ("Details: " + " | ".join(errors) if errors else "")
        )
        report(self.last_error)
        return False

    # ------------------------------------------------------------------ helpers
    def set_editor(self, editor, expected):
        editor.click()
        editor.send_keys(Keys.CONTROL, "a", Keys.NULL, Keys.BACKSPACE)
        if any(ord(c) > 0xffff for c in expected):
            self.driver.execute_cdp_cmd("Input.insertText", {"text": expected})
        elif expected:
            editor.send_keys(expected)
        self.sleep(0.5)
        return self.editor_matches(editor, expected)

    def editor_matches(self, editor, expected):
        prop = "value" if editor.tag_name in ("textarea", "input") else "innerText"
        return not self.cancelled and clean_text(editor.get_property(prop)) == clean_text(expected)

    def sleep(self, seconds):
        """Sleep in small steps so cancel stops quickly."""
        end = time.time() + seconds
        while time.time() < end and not self.cancelled:
            time.sleep(0.2)

    def wait_for_any(self, selectors, timeout=20, visible=False):
        """Wait until one of the CSS selectors matches. Returns element or None."""
        end = time.time() + timeout
        while time.time() < end and not self.cancelled:
            for selector in selectors:
                try:
                    for el in self.driver.find_elements(By.CSS_SELECTOR, selector):
                        if visible and not el.is_displayed():
                            continue
                        return el
                except Exception:
                    continue
            time.sleep(0.4)
        return None

    def wait_until(self, check, timeout=20, interval=0.5):
        """Wait until check() is true. Returns True/False."""
        end = time.time() + timeout
        while time.time() < end and not self.cancelled:
            try:
                if check():
                    return True
            except Exception:
                pass
            time.sleep(interval)
        return False
