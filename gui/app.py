"""Auto Post Engine - Windows desktop app.

Download videos from YouTube, split them into parts and upload them to
YouTube and/or TikTok. Passwords are never stored: uploads use a browser
window where you sign in once.
"""

import datetime
import glob
import json
import logging
import os
import sys
import tempfile
import threading
import time
import ctypes

from PySide6.QtCore import (
    Qt, Signal, QPropertyAnimation, QEasingCurve, Property, QSize, QTimer, QUrl,
    QPointF
)
from PySide6.QtGui import (
    QPainter, QColor, QPen, QIcon, QFont, QPalette, QDesktopServices, QPixmap
)
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QPushButton, QLineEdit, QFrame, QPlainTextEdit, QScrollArea,
    QListWidget, QMessageBox, QComboBox, QProgressBar, QStackedWidget,
    QButtonGroup, QAbstractItemView, QDialog
)

from modules.paths import app_dir, data_dir, find_binary
from modules.downloader import VideoDownloader
from modules.processor import VideoProcessor
from modules.uploader import TikTokUploader
from modules.youtube_uploader import YouTubeUploader
from modules.database import HistoryManager
from modules.state_manager import StateManager
from modules import updater

APP_NAME = "Auto Post Engine"


def _read_version():
    for base in (app_dir(), getattr(sys, "_MEIPASS", "")):
        if not base:
            continue
        path = os.path.join(base, "VERSION")
        if os.path.isfile(path):
            try:
                with open(path, "r", encoding="utf-8") as f:
                    v = f.read().strip()
                if v:
                    return v
            except OSError:
                pass
    return "0.0.6"


APP_VERSION = _read_version()


# ══════════════════════════════════════════════════════════════════════════════
# LOGGING
# ══════════════════════════════════════════════════════════════════════════════

def setup_logging():
    log_dir = os.path.join(data_dir(), "logs")
    os.makedirs(log_dir, exist_ok=True)
    # Delete logs older than 14 days
    cutoff = time.time() - 14 * 24 * 3600
    for f in glob.glob(os.path.join(log_dir, "*.txt")):
        try:
            if os.path.getmtime(f) < cutoff:
                os.remove(f)
        except OSError:
            pass
    log_file = os.path.join(log_dir, f"session_{datetime.date.today().isoformat()}.txt")
    logging.basicConfig(
        filename=log_file, level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(message)s",
    )
    return log_dir


# ══════════════════════════════════════════════════════════════════════════════
# THEME
# ══════════════════════════════════════════════════════════════════════════════

ACCENT = "#0078D4"
ACCENT_HOVER = "#1A86D8"
ACCENT_PRESSED = "#0067B8"
TEXT_PRIMARY = "#FFFFFF"
TEXT_SECONDARY = "rgba(255,255,255,0.78)"
TEXT_TERTIARY = "rgba(255,255,255,0.55)"
SUCCESS = "#6CCB5F"
CRITICAL = "#FF99A4"
BG_SOLID = "#202020"
BG_SIDEBAR = "#1B1B1B"
BG_CARD = "rgba(255,255,255,0.05)"
BG_INPUT = "rgba(255,255,255,0.06)"


def get_stylesheet():
    css = """
    * {
        font-family: 'Segoe UI Variable', 'Segoe UI', sans-serif;
        font-size: 14px;
    }
    QMainWindow, QDialog, QWidget#root {
        background: $BG;
    }
    QWidget { color: #FFFFFF; }
    QFrame#sidebar {
        background: $SIDEBAR;
        border-right: 1px solid rgba(255,255,255,0.07);
    }
    QScrollArea, QScrollArea > QWidget > QWidget {
        background: transparent;
        border: none;
    }
    QScrollBar:vertical { background: transparent; width: 12px; margin: 2px; }
    QScrollBar::handle:vertical {
        background: rgba(255,255,255,0.18); border-radius: 4px; min-height: 28px;
    }
    QScrollBar::handle:vertical:hover { background: rgba(255,255,255,0.30); }
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
    QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: none; }

    QLabel { background: transparent; color: #FFFFFF; }
    QLabel#pageTitle { font-size: 28px; font-weight: 600; }
    QLabel#pageSubtitle { font-size: 13px; color: $TEXT2; }
    QLabel#cardTitle { font-size: 15px; font-weight: 600; }
    QLabel#caption { font-size: 12px; color: $TEXT2; }
    QLabel#captionDim { font-size: 12px; color: $TEXT3; }
    QLabel#brand { font-size: 16px; font-weight: 600; }
    QLabel#statusText { font-size: 12px; color: $TEXT2; }

    QFrame#card {
        background: $CARD;
        border: 1px solid rgba(255,255,255,0.07);
        border-radius: 8px;
    }
    QLineEdit {
        background: $INPUT;
        border: 1px solid rgba(255,255,255,0.09);
        border-bottom: 1px solid rgba(255,255,255,0.45);
        border-radius: 4px;
        padding: 6px 10px;
        color: #FFFFFF;
        selection-background-color: $ACCENT;
        min-height: 20px;
    }
    QLineEdit:hover { background: rgba(255,255,255,0.09); }
    QLineEdit:focus {
        background: rgba(20,20,20,0.75);
        border-bottom: 2px solid $ACCENT;
        padding-bottom: 5px;
    }
    QLineEdit:disabled { color: rgba(255,255,255,0.35); }

    QComboBox {
        background: $INPUT;
        border: 1px solid rgba(255,255,255,0.09);
        border-bottom: 1px solid rgba(255,255,255,0.45);
        border-radius: 4px;
        padding: 5px 10px;
        color: #FFFFFF;
        min-height: 22px;
        min-width: 120px;
    }
    QComboBox:hover { background: rgba(255,255,255,0.09); }
    QComboBox::drop-down { border: none; width: 28px; }
    QComboBox::down-arrow { image: none; width: 0; height: 0; }
    QComboBox:disabled { color: rgba(255,255,255,0.35); }
    QComboBox QAbstractItemView {
        background: #2B2B2B;
        border: 1px solid rgba(255,255,255,0.12);
        outline: none;
        selection-background-color: rgba(255,255,255,0.10);
        color: #FFFFFF;
        padding: 4px;
    }

    QPushButton {
        background: rgba(255,255,255,0.06);
        border: 1px solid rgba(255,255,255,0.08);
        border-bottom: 1px solid rgba(255,255,255,0.35);
        border-radius: 4px;
        color: #FFFFFF;
        padding: 0 14px;
        min-height: 32px;
    }
    QPushButton:hover { background: rgba(255,255,255,0.11); }
    QPushButton:pressed { background: rgba(255,255,255,0.04); color: $TEXT2; }
    QPushButton:disabled {
        background: rgba(255,255,255,0.03);
        border: 1px solid transparent;
        color: rgba(255,255,255,0.33);
    }
    QPushButton#accent {
        background: $ACCENT;
        border: 1px solid rgba(0,0,0,0.14);
        border-bottom: 1px solid rgba(0,0,0,0.4);
        color: #000000;
        font-weight: 600;
    }
    QPushButton#accent:hover { background: $ACCENT_HOVER; }
    QPushButton#accent:pressed { background: $ACCENT_PRESSED; }
    QPushButton#accent:disabled {
        background: rgba(255,255,255,0.05);
        color: rgba(255,255,255,0.33);
    }
    QPushButton#danger {
        background: $CRITICAL;
        border: none;
        color: #000000;
        font-weight: 600;
    }
    QPushButton#danger:hover { background: #FFB3BA; }
    QPushButton#danger:pressed { background: #FF8A94; }
    QPushButton#nav {
        text-align: left;
        background: transparent;
        border: none;
        border-radius: 6px;
        padding: 0 14px;
        min-height: 38px;
        color: $TEXT2;
    }
    QPushButton#nav:hover { background: rgba(255,255,255,0.06); color: #FFFFFF; }
    QPushButton#nav:checked {
        background: rgba(255,255,255,0.10);
        color: #FFFFFF;
        font-weight: 600;
    }

    QListWidget {
        background: $INPUT;
        border: 1px solid rgba(255,255,255,0.07);
        border-radius: 4px;
        padding: 4px;
        outline: none;
        color: #FFFFFF;
    }
    QListWidget::item { padding: 6px 8px; border-radius: 3px; }
    QListWidget::item:hover { background: rgba(255,255,255,0.06); }
    QListWidget::item:selected { background: $ACCENT; color: #000000; }

    QPlainTextEdit {
        background: rgba(0,0,0,0.25);
        border: 1px solid rgba(255,255,255,0.07);
        border-radius: 4px;
        padding: 8px;
        color: #FFFFFF;
        font-family: 'Cascadia Mono', 'Consolas', 'Segoe UI', monospace;
        font-size: 12px;
        selection-background-color: $ACCENT;
    }

    QProgressBar {
        background: rgba(255,255,255,0.08);
        border: none;
        border-radius: 3px;
        max-height: 6px;
        min-height: 6px;
        text-align: center;
    }
    QProgressBar::chunk { background: $ACCENT; border-radius: 3px; }

    QMessageBox { background: #252525; }
    QToolTip {
        background: #2B2B2B;
        color: #FFFFFF;
        border: 1px solid rgba(255,255,255,0.12);
        padding: 4px;
    }
    """
    return (css.replace("$BG", BG_SOLID)
               .replace("$SIDEBAR", BG_SIDEBAR)
               .replace("$CARD", BG_CARD)
               .replace("$INPUT", BG_INPUT)
               .replace("$ACCENT_HOVER", ACCENT_HOVER)
               .replace("$ACCENT_PRESSED", ACCENT_PRESSED)
               .replace("$ACCENT", ACCENT)
               .replace("$CRITICAL", CRITICAL)
               .replace("$TEXT2", TEXT_SECONDARY)
               .replace("$TEXT3", TEXT_TERTIARY))


# ══════════════════════════════════════════════════════════════════════════════
# SMALL WIDGETS
# ══════════════════════════════════════════════════════════════════════════════

class ToggleSwitch(QWidget):
    """Windows 11 style toggle switch."""

    toggled = Signal(bool)

    def __init__(self, checked=False, parent=None):
        super().__init__(parent)
        self._checked = bool(checked)
        self._hover = False
        self._thumb_x = 30.0 if checked else 10.0
        self._fill = 1.0 if checked else 0.0
        self.setFixedSize(40, 20)
        self.setCursor(Qt.PointingHandCursor)

        self._pos_anim = QPropertyAnimation(self, b"thumbX", self)
        self._pos_anim.setDuration(150)
        self._pos_anim.setEasingCurve(QEasingCurve.OutCubic)
        self._fill_anim = QPropertyAnimation(self, b"fill", self)
        self._fill_anim.setDuration(150)
        self._fill_anim.setEasingCurve(QEasingCurve.OutCubic)

    def _get_thumb_x(self):
        return self._thumb_x

    def _set_thumb_x(self, v):
        self._thumb_x = v
        self.update()

    thumbX = Property(float, _get_thumb_x, _set_thumb_x)

    def _get_fill(self):
        return self._fill

    def _set_fill(self, v):
        self._fill = v
        self.update()

    fill = Property(float, _get_fill, _set_fill)

    def isChecked(self):
        return self._checked

    def setChecked(self, checked, animate=True):
        checked = bool(checked)
        if self._checked == checked:
            return
        self._checked = checked
        if animate and self.isVisible():
            self._pos_anim.stop()
            self._fill_anim.stop()
            self._pos_anim.setStartValue(self._thumb_x)
            self._pos_anim.setEndValue(30.0 if checked else 10.0)
            self._fill_anim.setStartValue(self._fill)
            self._fill_anim.setEndValue(1.0 if checked else 0.0)
            self._pos_anim.start()
            self._fill_anim.start()
        else:
            self._thumb_x = 30.0 if checked else 10.0
            self._fill = 1.0 if checked else 0.0
            self.update()
        self.toggled.emit(checked)

    def enterEvent(self, event):
        self._hover = True
        self.update()

    def leaveEvent(self, event):
        self._hover = False
        self.update()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self.rect().contains(event.position().toPoint()):
            self.setChecked(not self._checked)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()

        if self._fill > 0.01:
            color = QColor(ACCENT_HOVER if self._hover else ACCENT)
            color.setAlphaF(max(0.0, min(1.0, self._fill)))
            p.setPen(Qt.NoPen)
            p.setBrush(color)
            p.drawRoundedRect(0, 0, w, h, h / 2, h / 2)
        if self._fill < 0.99:
            alpha = int(255 * (0.55 if not self._hover else 0.8) * (1.0 - self._fill))
            p.setPen(QPen(QColor(255, 255, 255, alpha), 1.2))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(1, 1, w - 2, h - 2, (h - 2) / 2, (h - 2) / 2)

        thumb_size = 14 if self._hover else 12
        thumb_color = QColor("#000000") if self._fill > 0.5 else QColor("#FFFFFF")
        p.setPen(Qt.NoPen)
        p.setBrush(thumb_color)
        p.drawRoundedRect(
            int(self._thumb_x - thumb_size / 2),
            int((h - thumb_size) / 2),
            thumb_size, thumb_size,
            thumb_size / 2, thumb_size / 2,
        )


def make_card(title):
    frame = QFrame()
    frame.setObjectName("card")
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(18, 14, 18, 16)
    layout.setSpacing(10)
    if title:
        label = QLabel(title)
        label.setObjectName("cardTitle")
        layout.addWidget(label)
    return frame, layout


def make_row(label, description, control):
    row = QWidget()
    layout = QHBoxLayout(row)
    layout.setContentsMargins(0, 4, 0, 4)
    layout.setSpacing(16)

    text_col = QVBoxLayout()
    text_col.setSpacing(1)
    name = QLabel(label)
    name.setStyleSheet("font-size: 14px;")
    name.setWordWrap(True)
    text_col.addWidget(name)
    if description:
        desc = QLabel(description)
        desc.setObjectName("captionDim")
        desc.setWordWrap(True)
        text_col.addWidget(desc)
    layout.addLayout(text_col, 1)
    layout.addWidget(control)
    return row


class StyledComboBox(QComboBox):
    """Combo box with a painted chevron so the arrow is always visible."""

    def paintEvent(self, event):
        super().paintEvent(event)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        x = self.width() - 17.0
        y = self.height() / 2.0
        enabled = self.isEnabled()
        pen = QPen(QColor(255, 255, 255, 210 if enabled else 90), 1.6)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        p.setPen(pen)
        p.drawLine(QPointF(x - 4.0, y - 2.0), QPointF(x, y + 2.0))
        p.drawLine(QPointF(x, y + 2.0), QPointF(x + 4.0, y - 2.0))


def make_combo(options, current=None):
    """options: list of (label, value)."""
    combo = StyledComboBox()
    combo.setMinimumWidth(170)
    for label, value in options:
        combo.addItem(label, value)
    combo.setCursor(Qt.PointingHandCursor)
    if current is not None:
        set_combo_value(combo, current)
    return combo


def set_combo_value(combo, value):
    for i in range(combo.count()):
        if str(combo.itemData(i)) == str(value):
            combo.setCurrentIndex(i)
            return True
    return False


def get_combo_value(combo):
    return combo.currentData()


# ══════════════════════════════════════════════════════════════════════════════
# MAIN WINDOW
# ══════════════════════════════════════════════════════════════════════════════

PLATFORM_OPTIONS = [
    ("YouTube", "youtube"),
    ("TikTok", "tiktok"),
    ("YouTube + TikTok", "both"),
    ("Process only (no upload)", "none"),
]
BROWSER_OPTIONS = [
    ("Automatic", "auto"),
    ("Google Chrome", "chrome"),
    ("Microsoft Edge", "edge"),
    ("Brave", "brave"),
]
VISIBILITY_OPTIONS = [
    ("Public", "public"),
    ("Unlisted", "unlisted"),
    ("Private", "private"),
]


class UpdateDialog(QDialog):
    """Shows an available update and installs it."""

    progress_signal = Signal(int, int)
    done_signal = Signal(str)
    error_signal = Signal(str)

    def __init__(self, info, parent=None):
        super().__init__(parent)
        self.info = info
        self._cancelled = False
        self._dest = None
        self._action = "page"
        self.setWindowTitle("Update Auto Post Engine")
        self.setModal(True)
        self.setMinimumWidth(500)
        self.setWindowFlag(Qt.WindowContextHelpButtonHint, False)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 20)
        layout.setSpacing(12)

        title = QLabel("Update available")
        title.setObjectName("pageTitle")
        layout.addWidget(title)

        info_label = QLabel(
            f"Version {info['version']} is available. You have version {APP_VERSION}."
        )
        info_label.setObjectName("pageSubtitle")
        info_label.setWordWrap(True)
        layout.addWidget(info_label)

        notes = QPlainTextEdit()
        notes.setReadOnly(True)
        notes.setPlainText((info.get("notes") or "A new version is ready to install.")[:4000])
        notes.setFixedHeight(170)
        layout.addWidget(notes)

        self.status = QLabel("")
        self.status.setObjectName("caption")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)

        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.setTextVisible(False)
        self.progress.setVisible(False)
        layout.addWidget(self.progress)

        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        buttons.addStretch()
        self.later_btn = QPushButton("Later")
        self.later_btn.clicked.connect(self.reject)
        buttons.addWidget(self.later_btn)
        self.action_btn = QPushButton()
        self.action_btn.setObjectName("accent")
        self.action_btn.setMinimumWidth(180)
        self.action_btn.clicked.connect(self._start)
        buttons.addWidget(self.action_btn)
        layout.addLayout(buttons)

        self._choose_action()

        self.progress_signal.connect(self._on_progress)
        self.done_signal.connect(self._on_done)
        self.error_signal.connect(self._on_error)

    def _choose_action(self):
        if updater.is_installed() and self.info.get("setup_url"):
            self._action = "install"
            self.action_btn.setText("Download and install")
        elif updater.is_portable() and (self.info.get("portable_url") or self.info.get("setup_url")):
            self._action = "portable"
            self.action_btn.setText("Download update")
        else:
            self._action = "page"
            self.action_btn.setText("Open download page")
            self.status.setText("Automatic install works in the installed Windows app.")

    def _start(self):
        if self._action == "page":
            QDesktopServices.openUrl(QUrl(self.info.get("page_url") or updater.RELEASES_URL))
            self.accept()
            return
        if self._action == "install":
            url = self.info.get("setup_url")
            dest = updater.temp_installer_path(self.info["version"])
        else:
            url = self.info.get("portable_url") or self.info.get("setup_url")
            dest = updater.downloads_path(
                f"AutoPostEngine-{self.info['version']}-portable-win64.zip"
            )
        if not url:
            self._on_error("This update has no download file.")
            return
        self._dest = dest
        self.action_btn.setEnabled(False)
        self.later_btn.setText("Cancel")
        self.progress.setVisible(True)
        self.progress.setValue(0)
        self.status.setText("Downloading update...")
        self._cancelled = False
        threading.Thread(target=self._download_worker, args=(url, dest), daemon=True).start()

    def _download_worker(self, url, dest):
        try:
            updater.download_update(
                url, dest,
                progress_callback=lambda done, total: self.progress_signal.emit(done, total),
                cancel_check=lambda: self._cancelled,
            )
            self.done_signal.emit(dest)
        except Exception as e:
            self.error_signal.emit(str(e))

    def _on_progress(self, done, total):
        mb_done = done / (1024 * 1024)
        if total > 0:
            self.progress.setValue(max(0, min(100, int(done / total * 100))))
            self.status.setText(
                f"Downloading update... {mb_done:.1f} of {total / (1024 * 1024):.1f} MB"
            )
        else:
            self.status.setText(f"Downloading update... {mb_done:.1f} MB")

    def _on_done(self, path):
        if self._action == "install":
            self.progress.setValue(100)
            self.status.setText("Installing update. The app will restart by itself...")
            relaunch = sys.executable if updater.is_installed() else None
            if updater.launch_installer(path, relaunch):
                self.later_btn.setEnabled(False)
                self.action_btn.setEnabled(False)
                QTimer.singleShot(300, self._quit_for_update)
            else:
                self._on_error(
                    "Could not start the installer. Open this file yourself:\n" + path
                )
            return

        self.status.setText(f"Update saved to:\n{path}")
        self.action_btn.setEnabled(True)
        self.action_btn.setText("Open folder")
        try:
            self.action_btn.clicked.disconnect()
        except Exception:
            pass
        self.action_btn.clicked.connect(
            lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(path)))
        )
        QMessageBox.information(
            self, "Update downloaded",
            "The new version is saved. Close this app, then replace your app files "
            "with the files in the ZIP.\n\n" + path,
        )

    def _quit_for_update(self):
        parent = self.parent()
        if parent is not None:
            try:
                parent.close()
            except Exception:
                pass
        app = QApplication.instance()
        if app is not None:
            app.quit()

    def _on_error(self, message):
        self.status.setText(message)
        self.action_btn.setEnabled(True)
        self.later_btn.setText("Close")

    def reject(self):
        self._cancelled = True
        super().reject()


class MainWindow(QMainWindow):
    log_signal = Signal(str, str)     # message, level
    status_signal = Signal(str, int)  # text, percent (-1 = no change)
    batch_done = Signal()
    update_checked = Signal(object)

    def __init__(self):
        super().__init__()
        self.running = False
        self.paused = False
        self._config_dirty = False
        self._update_checking = False
        self._notified_update = None

        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("x3studios.AutoPostEngine")
        except Exception:
            pass

        self.base_dir = data_dir()
        os.makedirs(os.path.join(self.base_dir, "downloads"), exist_ok=True)
        os.makedirs(os.path.join(self.base_dir, "processed"), exist_ok=True)
        self.config_path = os.path.join(self.base_dir, "config.json")

        self.setWindowTitle(APP_NAME)
        self.setMinimumSize(940, 640)
        self.resize(1120, 780)

        for candidate in (
            os.path.join(app_dir(), "icon.png"),
            os.path.join(os.path.dirname(__file__), "..", "icon.png"),
            os.path.join(os.path.dirname(__file__), "assets", "icon.png"),
        ):
            if os.path.isfile(candidate):
                self.setWindowIcon(QIcon(candidate))
                break

        # Backend modules
        self.downloader = VideoDownloader()
        self.processor = VideoProcessor()
        self.tiktok = TikTokUploader()
        self.youtube = YouTubeUploader()
        self.db = HistoryManager()
        self.state = StateManager()

        self.setStyleSheet(get_stylesheet())
        self._build_ui()

        self.log_signal.connect(self._on_log, Qt.QueuedConnection)
        self.status_signal.connect(self._on_status, Qt.QueuedConnection)
        self.batch_done.connect(self._on_batch_done, Qt.QueuedConnection)
        self.update_checked.connect(self._on_update_checked, Qt.QueuedConnection)

        self._load_config()
        self._navigate(0)
        QTimer.singleShot(150, self._check_recovery)
        QTimer.singleShot(1800, self._auto_check_updates)

    # ------------------------------------------------------------------ UI
    def _build_ui(self):
        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        root_layout = QHBoxLayout(root)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        # Sidebar
        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(228)
        side_layout = QVBoxLayout(sidebar)
        side_layout.setContentsMargins(12, 18, 12, 14)
        side_layout.setSpacing(4)

        brand_row = QHBoxLayout()
        brand_row.setContentsMargins(6, 0, 0, 0)
        brand_row.setSpacing(8)
        logo_label = QLabel()
        logo_path = os.path.join(app_dir(), "icon.png")
        if not os.path.isfile(logo_path):
            logo_path = os.path.join(os.path.dirname(__file__), "..", "icon.png")
        if os.path.isfile(logo_path):
            pixmap = QPixmap(logo_path)
            if not pixmap.isNull():
                logo_label.setPixmap(pixmap.scaled(
                    26, 26, Qt.KeepAspectRatio, Qt.SmoothTransformation))
                logo_label.setFixedSize(26, 26)
                brand_row.addWidget(logo_label)
        brand = QLabel(APP_NAME)
        brand.setObjectName("brand")
        brand.setWordWrap(True)
        brand_row.addWidget(brand, 1)
        side_layout.addLayout(brand_row)
        version = QLabel(f"Version {APP_VERSION}")
        version.setObjectName("captionDim")
        version.setStyleSheet("padding: 4px 8px 12px 8px;")
        side_layout.addWidget(version)
        side_layout.addSpacing(6)

        self._nav_group = QButtonGroup(self)
        self._nav_group.setExclusive(True)
        self._nav_buttons = []
        for index, text in enumerate(("Home", "History", "Settings")):
            btn = QPushButton(text)
            btn.setObjectName("nav")
            btn.setCheckable(True)
            btn.setCursor(Qt.PointingHandCursor)
            btn.clicked.connect(lambda checked=False, i=index: self._navigate(i))
            self._nav_group.addButton(btn)
            self._nav_buttons.append(btn)
            side_layout.addWidget(btn)

        side_layout.addStretch()

        self.side_status = QLabel("Ready")
        self.side_status.setObjectName("captionDim")
        self.side_status.setWordWrap(True)
        self.side_status.setStyleSheet("padding: 8px;")
        side_layout.addWidget(self.side_status)

        root_layout.addWidget(sidebar)

        self.stack = QStackedWidget()
        self.stack.addWidget(self._build_home_page())
        self.stack.addWidget(self._build_history_page())
        self.stack.addWidget(self._build_settings_page())
        root_layout.addWidget(self.stack, 1)

    def _page(self):
        page = QWidget()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(30, 22, 30, 24)
        layout.setSpacing(14)
        scroll.setWidget(content)
        outer = QVBoxLayout(page)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)
        return page, layout

    def _build_home_page(self):
        page, layout = self._page()

        title = QLabel("Home")
        title.setObjectName("pageTitle")
        layout.addWidget(title)
        subtitle = QLabel("Download YouTube videos, split them into parts, then upload to YouTube or TikTok.")
        subtitle.setObjectName("pageSubtitle")
        subtitle.setWordWrap(True)
        layout.addWidget(subtitle)

        # 1. Links
        links_card, links_layout = make_card("1 · Add YouTube links")
        add_row = QHBoxLayout()
        add_row.setSpacing(8)
        self.url_input = QLineEdit()
        self.url_input.setPlaceholderText("Paste a YouTube link and press Enter")
        self.url_input.returnPressed.connect(self._add_to_queue)
        add_row.addWidget(self.url_input, 1)
        self.add_btn = QPushButton("Add")
        self.add_btn.setObjectName("accent")
        self.add_btn.clicked.connect(self._add_to_queue)
        add_row.addWidget(self.add_btn)
        links_layout.addLayout(add_row)

        self.queue_list = QListWidget()
        self.queue_list.setFixedHeight(112)
        self.queue_list.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.queue_list.setDragDropMode(QAbstractItemView.InternalMove)
        self.queue_list.itemSelectionChanged.connect(self._update_queue_buttons)
        links_layout.addWidget(self.queue_list)

        queue_btns = QHBoxLayout()
        queue_btns.setSpacing(8)
        self.remove_btn = QPushButton("Remove selected")
        self.remove_btn.clicked.connect(self._remove_selected)
        self.remove_btn.setEnabled(False)
        queue_btns.addWidget(self.remove_btn)
        self.clear_btn = QPushButton("Clear queue")
        self.clear_btn.clicked.connect(self._clear_queue)
        queue_btns.addWidget(self.clear_btn)
        self.queue_count = QLabel("0 links")
        self.queue_count.setObjectName("caption")
        queue_btns.addStretch()
        queue_btns.addWidget(self.queue_count)
        links_layout.addLayout(queue_btns)
        layout.addWidget(links_card)

        # 2. Options
        options_card, options_layout = make_card("2 · Choose what to do")
        self.platform_combo = make_combo(PLATFORM_OPTIONS, "youtube")
        options_layout.addWidget(make_row(
            "Upload to", "Where finished parts are posted", self.platform_combo))

        self.duration_combo = make_combo(
            [(f"{s} seconds", s) for s in (30, 45, 60, 90, 120, 180, 240, 300)], "60")
        options_layout.addWidget(make_row(
            "Part length", "Each part becomes one video", self.duration_combo))

        self.crop_toggle = ToggleSwitch(True)
        options_layout.addWidget(make_row(
            "Fit 9:16 vertical", "Add black bars to fit TikTok and Shorts", self.crop_toggle))

        self.speed_toggle = ToggleSwitch(False)
        options_layout.addWidget(make_row(
            "1.25x speed", "Shorten the video a little", self.speed_toggle))

        self.throttle_combo = make_combo(
            [(f"{m} minutes", m) for m in (0, 5, 10, 15, 30, 60, 120)], "0")
        options_layout.addWidget(make_row(
            "Gap between jobs", "Wait time before the next video starts", self.throttle_combo))

        self.autodel_toggle = ToggleSwitch(False)
        options_layout.addWidget(make_row(
            "Delete files after upload", "Remove downloaded and processed files when done",
            self.autodel_toggle))
        layout.addWidget(options_card)

        # 3. Details
        details_card, details_layout = make_card("3 · Video details (optional)")
        self.title_input = QLineEdit()
        self.title_input.setPlaceholderText("Keep the original YouTube title")
        details_layout.addWidget(make_row("Title", None, self.title_input))

        self.tags_input = QLineEdit()
        self.tags_input.setPlaceholderText("#shorts #fyp")
        details_layout.addWidget(make_row(
            "Hashtags", "Used as YouTube description and TikTok caption", self.tags_input))

        self.visibility_combo = make_combo(VISIBILITY_OPTIONS, "public")
        details_layout.addWidget(make_row(
            "YouTube visibility", None, self.visibility_combo))
        layout.addWidget(details_card)

        # Actions
        actions = QHBoxLayout()
        actions.setSpacing(8)
        self.start_btn = QPushButton("Start")
        self.start_btn.setObjectName("accent")
        self.start_btn.setMinimumHeight(40)
        self.start_btn.setCursor(Qt.PointingHandCursor)
        self.start_btn.clicked.connect(self._start_batch)
        actions.addWidget(self.start_btn, 3)

        self.pause_btn = QPushButton("Pause")
        self.pause_btn.setMinimumHeight(40)
        self.pause_btn.setCursor(Qt.PointingHandCursor)
        self.pause_btn.clicked.connect(self._toggle_pause)
        self.pause_btn.setVisible(False)
        actions.addWidget(self.pause_btn, 1)

        self.stop_btn = QPushButton("Stop")
        self.stop_btn.setObjectName("danger")
        self.stop_btn.setMinimumHeight(40)
        self.stop_btn.setCursor(Qt.PointingHandCursor)
        self.stop_btn.clicked.connect(self._stop)
        self.stop_btn.setVisible(False)
        actions.addWidget(self.stop_btn, 1)
        layout.addLayout(actions)

        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.setTextVisible(False)
        layout.addWidget(self.progress)
        self.status_text = QLabel("Ready. Add a link to begin.")
        self.status_text.setObjectName("statusText")
        layout.addWidget(self.status_text)

        # Log
        log_card, log_layout = make_card("Activity")
        self.log_output = QPlainTextEdit()
        self.log_output.setReadOnly(True)
        self.log_output.setFixedHeight(180)
        self.log_output.setMaximumBlockCount(800)
        log_layout.addWidget(self.log_output)
        layout.addWidget(log_card)

        layout.addStretch()
        return page

    def _build_history_page(self):
        page, layout = self._page()
        title = QLabel("History")
        title.setObjectName("pageTitle")
        layout.addWidget(title)
        subtitle = QLabel("Videos that this app processed or posted.")
        subtitle.setObjectName("pageSubtitle")
        subtitle.setWordWrap(True)
        layout.addWidget(subtitle)

        btns = QHBoxLayout()
        btns.setSpacing(8)
        refresh = QPushButton("Refresh")
        refresh.clicked.connect(self._refresh_history)
        btns.addWidget(refresh)
        export = QPushButton("Export to TXT")
        export.clicked.connect(self._export_history)
        btns.addWidget(export)
        self.clear_history_btn = QPushButton("Clear history")
        self.clear_history_btn.clicked.connect(self._clear_history)
        btns.addWidget(self.clear_history_btn)
        btns.addStretch()
        layout.addLayout(btns)

        self.history_output = QPlainTextEdit()
        self.history_output.setReadOnly(True)
        layout.addWidget(self.history_output, 1)
        return page

    def _build_settings_page(self):
        page, layout = self._page()
        title = QLabel("Settings")
        title.setObjectName("pageTitle")
        layout.addWidget(title)

        about_card, about_layout = make_card("About")
        about = QLabel(
            f"{APP_NAME}  ·  Version {APP_VERSION}\n"
            "Downloads from YouTube, splits into parts, and uploads to YouTube or TikTok."
        )
        about.setWordWrap(True)
        about_layout.addWidget(about)
        layout.addWidget(about_card)

        updates_card, updates_layout = make_card("Updates")
        self.update_status = QLabel(f"Installed version: {APP_VERSION}")
        self.update_status.setObjectName("caption")
        self.update_status.setWordWrap(True)
        updates_layout.addWidget(self.update_status)
        self.auto_update_toggle = ToggleSwitch(True)
        self.auto_update_toggle.toggled.connect(lambda _checked: self._save_config())
        updates_layout.addWidget(make_row(
            "Check automatically",
            "Look for a new version when the app starts",
            self.auto_update_toggle))
        update_row = QHBoxLayout()
        self.update_btn = QPushButton("Check for updates")
        self.update_btn.setCursor(Qt.PointingHandCursor)
        self.update_btn.clicked.connect(lambda: self._check_updates(True))
        update_row.addWidget(self.update_btn)
        update_row.addStretch()
        updates_layout.addLayout(update_row)
        layout.addWidget(updates_card)

        browser_card, browser_layout = make_card("Browser")
        self.browser_combo = make_combo(BROWSER_OPTIONS, "auto")
        self.browser_combo.currentIndexChanged.connect(self._on_browser_changed)
        browser_layout.addWidget(make_row(
            "Browser for uploads", "Used for YouTube Studio and TikTok", self.browser_combo))
        hint = QLabel(
            "A browser window opens when you start an upload that needs a sign-in. "
            "Sign in once there; the app remembers the session and never stores your password."
        )
        hint.setObjectName("caption")
        hint.setWordWrap(True)
        browser_layout.addWidget(hint)
        layout.addWidget(browser_card)

        storage_card, storage_layout = make_card("Storage")
        path_label = QLabel(self.base_dir)
        path_label.setObjectName("caption")
        path_label.setWordWrap(True)
        storage_layout.addWidget(path_label)
        open_btn = QPushButton("Open data folder")
        open_btn.clicked.connect(self._open_data_folder)
        storage_layout.addWidget(open_btn)
        layout.addWidget(storage_card)

        tools_card, tools_layout = make_card("Video tools")
        ffmpeg = find_binary("ffmpeg")
        ffprobe = find_binary("ffprobe")
        ok = bool(ffmpeg and ffprobe)
        status = QLabel(
            "FFmpeg is ready." if ok else
            "FFmpeg was not found. Reinstall the app or add FFmpeg to PATH."
        )
        status.setStyleSheet(f"color: {SUCCESS if ok else CRITICAL};")
        status.setWordWrap(True)
        tools_layout.addWidget(status)
        layout.addWidget(tools_card)

        layout.addStretch()
        return page

    # ------------------------------------------------------------------ nav
    def _navigate(self, index):
        if index < 0 or index >= self.stack.count():
            return
        self.stack.setCurrentIndex(index)
        page = self.stack.currentWidget()
        if page is not None:
            page.update()
            self.stack.update()
        for i, btn in enumerate(self._nav_buttons):
            btn.setChecked(i == index)
        if index == 1:
            self._refresh_history()

    # ------------------------------------------------------------------ logging
    def _log(self, message, level="info"):
        self.log_signal.emit(message, level)

    def _on_log(self, message, level):
        logging.info(message)
        stamp = datetime.datetime.now().strftime("%H:%M:%S")
        self.log_output.appendPlainText(f"[{stamp}] {message}")

    def _on_status(self, text, percent):
        if text:
            self.status_text.setText(text)
            self.side_status.setText(text[:60])
        if percent is not None and percent >= 0:
            self.progress.setValue(max(0, min(100, int(percent))))

    # ------------------------------------------------------------------ queue
    def _update_queue_buttons(self):
        count = self.queue_list.count()
        self.queue_count.setText(f"{count} link" + ("" if count == 1 else "s"))
        self.remove_btn.setEnabled(bool(self.queue_list.selectedItems()) and not self.running)

    def _add_to_queue(self):
        raw = self.url_input.text().strip()
        if not raw:
            return
        added = 0
        for line in raw.split():
            url = line.strip()
            if not (url.startswith("http://") or url.startswith("https://")):
                QMessageBox.warning(self, "Invalid link", f"This is not a valid link:\n{url}")
                continue
            if self.db.check_exists(url):
                reply = QMessageBox.question(
                    self, "Already in history",
                    "This link is already in your history. Add it again?",
                    QMessageBox.Yes | QMessageBox.No,
                )
                if reply != QMessageBox.Yes:
                    continue
            self.queue_list.addItem(url)
            added += 1
        if added:
            self.url_input.clear()
            self._update_queue_buttons()
            self.status_text.setText(f"Added {added} link(s). Press Start to begin.")

    def _remove_selected(self):
        for item in self.queue_list.selectedItems():
            self.queue_list.takeItem(self.queue_list.row(item))
        self._update_queue_buttons()

    def _clear_queue(self):
        if self.running:
            return
        self.queue_list.clear()
        self._update_queue_buttons()

    # ------------------------------------------------------------------ history
    def _refresh_history(self):
        rows = self.db.get_all_history()
        if not rows:
            self.history_output.setPlainText("No history yet. Finished jobs appear here.")
            return
        lines = [f"{'Date':<20} | {'Platform':<8} | {'Status':<10} | Title", "-" * 88]
        for url, title, date, _account, status, _path, platform in rows:
            lines.append(
                f"{(date or ''):<20} | {(platform or '-'):<8} | {(status or ''):<10} | "
                f"{title or url}"
            )
        self.history_output.setPlainText("\n".join(lines))

    def _export_history(self):
        path = os.path.join(self.base_dir, "history_export.txt")
        if self.db.export_to_txt(path):
            self._log(f"History exported to {path}")
            QMessageBox.information(self, "Export complete", f"History saved to:\n{path}")
        else:
            QMessageBox.warning(self, "Export failed", "Could not save the history file.")

    def _clear_history(self):
        reply = QMessageBox.question(
            self, "Clear history",
            "Remove all entries from history? This cannot be undone.",
            QMessageBox.Yes | QMessageBox.No,
        )
        if reply == QMessageBox.Yes:
            self.db.clear_history()
            self._refresh_history()
            self._log("History cleared.")

    def _open_data_folder(self):
        QDesktopServices.openUrl(QUrl.fromLocalFile(self.base_dir))

    # ------------------------------------------------------------------ config
    def _on_browser_changed(self, _index=None):
        browser = get_combo_value(self.browser_combo) or "auto"
        self.tiktok.set_browser_preference(browser)
        self.youtube.set_browser_preference(browser)
        self._save_config()

    def _save_config(self):
        data = {
            "title": self.title_input.text(),
            "tags": self.tags_input.text(),
            "dur": get_combo_value(self.duration_combo),
            "crop": self.crop_toggle.isChecked(),
            "speed": self.speed_toggle.isChecked(),
            "platform": get_combo_value(self.platform_combo),
            "throttle": get_combo_value(self.throttle_combo),
            "autodel": self.autodel_toggle.isChecked(),
            "visibility": get_combo_value(self.visibility_combo),
            "browser": get_combo_value(self.browser_combo),
            "auto_update": self.auto_update_toggle.isChecked(),
        }
        try:
            directory = os.path.dirname(self.config_path) or "."
            os.makedirs(directory, exist_ok=True)
            fd, tmp_path = tempfile.mkstemp(dir=directory, suffix=".tmp")
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=4)
            os.replace(tmp_path, self.config_path)
        except Exception as e:
            logging.warning(f"Could not save config: {e}")

    def _load_config(self):
        if not os.path.isfile(self.config_path):
            return
        try:
            with open(self.config_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, dict):
                return
            if "title" in data:
                self.title_input.setText(str(data["title"]))
            if "tags" in data:
                self.tags_input.setText(str(data["tags"]))
            if "dur" in data:
                set_combo_value(self.duration_combo, data["dur"])
            if "crop" in data:
                self.crop_toggle.setChecked(bool(data["crop"]), animate=False)
            if "speed" in data:
                self.speed_toggle.setChecked(bool(data["speed"]), animate=False)
            if "platform" in data:
                set_combo_value(self.platform_combo, data["platform"])
            if "throttle" in data:
                set_combo_value(self.throttle_combo, data["throttle"])
            if "autodel" in data:
                self.autodel_toggle.setChecked(bool(data["autodel"]), animate=False)
            if "visibility" in data:
                set_combo_value(self.visibility_combo, data["visibility"])
            browser = str(data.get("browser", "auto")).strip().lower()
            if browser in ("auto", "chrome", "edge", "brave"):
                set_combo_value(self.browser_combo, browser)
                self.tiktok.set_browser_preference(browser)
                self.youtube.set_browser_preference(browser)
            if "auto_update" in data:
                self.auto_update_toggle.setChecked(bool(data["auto_update"]), animate=False)
        except Exception as e:
            logging.warning(f"Could not load config: {e}")

    # ------------------------------------------------------------------ updates
    def _auto_check_updates(self):
        if self.auto_update_toggle.isChecked() and not self.running:
            self._check_updates(manual=False)

    def _check_updates(self, manual=True):
        if self._update_checking:
            return
        self._update_checking = True
        self._update_manual = bool(manual)
        if manual:
            self.update_status.setText("Checking for updates...")
            self.update_btn.setEnabled(False)
        threading.Thread(target=self._update_worker, daemon=True).start()

    def _update_worker(self):
        try:
            result = updater.check_for_update(APP_VERSION)
        except Exception as e:
            result = e
        self.update_checked.emit(result)

    def _on_update_checked(self, result):
        self._update_checking = False
        self.update_btn.setEnabled(True)
        manual = self._update_manual
        if isinstance(result, Exception):
            logging.info(f"Update check failed: {result}")
            if manual:
                self.update_status.setText(str(result))
                QMessageBox.warning(self, "Update check failed", str(result))
            return
        if result is None:
            self.update_status.setText(f"You have the latest version ({APP_VERSION}).")
            if manual:
                QMessageBox.information(
                    self, "No updates", f"You have the latest version ({APP_VERSION})."
                )
            return
        self.update_status.setText(f"Version {result['version']} is available.")
        if not manual and self._notified_update == result["version"]:
            return
        self._notified_update = result["version"]
        UpdateDialog(result, self).exec()

    # ------------------------------------------------------------------ recovery
    def _check_recovery(self):
        state = self.state.load_state()
        if not state:
            return
        queue = state.get("queue") or []
        if not (state.get("active") and queue):
            self.state.clear_state()
            return
        reply = QMessageBox.question(
            self, "Restore queue",
            f"A previous session stopped early. Restore {len(queue)} link(s) to the queue?",
            QMessageBox.Yes | QMessageBox.No,
        )
        if reply == QMessageBox.Yes:
            for url in queue:
                self.queue_list.addItem(str(url))
            self._update_queue_buttons()
            self._log("Previous queue restored.")
        else:
            self.state.clear_state()

    # ------------------------------------------------------------------ run
    def _start_batch(self):
        if self.running:
            return
        queue = [self.queue_list.item(i).text() for i in range(self.queue_list.count())]
        if not queue:
            QMessageBox.information(self, "Queue is empty", "Add at least one YouTube link first.")
            return

        platform = get_combo_value(self.platform_combo) or "youtube"
        if platform in ("youtube", "both", "tiktok") and not self.tiktok.driver:
            pass  # browsers start on demand

        self.running = True
        self.paused = False
        self.downloader.reset()
        self.processor.reset()
        self.tiktok.reset()
        self.youtube.reset()
        self.youtube.visibility = get_combo_value(self.visibility_combo) or "public"

        self._save_config()

        self.start_btn.setVisible(False)
        self.pause_btn.setVisible(True)
        self.pause_btn.setText("Pause")
        self.stop_btn.setVisible(True)
        self.add_btn.setEnabled(False)
        self.remove_btn.setEnabled(False)
        self.clear_btn.setEnabled(False)
        self.progress.setValue(0)

        config = {
            "queue": queue,
            "dur": int(get_combo_value(self.duration_combo) or 60),
            "crop": self.crop_toggle.isChecked(),
            "speed": self.speed_toggle.isChecked(),
            "platform": platform,
            "title": self.title_input.text().strip(),
            "tags": self.tags_input.text().strip(),
            "throttle": int(get_combo_value(self.throttle_combo) or 0),
            "autodel": self.autodel_toggle.isChecked(),
            "visibility": get_combo_value(self.visibility_combo) or "public",
        }
        self._log(f"Batch started: {len(queue)} link(s).")
        threading.Thread(target=self._batch_work, args=(config,), daemon=True).start()

    def _toggle_pause(self):
        if not self.running:
            return
        self.paused = not self.paused
        if self.paused:
            self.pause_btn.setText("Resume")
            self._log("Paused. The current step will finish first.")
        else:
            self.pause_btn.setText("Pause")
            self._log("Resumed.")

    def _stop(self):
        if not self.running:
            return
        self.running = False
        self.paused = False
        self.downloader.cancel()
        self.processor.cancel()
        self.tiktok.cancel()
        self.youtube.cancel()
        self._log("Stopping...")

    def _wait_if_paused(self):
        while self.paused and self.running:
            self.status_signal.emit("Paused", -1)
            time.sleep(0.3)

    def _batch_work(self, config):
        queue = config["queue"]
        platform = config["platform"]
        targets = []
        if platform in ("youtube", "both"):
            targets.append("youtube")
        if platform in ("tiktok", "both"):
            targets.append("tiktok")

        completed = False
        try:
            for i, url in enumerate(queue):
                if not self.running:
                    break
                self._wait_if_paused()
                if not self.running:
                    break

                if self.db.check_exists(url) and targets:
                    self._log(f"Skipping (already posted): {url}", "muted")
                    continue

                self.state.save_state(queue, i, "starting")
                self.status_signal.emit("", 0)
                self._log(f"Job {i+1} of {len(queue)}: {url}")

                # ---------------- download (0-30%)
                self.state.save_state(queue, i, "download")
                self._log("Downloading...")
                stage_msg = {"text": "Starting download..."}

                def download_progress(pct, msg, stage_msg=stage_msg):
                    if msg:
                        stage_msg["text"] = msg
                    mapped = int((pct or 0) * 0.30)
                    self.status_signal.emit(stage_msg["text"], mapped)

                self.downloader.reset()
                filepath = self.downloader.download_video(url, progress_callback=download_progress)
                if not filepath or not os.path.isfile(filepath):
                    if not self.running:
                        break
                    self._log(self.downloader.last_error or "Download failed.", "error")
                    self.status_signal.emit("Download failed.", -1)
                    continue
                video_title = config["title"] or self.downloader.last_title or "Untitled"
                self._log(f"Downloaded: {os.path.basename(filepath)}")

                self._wait_if_paused()
                if not self.running:
                    break

                # ---------------- process (30-70%)
                self.state.save_state(queue, i, "process")
                self._log("Processing video into parts...")

                def process_progress(pct, msg):
                    if msg:
                        self.status_signal.emit(msg, -1 if pct is None else 30 + int(pct * 0.40))

                parts = self.processor.segment_video(
                    filepath, config["dur"], config["crop"], config["speed"],
                    progress_callback=process_progress,
                )
                if not parts:
                    if not self.running:
                        break
                    self._log(self.processor.last_error or "Processing failed.", "error")
                    self.status_signal.emit("Processing failed.", -1)
                    continue
                self._log(f"Ready: {len(parts)} part(s).")

                # ---------------- upload (70-100%)
                failed = 0
                if targets:
                    total_ops = len(parts) * len(targets)
                    op_index = 0
                    for j, part in enumerate(parts):
                        for target in targets:
                            if not self.running:
                                break
                            self._wait_if_paused()
                            if not self.running:
                                break

                            part_label = f"Part {j+1}/{len(parts)}" if len(parts) > 1 else "Video"
                            part_title = f"{video_title} ({part_label})" if len(parts) > 1 else video_title
                            self.state.save_state(queue, i, f"upload-{target}")
                            self._log(f"Uploading {part_label} to {target.title()}...")

                            def upload_progress(pct, msg, op_index=op_index):
                                if msg:
                                    self.status_signal.emit(msg, -1)
                                mapped = 70 + int((op_index + (pct or 0) / 100.0) / total_ops * 30)
                                self.status_signal.emit("", mapped)

                            if target == "youtube":
                                ok = self.youtube.upload_video(
                                    part, part_title, config["tags"],
                                    progress_callback=upload_progress,
                                )
                                uploader = self.youtube
                            else:
                                caption = f"{part_title} {config['tags']}".strip()
                                ok = self.tiktok.upload_video(
                                    part, caption, progress_callback=upload_progress,
                                )
                                uploader = self.tiktok

                            if not self.running:
                                break
                            if ok:
                                self._log(f"Uploaded {part_label} to {target.title()}.", "success")
                            else:
                                failed += 1
                                self._log(
                                    f"{target.title()} upload failed: {uploader.last_error or 'unknown error'}",
                                    "error",
                                )
                            op_index += 1

                if not self.running:
                    break

                if targets:
                    status = "Posted" if failed == 0 else "Failed"
                    platform_label = platform if platform != "none" else ""
                else:
                    status = "Processed"
                    platform_label = ""

                if failed == 0:
                    self.db.add_entry(url, video_title, "", status=status, platform=platform_label)
                    self.status_signal.emit("", 100)
                    self._log(f"Job {i+1} finished: {status}.", "success")
                else:
                    self._log(f"Job {i+1} finished with {failed} failed upload(s).", "error")
                    self.status_signal.emit("Some uploads failed. See the log.", -1)

                if config["autodel"]:
                    for part in parts:
                        self.processor._safe_remove(part)
                    if os.path.isfile(filepath):
                        self.processor._safe_remove(filepath)

                # throttle
                if config["throttle"] > 0 and i < len(queue) - 1 and self.running:
                    mins = config["throttle"]
                    self._log(f"Waiting {mins} minute(s) before the next job...")
                    end = time.time() + mins * 60
                    while time.time() < end and self.running:
                        self._wait_if_paused()
                        remaining = int(end - time.time())
                        self.status_signal.emit(f"Next job in {remaining // 60}m {remaining % 60:02d}s", -1)
                        time.sleep(0.5)

            completed = self.running
        except Exception as e:
            logging.exception("Batch crashed")
            self._log(f"Unexpected error: {e}", "error")
        finally:
            self.running = False
            self.paused = False
            if completed:
                self.state.clear_state()
            self.batch_done.emit()

    def _on_batch_done(self):
        self.start_btn.setVisible(True)
        self.pause_btn.setVisible(False)
        self.stop_btn.setVisible(False)
        self.add_btn.setEnabled(True)
        self.clear_btn.setEnabled(True)
        self._update_queue_buttons()
        self.pause_btn.setText("Pause")
        if self.progress.value() >= 100:
            self.status_signal.emit("Finished.", 100)
        else:
            self.status_signal.emit("Stopped. Ready for a new batch.", -1)

    # ------------------------------------------------------------------ exit
    def closeEvent(self, event):
        self.running = False
        self.paused = False
        self.downloader.cancel()
        self.processor.cancel()
        self.tiktok.cancel()
        self.youtube.cancel()
        self._save_config()
        try:
            self.tiktok.close()
            self.youtube.close()
        except Exception:
            pass
        super().closeEvent(event)


def main():
    setup_logging()
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(APP_VERSION)

    palette = QPalette()
    palette.setColor(QPalette.Window, QColor(32, 32, 32))
    palette.setColor(QPalette.WindowText, QColor(255, 255, 255))
    palette.setColor(QPalette.Base, QColor(25, 25, 25))
    palette.setColor(QPalette.AlternateBase, QColor(40, 40, 40))
    palette.setColor(QPalette.ToolTipBase, QColor(43, 43, 43))
    palette.setColor(QPalette.ToolTipText, QColor(255, 255, 255))
    palette.setColor(QPalette.Text, QColor(255, 255, 255))
    palette.setColor(QPalette.Button, QColor(45, 45, 45))
    palette.setColor(QPalette.ButtonText, QColor(255, 255, 255))
    palette.setColor(QPalette.BrightText, QColor(255, 0, 0))
    palette.setColor(QPalette.Link, QColor(0, 120, 212))
    palette.setColor(QPalette.Highlight, QColor(0, 120, 212))
    palette.setColor(QPalette.HighlightedText, QColor(0, 0, 0))
    palette.setColor(QPalette.PlaceholderText, QColor(160, 160, 160))
    app.setPalette(palette)

    window = MainWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
