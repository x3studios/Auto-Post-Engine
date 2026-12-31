"""Auto Post Engine - Windows desktop app.

Download videos from YouTube, split them into parts and upload them to
YouTube and/or TikTok. Passwords are never stored: uploads use a browser
window where you sign in once.
"""

import datetime
import shutil
import hashlib
from pathlib import Path
from gui.shell import Desktop, button, label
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
    QPointF, QPoint, QRectF, QParallelAnimationGroup
)
from PySide6.QtGui import (
    QPainter, QColor, QPen, QIcon, QFont, QPalette, QDesktopServices, QPixmap
)
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QPushButton, QLineEdit, QFrame, QPlainTextEdit, QScrollArea,
    QListWidget, QMessageBox, QComboBox, QProgressBar, QStackedWidget,
    QButtonGroup, QAbstractItemView, QDialog, QGraphicsOpacityEffect,
    QSizePolicy
)

from modules.paths import app_dir, data_dir, find_binary
from modules.downloader import VideoDownloader
from modules.processor import VideoProcessor
from modules.uploader import TikTokUploader
from modules.youtube_uploader import YouTubeUploader
from modules.database import HistoryManager
from modules.state_manager import StateManager
from modules import updater
from gui import notices
from gui.fluent import Sections, glyph, dark_frame
from gui.setup import SetupWizard
from modules.channels import channel_url, select_video, video_key, short_form
from modules.metadata import resolve_title, make_caption, part_title, with_tags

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
    return "0.0.0"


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
    QLabel#metric { font-size: 27px; font-weight: 600; }
    QLabel#wizardTitle { font-size: 23px; font-weight: 600; }
    QLabel#eyebrow { color: $ACCENT; font-size: 12px; font-weight: 600; }
    QPushButton#section {
        background: transparent; color: $TEXT2; padding: 0 12px;
        border: none; border-bottom: 2px solid transparent; border-radius: 0;
    }
    QPushButton#section:hover { background: $INPUT; }
    QPushButton#section:checked { color: #fff; border-bottom-color: $ACCENT; font-weight: 600; }
    QPushButton:focus, QComboBox:focus { border: 1px solid $ACCENT; }
    QPlainTextEdit#reading { font-family: 'Segoe UI Variable', 'Segoe UI', sans-serif; font-size: 13px; padding: 14px; }

    QFrame#nowPlaying {
        background: qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 #26303b,stop:1 #202d46);
        border: 1px solid rgba(255,255,255,.1);
        border-radius: 10px;
    }
    QMenu {background:#292929; padding:5px; border:1px solid #555;}
    QMenu::item {padding:8px 20px;}
    QMenu::item:selected {background:#414141;}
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
    QPushButton#nav:hover { background: transparent; color: #FFFFFF; }
    QPushButton#nav:pressed { background: transparent; }
    QPushButton#nav:checked {
        background: transparent;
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
        self._pos_anim.setDuration(180)
        self._pos_anim.setEasingCurve(QEasingCurve.OutCubic)
        self._fill_anim = QPropertyAnimation(self, b"fill", self)
        self._fill_anim.setDuration(180)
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


class NavButton(QPushButton):
    """Sidebar button with an animated highlight and accent bar."""

    def __init__(self, text, parent=None):
        super().__init__(text, parent)
        self.setObjectName("nav")
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self._checked_level = 0.0
        self._hover_level = 0.0
        self._check_anim = QPropertyAnimation(self, b"checkedLevel", self)
        self._check_anim.setDuration(220)
        self._check_anim.setEasingCurve(QEasingCurve.OutCubic)
        self._hover_anim = QPropertyAnimation(self, b"hoverLevel", self)
        self._hover_anim.setDuration(160)
        self._hover_anim.setEasingCurve(QEasingCurve.OutCubic)
        self.toggled.connect(self._animate_check)

    def _get_checked_level(self):
        return self._checked_level

    def _set_checked_level(self, value):
        self._checked_level = max(0.0, min(1.0, float(value)))
        self.update()

    checkedLevel = Property(float, _get_checked_level, _set_checked_level)

    def _get_hover_level(self):
        return self._hover_level

    def _set_hover_level(self, value):
        self._hover_level = max(0.0, min(1.0, float(value)))
        self.update()

    hoverLevel = Property(float, _get_hover_level, _set_hover_level)

    def _animate_check(self, checked):
        self._check_anim.stop()
        if not self.isVisible():
            self._set_checked_level(1.0 if checked else 0.0)
            return
        self._check_anim.setStartValue(self._checked_level)
        self._check_anim.setEndValue(1.0 if checked else 0.0)
        self._check_anim.start()

    def enterEvent(self, event):
        self._hover_anim.stop()
        self._hover_anim.setStartValue(self._hover_level)
        self._hover_anim.setEndValue(1.0)
        self._hover_anim.start()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hover_anim.stop()
        self._hover_anim.setStartValue(self._hover_level)
        self._hover_anim.setEndValue(0.0)
        self._hover_anim.start()
        super().leaveEvent(event)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        rect = self.rect().adjusted(0, 1, 0, -1)
        level = self._checked_level
        hover = self._hover_level
        alpha = 0.10 * level + 0.05 * hover * (1.0 - level)
        if alpha > 0.004:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(255, 255, 255, int(255 * alpha)))
            p.drawRoundedRect(rect, 6, 6)
        if level > 0.01:
            bar_h = max(8.0, (rect.height() - 14) * (0.55 + 0.45 * level))
            bar_y = rect.center().y() - bar_h / 2.0
            bar_color = QColor(ACCENT)
            bar_color.setAlphaF(level)
            p.setPen(Qt.NoPen)
            p.setBrush(bar_color)
            p.drawRoundedRect(QRectF(3.0, bar_y, 3.0, bar_h), 1.5, 1.5)
        p.end()
        super().paintEvent(event)


class SmoothProgressBar(QWidget):
    """Progress bar that eases to each new value."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._value = 0.0
        self._shown = 0.0
        self.setFixedHeight(10)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self._anim = QPropertyAnimation(self, b"shown", self)
        self._anim.setDuration(280)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)

    def _get_shown(self):
        return self._shown

    def _set_shown(self, value):
        self._shown = max(0.0, min(100.0, float(value)))
        self.update()

    shown = Property(float, _get_shown, _set_shown)

    def setRange(self, minimum, maximum):
        pass

    def setTextVisible(self, visible):
        pass

    def value(self):
        return int(round(self._value))

    def setValue(self, value, animate=True):
        self._value = max(0.0, min(100.0, float(value)))
        if animate and self.isVisible():
            self._anim.stop()
            self._anim.setStartValue(self._shown)
            self._anim.setEndValue(self._value)
            self._anim.start()
        else:
            self._anim.stop()
            self._shown = self._value
            self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(255, 255, 255, 20))
        p.drawRoundedRect(QRectF(0, 0, w, h), h / 2.0, h / 2.0)
        frac = self._shown / 100.0
        if frac > 0.001 and w > 0:
            fill_w = max(float(h), w * frac)
            p.setBrush(QColor(ACCENT))
            p.drawRoundedRect(QRectF(0, 0, fill_w, h), h / 2.0, h / 2.0)
        p.end()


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
PLATFORM_LABELS = {value: label for label, value in PLATFORM_OPTIONS}


class UpdateDialog(QDialog):
    """Shows an available update and installs it."""

    progress_signal = Signal(int, int)
    done_signal = Signal(str)
    error_signal = Signal(str)
    cancelled_signal = Signal()

    def __init__(self, info, parent=None):
        super().__init__(parent)
        self.info = info
        self._cancelled = False
        self._busy = False
        self._dest = None
        self._action = "page"
        self._base_action_text = ""
        self.setWindowTitle(f"Update {APP_NAME}")
        self.setModal(True)
        self.setMinimumWidth(500)
        self.setWindowFlag(Qt.WindowContextHelpButtonHint, False)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 20)
        layout.setSpacing(12)

        available = notices.update_available(info["version"], APP_VERSION)
        title = QLabel(available.title)
        title.setObjectName("pageTitle")
        layout.addWidget(title)

        info_label = QLabel(available.text)
        info_label.setObjectName("pageSubtitle")
        info_label.setWordWrap(True)
        layout.addWidget(info_label)

        notes = QPlainTextEdit()
        notes.setReadOnly(True)
        notes.setPlainText((info.get("notes") or "This release has no notes.")[:4000])
        notes.setFixedHeight(170)
        layout.addWidget(notes)

        self.status = QLabel("")
        self.status.setObjectName("caption")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)

        self.progress = SmoothProgressBar()
        self.progress.setVisible(False)
        layout.addWidget(self.progress)

        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        buttons.addStretch()
        self.later_btn = QPushButton("Later")
        self.later_btn.setCursor(Qt.PointingHandCursor)
        self.later_btn.clicked.connect(self._on_later)
        buttons.addWidget(self.later_btn)
        self.action_btn = QPushButton()
        self.action_btn.setObjectName("accent")
        self.action_btn.setMinimumWidth(180)
        self.action_btn.setCursor(Qt.PointingHandCursor)
        self.action_btn.clicked.connect(self._start)
        buttons.addWidget(self.action_btn)
        layout.addLayout(buttons)

        self._choose_action()

        self.progress_signal.connect(self._on_progress)
        self.done_signal.connect(self._on_done)
        self.error_signal.connect(self._on_error)
        self.cancelled_signal.connect(self._on_cancelled)

    def _choose_action(self):
        version = self.info["version"]
        if updater.is_installed() and self.info.get("setup_url"):
            self._action = "install"
            self._base_action_text = "Download and install"
            self.status.setText(f"This installs version {version} and restarts the app.")
        elif updater.is_portable() and (self.info.get("portable_url") or self.info.get("setup_url")):
            self._action = "portable"
            self._base_action_text = "Download update"
            self.status.setText(f"This downloads version {version} as a ZIP file.")
        else:
            self._action = "page"
            self._base_action_text = "Open download page"
            self.status.setText("Automatic install works in the installed Windows app.")
        self.action_btn.setText(self._base_action_text)

    def _start(self):
        if self._busy:
            return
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
        self._busy = True
        self.action_btn.setEnabled(False)
        self.later_btn.setText("Cancel")
        self.progress.setVisible(True)
        self.progress.setValue(0, animate=False)
        self.status.setText(f"Downloading version {self.info['version']}...")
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
            if self._cancelled:
                self.cancelled_signal.emit()
            else:
                self.error_signal.emit(str(e))

    def _on_progress(self, done, total):
        mb_done = done / (1024 * 1024)
        if total > 0:
            self.progress.setValue(int(done / total * 100))
            self.status.setText(
                f"Downloading version {self.info['version']}... "
                f"{mb_done:.1f} of {total / (1024 * 1024):.1f} MB"
            )
        else:
            self.status.setText(
                f"Downloading version {self.info['version']}... {mb_done:.1f} MB"
            )

    def _reset_buttons(self, action_text):
        self._busy = False
        self.action_btn.setEnabled(True)
        self.action_btn.setText(action_text)
        self.later_btn.setEnabled(True)
        self.later_btn.setText("Later")

    def _on_done(self, path):
        version = self.info["version"]
        if self._action == "install":
            self.progress.setValue(100)
            self.status.setText(
                f"Installing version {version}. The app will restart by itself..."
            )
            relaunch = os.path.join(app_dir(),"AutoPostEngine.exe") if updater.is_installed() else None
            if updater.launch_installer(path, relaunch):
                self.later_btn.setEnabled(False)
                self.action_btn.setEnabled(False)
                QTimer.singleShot(300, self._quit_for_update)
            else:
                self._reset_buttons("Try again")
                self.later_btn.setText("Close")
                self.status.setText(
                    "Could not start the installer. Open this file yourself:\n" + path
                )
            return

        self._reset_buttons("Open folder")
        self.status.setText(f"Version {version} saved to:\n{path}")
        try:
            self.action_btn.clicked.disconnect()
        except Exception:
            pass
        self.action_btn.clicked.connect(
            lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(path)))
        )
        QMessageBox.information(
            self, f"Update {version} downloaded",
            f"Version {version} is saved in this file:\n{path}\n\n"
            "Close the app, then replace the old app files with the files in the ZIP.",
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
        notice = notices.update_download_failed(message)
        self._reset_buttons("Try again")
        self.later_btn.setText("Close")
        self.progress.setVisible(False)
        self.status.setText(notice.status)

    def _on_cancelled(self):
        self._cancelled = False
        self._reset_buttons(self._base_action_text)
        self.progress.setVisible(False)
        self.status.setText(notices.update_cancelled().status)

    def _on_later(self):
        if self._busy:
            self._cancelled = True
            self.later_btn.setEnabled(False)
            self.later_btn.setText("Cancelling...")
            self.status.setText("Cancelling the download...")
            return
        self.reject()

    def reject(self):
        self._cancelled = True
        super().reject()


class ImportList(QListWidget):
    def __init__(self, owner):
        super().__init__()
        self.owner = owner

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            self.owner.dragEnterEvent(event)
        else:
            super().dragEnterEvent(event)

    def dragMoveEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            super().dragMoveEvent(event)

    def dropEvent(self, event):
        if event.mimeData().hasUrls():
            self.owner.dropEvent(event)
        else:
            super().dropEvent(event)


class MainWindow(Desktop, QMainWindow):
    log_signal = Signal(str, str)     # message, level
    status_signal = Signal(str, int)  # text, percent (-1 = no change)
    batch_done = Signal()
    update_checked = Signal(object)
    draft_ready = Signal(object,str)
    feed_result = Signal(object, object, str)

    def __init__(self):
        super().__init__()
        self.running = False
        self.paused = False
        self.setup_complete=False
        self._loading = False
        self._config_dirty = False
        self.channels = []
        self.pending = []
        self.dismissed = []
        self.tray = None
        self._busy = self._lookup = False
        self._active_feed = None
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

        self.setWindowTitle(f"{APP_NAME} v{APP_VERSION}")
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
        dark_frame(self)

        self.log_signal.connect(self._on_log, Qt.QueuedConnection)
        self.status_signal.connect(self._on_status, Qt.QueuedConnection)
        self.batch_done.connect(self._on_batch_done, Qt.QueuedConnection)
        self.update_checked.connect(self._on_update_checked, Qt.QueuedConnection)

        self.draft_ready.connect(self._show_draft,Qt.QueuedConnection)
        self.feed_result.connect(self._feed_ready, Qt.QueuedConnection)
        self._load_config()
        self._refresh_channels()
        if not self.channels:
            self.channel_sections.show_section(1)
        self.scheduler = QTimer(self)
        self.scheduler.timeout.connect(lambda: self._check_channels(False))
        self.scheduler.start(30000)
        self._apply_skin()
        self._desktop_init()
        if self.clean_old.isChecked():
            self._cleanup()
        self.refresh_timer = QTimer(self)
        self.refresh_timer.timeout.connect(lambda: self._redraw() if self.stack.currentIndex() in (4,5) else None)
        self.refresh_timer.start(60000)
        self._navigate(4)
        # Main starts onboarding after the first paint. Tests can open it explicitly.

    def begin_session(self):
        if not self.setup_complete and self.isVisible():
            self.open_setup()
        self._check_recovery()
        QTimer.singleShot(1800, self._auto_check_updates)

    def open_setup(self):
        if self._busy or self._lookup:
            self._on_status("Wait for the current job or channel check to finish before setup.",-1)
            QMessageBox.information(self,"Setup",self.status_text.text())
            return
        wizard=SetupWizard(self)
        try:
            wizard.exec()
        finally:
            wizard.deleteLater()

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
        sidebar.setFixedWidth(214)
        side_layout = QVBoxLayout(sidebar)
        side_layout.setContentsMargins(12, 18, 12, 14)
        side_layout.setSpacing(5)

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
        brand.setStyleSheet("font-size: 15px; font-weight: 600;")
        brand_row.addWidget(brand, 1)
        side_layout.addLayout(brand_row)
        version = QLabel(f"Version {APP_VERSION}")
        version.setObjectName("captionDim")
        version.setStyleSheet("padding: 4px 12px;")
        side_layout.addSpacing(18)

        self._nav_group = QButtonGroup(self)
        self._nav_group.setExclusive(True)
        self._nav_buttons = []
        for index, text in enumerate(("Queue", "History", "Settings", "Channels", "Dashboard", "Schedule")):
            btn = NavButton(text)
            btn.setIcon(glyph(text))
            btn.setIconSize(QSize(20,20))
            btn.clicked.connect(lambda checked=False, i=index: self._navigate(i))
            self._nav_group.addButton(btn)
            self._nav_buttons.append(btn)
        for i in (4, 0, 3, 5, 1):
            side_layout.addWidget(self._nav_buttons[i])
        side_layout.addStretch()
        account=button("Account setup",self.open_setup)
        account.setIcon(glyph("Account"))
        account.setObjectName("nav")
        side_layout.addWidget(account)
        side_layout.addWidget(self._nav_buttons[2])
        side_layout.addWidget(version)

        self.side_status = QLabel("Ready")
        self.side_status.setObjectName("captionDim")
        self.side_status.setWordWrap(True)
        self.side_status.setStyleSheet("padding: 0 12px 8px;")
        side_layout.addWidget(self.side_status)

        root_layout.addWidget(sidebar)

        self.stack = QStackedWidget()
        self.stack.addWidget(self._build_home_page())
        self.stack.addWidget(self._build_history_page())
        self.stack.addWidget(self._build_settings_page())
        self.stack.addWidget(self._build_channels_page())
        self.stack.addWidget(self._dashboard())
        self.stack.addWidget(self._schedule_page())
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

        title = QLabel("Queue")
        title.setObjectName("pageTitle")
        layout.addWidget(title)
        subtitle = QLabel("Paste video links or drop files here. Shorts and TikTok clips stay whole.")
        subtitle.setObjectName("pageSubtitle")
        subtitle.setWordWrap(True)
        layout.addWidget(subtitle)

        # 1. Links
        links_card, links_layout = make_card("Sources")
        add_row = QHBoxLayout()
        add_row.setSpacing(8)
        self.url_input = QLineEdit()
        self.url_input.setPlaceholderText("Paste links from sites supported by yt-dlp")
        self.url_input.returnPressed.connect(self._add_to_queue)
        add_row.addWidget(self.url_input, 1)
        self.add_btn = QPushButton("Add")
        self.add_btn.setObjectName("accent")
        self.add_btn.clicked.connect(self._add_to_queue)
        add_row.addWidget(self.add_btn)
        add_row.addWidget(button("Files…",self._choose_files))
        links_layout.addLayout(add_row)

        self.queue_list = ImportList(self)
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
        queue_btns.addWidget(button("Move to top", self._priority))
        queue_btns.addWidget(button("Preview", self._preview_selected))
        self.clear_btn = QPushButton("Clear queue")
        self.clear_btn.clicked.connect(self._clear_queue)
        queue_btns.addWidget(self.clear_btn)
        self.queue_count = QLabel("0 items")
        self.queue_count.setObjectName("caption")
        queue_btns.addStretch()
        queue_btns.addWidget(self.queue_count)
        links_layout.addLayout(queue_btns)
        self.queue_sections=Sections()
        layout.addWidget(self.queue_sections)
        presets=self._presets_row()

        # 2. Options
        destination_card, options_layout = make_card("Destination")
        self.platform_combo = make_combo(PLATFORM_OPTIONS, "none")
        options_layout.addWidget(make_row(
            "Upload to", "Where finished parts are posted", self.platform_combo))

        self.profile = make_combo([("Default account","default")]+[(f"Account {i}",str(i)) for i in range(2,6)])
        options_layout.addWidget(make_row("Account slot","Each slot has separate YouTube and TikTok sign-ins",self.profile))
        options_card, options_layout = make_card("Video processing")
        self.dedup = ToggleSwitch(False)
        options_layout.addWidget(make_row("Skip identical files","Check file contents against completed jobs",self.dedup))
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
        advanced, options_layout = make_card("Output")
        self.layout_mode = make_combo([("Fit with padding","fit"),("Centre crop","crop")])
        self.quality = make_combo([("Balanced","23"),("High","18"),("Smaller files","28")])
        self.normalise = ToggleSwitch(False)
        self.keep_full = ToggleSwitch(False)
        self.thumbnail = ToggleSwitch(False)
        self.encoder = make_combo([("Automatic","auto"),("CPU","libx264"),("NVIDIA","h264_nvenc"),("Intel","h264_qsv"),("AMD","h264_amf")])
        for name, text, control in (
            ("Vertical layout","Used with Fit 9:16",self.layout_mode),
            ("Keep all videos whole","Skip splitting even for long videos",self.keep_full),
            ("Audio normalisation","Even out playback volume",self.normalise),
            ("Quality",None,self.quality),
            ("Encoder","Falls back to CPU if unavailable",self.encoder),
            ("Generate thumbnails","Save a JPEG for each part",self.thumbnail)):
            options_layout.addWidget(make_row(name,text,control))


        # 3. Details
        details_card, details_layout = make_card("Post details")
        self.title_input = QLineEdit()
        self.title_input.setPlaceholderText("{title} · optional template")
        details_layout.addWidget(make_row("Title", None, self.title_input))

        self.description_input = QLineEdit()
        self.description_input.setPlaceholderText("Optional description · {title} and {part}")
        details_layout.addWidget(make_row("YouTube description",None,self.description_input))
        self.tags_input = QLineEdit()
        self.tags_input.setPlaceholderText("#shorts #fyp")
        details_layout.addWidget(make_row(
            "Hashtags", "Used as YouTube description and TikTok caption", self.tags_input))

        self.draft_btn = button("Draft with local AI…", self._draft)
        details_layout.addWidget(self.draft_btn)
        self.preview = QLabel()
        self.preview.setObjectName("captionDim")
        self.preview.setTextFormat(Qt.PlainText)
        self.preview.setWordWrap(True)
        details_layout.addWidget(self.preview)
        self.title_input.textChanged.connect(self._preview_caption)
        self.tags_input.textChanged.connect(self._preview_caption)
        self.platform_combo.currentIndexChanged.connect(self._preview_caption)
        self._preview_caption()

        self.visibility_combo = make_combo(VISIBILITY_OPTIONS, "public")
        details_layout.addWidget(make_row(
            "YouTube visibility", None, self.visibility_combo))


        # Actions
        actions = QHBoxLayout()
        actions.setSpacing(8)
        self.queue_summary = label("")
        actions.addWidget(self.queue_summary,1)
        self.start_btn = QPushButton("Start batch")
        self.start_btn.setMinimumWidth(148)
        self.start_btn.setObjectName("accent")
        self.start_btn.setMinimumHeight(40)
        self.start_btn.setCursor(Qt.PointingHandCursor)
        self.start_btn.clicked.connect(self._start_batch)
        actions.addWidget(self.start_btn)
        for field in (self.platform_combo,self.profile,self.visibility_combo):
            field.currentIndexChanged.connect(self._queue_summary)
        self._queue_summary()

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
        actions.setContentsMargins(30, 6, 30, 4)
        page.layout().addLayout(actions)

        self.progress = SmoothProgressBar()
        self.progress.hide()
        self.progress.setValue(0, animate=False)
        page.layout().addWidget(self.progress)
        self.status_text = QLabel("Ready. Add a link to begin.")
        self.status_text.setObjectName("statusText")
        self.status_text.setWordWrap(True)
        self.status_text.setTextFormat(Qt.PlainText)
        self.status_text.setContentsMargins(30, 0, 30, 10)
        self.side_status.setTextFormat(Qt.PlainText)
        page.layout().addWidget(self.status_text)

        # Log
        log_card, log_layout = make_card("Activity")
        self.log_output = QPlainTextEdit()
        self.log_output.setReadOnly(True)
        self.log_output.setMinimumHeight(320)
        self.log_output.setMaximumBlockCount(800)
        log_layout.addWidget(self.log_output)
        self.queue_sections.add("Sources",links_card,destination_card)
        self.queue_sections.add("Video",presets,options_card,advanced)
        self.queue_sections.add("Post details",details_card)
        self.queue_sections.add("Activity",log_card)

        layout.addStretch()
        return page

    def _queue_summary(self):
        platform=self.platform_combo.currentData()
        text=self.platform_combo.currentText()
        if platform!="none":
            text+="   ·   "+self.profile.currentText()
        if platform in ("youtube","both"):
            text+="   ·   "+self.visibility_combo.currentText()
        self.queue_summary.setText(text)

    def _preview_caption(self):
        title = resolve_title("Source title", self.title_input.text())
        platform = get_combo_value(self.platform_combo)
        lines = []
        if platform in ("youtube", "both"):
            lines.append("YouTube · " + part_title(title, 1, 3, 100))
        if platform in ("tiktok", "both"):
            lines.append("TikTok · " + make_caption(title, 1, 3, self.tags_input.text()))
        self.preview.setVisible(bool(lines))
        self.preview.setText("Example for part 1 of 3\n" + "\n".join(lines))

    def _build_channels_page(self):
        page, layout = self._page()
        heading = QLabel("Channels")
        heading.setObjectName("pageTitle")
        layout.addWidget(heading)
        hint = QLabel("Follow a channel to process one unseen video per interval while the app is open. "
                      "Only use content you have permission to repost. Sign in before enabling uploads.")
        hint.setObjectName("pageSubtitle")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        card, form = make_card("New schedule")
        new_card=card
        self.source_input = QLineEdit()
        self.source_input.setPlaceholderText("YouTube @handle, channel /shorts URL or TikTok profile URL")
        form.addWidget(self.source_input)
        self.include = QLineEdit()
        self.include.setPlaceholderText("Include any keyword, separated by commas")
        self.exclude = QLineEdit()
        self.exclude.setPlaceholderText("Exclude keywords")
        filters=QHBoxLayout()
        filters.addWidget(self.include,1)
        filters.addWidget(self.exclude,1)
        form.addLayout(filters)
        self.length_filter = make_combo([("Any length","all"),("Up to 3 minutes","short"),("Over 3 minutes","long")])
        self.review = ToggleSwitch(False)
        self.window_hours = make_combo([("All day","any"),("Morning · 06–12","6-12"),("Afternoon · 12–18","12-18"),("Evening · 18–23","18-23")])
        self.daily = make_combo([("No limit",0),("1 per day",1),("2 per day",2),("4 per day",4),("8 per day",8)])
        form.addWidget(make_row("Duration","Requires duration metadata when filtered",self.length_filter))
        form.addWidget(make_row("Check window","Local time",self.window_hours))
        form.addWidget(make_row("Daily limit","Scheduled videos from this feed",self.daily))
        form.addWidget(make_row("Review first","Send links to Schedule instead of posting",self.review))
        self.pick_mode = make_combo([("Newest unseen", "newest"), ("Random unseen", "random")])
        self.interval = make_combo([("Every hour", 1), ("Every 3 hours", 3), ("Every 6 hours", 6),
                                    ("Every 12 hours", 12), ("Daily", 24), ("Weekly", 168)], 24)
        self.destination = make_combo(PLATFORM_OPTIONS, "none")
        form.addWidget(make_row("Choose a video", "From up to 100 recent posts", self.pick_mode))
        form.addWidget(make_row("Repeat", "First check runs after one interval", self.interval))
        form.addWidget(make_row("Destination", "Uses Queue settings saved when you follow", self.destination))
        follow = QPushButton("Follow and schedule")
        follow.setObjectName("accent")
        follow.clicked.connect(self._follow)
        buttons = QHBoxLayout()
        buttons.addWidget(follow,1)
        buttons.addWidget(button("Import list…",self._bulk_sources))
        form.addLayout(buttons)
        card, form = make_card("Following")
        self.schedule_card = card
        self.following = QListWidget()
        self.following.setMinimumHeight(138)
        form.addWidget(self.following)
        actions = QHBoxLayout()
        for label, callback in (("Run now", self._check_channels), ("Set date…",self._reschedule), ("Pause / resume", self._pause_channel),
                                ("Unfollow", self._unfollow)):
            action = QPushButton(label)
            action.clicked.connect(lambda checked=False, fn=callback: fn())
            actions.addWidget(action)
        form.addLayout(actions)
        self.feed_status = QLabel("Select a channel to manage its schedule.")
        self.feed_status.setTextFormat(Qt.PlainText)
        self.feed_status.setWordWrap(True)
        self.channel_sections=Sections()
        self.channel_sections.add("Following",card)
        self.channel_sections.add("New schedule",new_card)
        layout.addWidget(self.channel_sections)
        layout.addWidget(self.feed_status)
        layout.addStretch()
        return page

    def _refresh_channels(self):
        index = self.following.currentRow()
        self.following.clear()
        for feed in self.channels:
            when = time.strftime("%d %b %H:%M", time.localtime(feed["due"])) if feed["enabled"] else "Paused"
            target = "Review inbox" if feed.get("review") else PLATFORM_LABELS[feed["platform"]]
            if feed["platform"] in ("youtube", "both"):
                target += " (" + feed["visibility"] + ")"
            self.following.addItem(f"{feed['url']}    ·    Account {feed.get('profile','default')}\n{feed['mode'].title()} · {target} · Every {feed['hours']}h · {when}")
        if self.channels:
            self.following.setCurrentRow(max(0, min(index, len(self.channels)-1)))

    def _follow(self):
        try:
            url = channel_url(self.source_input.text())
        except ValueError as exc:
            self.feed_status.setText(str(exc))
            return
        if any(feed["url"] == url for feed in self.channels):
            self.feed_status.setText("Already following this feed.")
            return
        hours = self.interval.currentData()
        platform = self.destination.currentData()
        visibility = self.visibility_combo.currentData()
        if platform != "none" and not self.review.isChecked():
            target = PLATFORM_LABELS[platform]
            if platform in ("youtube", "both"):
                target += f" ({visibility})"
            if not self._show_notice(notices.Notice("question", "Enable scheduled uploads?",
                    f"Post one unseen video from {url} to {target} via {self.profile.currentText()} every {hours} hours?")):
                return
        settings = self._new_feed(url)
        self.channels.append(settings)
        self.source_input.clear()
        self._refresh_channels()
        self.following.setCurrentRow(len(self.channels)-1)
        if not self._save_config():
            self.channels.pop()
            self._refresh_channels()
            self.feed_status.setText("Could not save the schedule. Check folder permissions.")
            return
        self.channel_sections.show_section(0)
        self.feed_status.setText("Following. Choose Run now to check before the first interval.")

    def _new_feed(self,url):
        hours = self.interval.currentData()
        platform = self.destination.currentData()
        settings = self._job_options()
        if "{title}" not in settings["title"]:
            settings["title"] = ""
        if "{title}" not in settings["description"]:
            settings["description"] = ""
        settings.update(include=self.include.text(),exclude=self.exclude.text(),
                        length=self.length_filter.currentData(),window=self.window_hours.currentData(),
                        daily=self.daily.currentData(),review=self.review.isChecked())
        settings.update(url=url, mode=self.pick_mode.currentData(), hours=hours, platform=platform,
                        due=time.time() + hours * 3600, enabled=True)
        return settings

    def _pause_channel(self):
        index = self.following.currentRow()
        if index >= 0:
            feed = self.channels[index]
            if not feed["enabled"] and not feed.get("review") and feed["platform"] != "none":
                if not self._show_notice(notices.Notice("question","Resume scheduled uploads?",
                        f"Post from {feed['url']} to {PLATFORM_LABELS[feed['platform']]} using account {feed.get('profile','default')}?")):
                    return
            feed["enabled"] = not feed["enabled"]
            if feed["enabled"]:
                if feed["due"] <= time.time():
                    feed["due"] = time.time() + feed["hours"] * 3600
            self._refresh_channels()
            self._save_config()

    def _unfollow(self):
        index = self.following.currentRow()
        if index >= 0:
            self.channels.pop(index)
            self._refresh_channels()
            self._save_config()

    def _check_channels(self, manual=True):
        if hasattr(self,"bridge") and self.bridge.blocked(): return
        if self._lookup or self._busy or QApplication.activeModalWidget():
            if manual:
                self.feed_status.setText("Another job is active. Try again when it finishes.")
            return
        if manual:
            index = self.following.currentRow()
            if index < 0:
                return
            feed = self.channels[index]
            if not feed["enabled"]:
                self.feed_status.setText("Resume this schedule before running it.")
                return
        else:
            from modules.channels import eligible
            due = [f for f in self.channels if eligible(f, datetime.datetime.now())]
            if not due:
                return
            feed = min(due, key=lambda f: f["due"])
        self._lookup = True
        feed["due"] = time.time() + feed["hours"] * 3600
        self._refresh_channels()
        self._save_config()
        self.feed_status.setText("Checking " + feed["url"])
        queued = {video_key(self.queue_list.item(i).text()) for i in range(self.queue_list.count())}

        queued.update(video_key(url) for url in self.pending)
        queued.update(self.dismissed)
        def lookup():
            try:
                seen = queued | {video_key(url) for url in self.db.scheduled_history()}
                url = select_video(feed["url"], feed["mode"], seen, feed)
                self.feed_result.emit(feed, url, "")
            except Exception as exc:
                self.feed_result.emit(feed, None, str(exc)[:250])
        threading.Thread(target=lookup, daemon=True).start()

    def _increment_feed(self, feed):
        today = datetime.date.today().isoformat()
        feed["count"] = 1 + (feed.get("count",0) if feed.get("day")==today else 0)
        feed["day"] = today

    def _feed_ready(self, feed, url, error):
        self._lookup = False
        if not any(item is feed for item in self.channels) or not feed["enabled"]:
            self.feed_status.setText("Channel check cancelled.")
            return
        if self._busy:
            feed["due"] = time.time() + 60
            self._refresh_channels()
            self._save_config()
            return
        if error or not url:
            message = error or "No unseen videos in recent posts."
            self.feed_status.setText(message)
            self._log(feed["url"] + " · " + message)
            return
        if any(video_key(self.queue_list.item(i).text()) == video_key(url) for i in range(self.queue_list.count())):
            self.feed_status.setText("Already in the manual queue.")
            return
        if hasattr(self,"bridge") and self.bridge.blocked():
            return
        if hasattr(self,"bridge") and feed.get("review") and self.bridge.options["minimum"]>self.queue_list.count():
            self.queue_list.addItem(url)
            self._update_queue_buttons()
            self._increment_feed(feed)
            self._save_config()
            return
        if feed.get("review"):
            self.pending.append(url)
            self._increment_feed(feed)
            self.inbox.setPlainText("\n".join(self.pending))
            self.feed_status.setText("Video ready for review in Schedule.")
            self._save_config()
            return
        self.feed_status.setText("Running " + url + " · See Dashboard for progress.")
        self._start_batch(feed=feed, scheduled_url=url)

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

        self.history_search = QLineEdit()
        self.history_search.setPlaceholderText("Search titles, dates, links or destinations   ·   Ctrl+F")
        self.history_search.textChanged.connect(self._refresh_history)
        layout.addWidget(self.history_search)
        self.history_output = QPlainTextEdit()
        self.history_output.setMinimumHeight(340)
        self.history_output.setReadOnly(True)
        layout.addWidget(self.history_output, 1)
        return page

    def _build_settings_page(self):
        page, layout = self._page()
        title = QLabel("Settings")
        title.setObjectName("pageTitle")
        layout.addWidget(title)

        settings=Sections()
        layout.addWidget(settings)
        desktop,reliability=self._desktop_settings()
        about_card, about_layout = make_card("About")
        about = QLabel(
            f"{APP_NAME}  ·  Version {APP_VERSION}\n"
            "Import local videos and supported links. Publish to YouTube or TikTok."
        )
        about.setWordWrap(True)
        about_layout.addWidget(about)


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


        storage_card, storage_layout = make_card("Storage")
        path_label = QLabel(self.base_dir)
        path_label.setObjectName("caption")
        path_label.setWordWrap(True)
        storage_layout.addWidget(path_label)
        open_btn = QPushButton("Open data folder")
        open_btn.clicked.connect(self._open_data_folder)
        storage_layout.addWidget(open_btn)
        self.clean_old=ToggleSwitch(False)
        storage_layout.addWidget(make_row("Clean up at startup","Only temporary downloads older than 7 days",self.clean_old))
        storage_layout.addWidget(button("Clean old temporary files now",self._cleanup))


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
        browser_layout.addWidget(button("Open setup wizard",self.open_setup))
        settings.add("Preferences",desktop,browser_card)
        settings.add("Storage && tools",reliability,storage_card,tools_card)
        settings.add("Updates",updates_card,about_card)

        layout.addStretch()
        return page

    # ------------------------------------------------------------------ nav
    def _navigate(self, index):
        if index < 0 or index >= self.stack.count():
            return
        if index in (4,5):
            self._redraw()
        previous = self.stack.currentIndex()
        self.stack.setCurrentIndex(index)
        page = self.stack.currentWidget()
        if page is not None:
            page.update()
            self.stack.update()
            if index != previous:
                self._animate_page_in(page)
        for i, btn in enumerate(self._nav_buttons):
            btn.setChecked(i == index)
        if index == 1:
            self._refresh_history()

    def _animate_page_in(self, page):
        old_anim = getattr(self, "_page_anim", None)
        if old_anim is not None:
            old_anim.stop()
            old_anim.deleteLater()
        old_page = getattr(self, "_animated_page", None)
        if old_page is not None and old_page is not page:
            old_page.setGraphicsEffect(None)
            old_page.move(0, 0)
        self._animated_page = page
        if not self.isVisible():
            return
        effect = QGraphicsOpacityEffect(page)
        page.setGraphicsEffect(effect)
        fade = QPropertyAnimation(effect, b"opacity", self)
        fade.setDuration(260)
        fade.setStartValue(0.0)
        fade.setEndValue(1.0)
        fade.setEasingCurve(QEasingCurve.OutCubic)
        slide = QPropertyAnimation(page, b"pos", self)
        slide.setDuration(260)
        slide.setStartValue(QPoint(0, 12))
        slide.setEndValue(QPoint(0, 0))
        slide.setEasingCurve(QEasingCurve.OutCubic)
        group = QParallelAnimationGroup(self)
        group.addAnimation(fade)
        group.addAnimation(slide)

        def finish():
            if self._animated_page is page:
                if page.graphicsEffect() is effect:
                    page.setGraphicsEffect(None)
                page.move(0, 0)
                self._animated_page = None

        group.finished.connect(finish)
        self._page_anim = group
        page.move(0, 12)
        group.start()

    def _fade_in(self, widget, duration=220):
        previous = getattr(widget, "_fade_anim", None)
        if previous is not None:
            previous.stop()
            previous.deleteLater()
        widget.setVisible(True)
        effect = QGraphicsOpacityEffect(widget)
        widget.setGraphicsEffect(effect)
        anim = QPropertyAnimation(effect, b"opacity", widget)
        anim.setDuration(duration)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.setEasingCurve(QEasingCurve.OutCubic)

        def finish():
            if widget.graphicsEffect() is effect:
                widget.setGraphicsEffect(None)

        anim.finished.connect(finish)
        widget._fade_anim = anim
        anim.start()

    def _hide_widget(self, widget):
        anim = getattr(widget, "_fade_anim", None)
        if anim is not None:
            anim.stop()
        widget.setGraphicsEffect(None)
        widget.setVisible(False)

    def _show_notice(self, notice, update_status_bar=True):
        if hasattr(self,"bridge"):
            self.bridge.notice=notice.text
            return False
        """Show a notice. Title, body and status text come from one object."""
        if update_status_bar:
            self._on_status(notice.status, -1)
        box = QMessageBox(self)
        box.setWindowTitle(notice.title)
        box.setTextFormat(Qt.PlainText)
        box.setText(notice.text)
        icons = {
            "info": QMessageBox.Information,
            "success": QMessageBox.Information,
            "warning": QMessageBox.Warning,
            "question": QMessageBox.Question,
            "error": QMessageBox.Critical,
        }
        box.setIcon(icons.get(notice.kind, QMessageBox.Information))
        if notice.kind == "question":
            box.setStandardButtons(QMessageBox.Yes | QMessageBox.No)
            box.setDefaultButton(QMessageBox.No)
            return box.exec() == QMessageBox.Yes
        box.setStandardButtons(QMessageBox.Ok)
        box.exec()
        return True

    # ------------------------------------------------------------------ logging
    def _log(self, message, level="info"):
        self.log_signal.emit(message, level)

    def _on_log(self, message, level):
        logging.info(message)
        stamp = datetime.datetime.now().strftime("%H:%M:%S")
        self.log_output.appendPlainText(f"[{stamp}] {message}")

    def _on_status(self, text, percent):
        if text:
            self.live_text.setText(text)
            self.status_text.setText(text)
            self.side_status.setToolTip(text)
            self.side_status.setText(self.side_status.fontMetrics().elidedText(text, Qt.ElideRight, self.side_status.width()))
        if percent is not None and percent >= 0:
            self.live_bar.setValue(percent)
            self.live_pct.setText(f"{percent}%")
            self.progress.setValue(max(0, min(100, int(percent))))

    # ------------------------------------------------------------------ queue
    def _update_queue_buttons(self):
        count = self.queue_list.count()
        self.queue_count.setText(notices.plural(count, "item"))
        self.remove_btn.setEnabled(bool(self.queue_list.selectedItems()) and not self.running)

    def _add_to_queue(self):
        if self._busy:
            return
        raw = self.url_input.text().strip()
        if not raw:
            return
        added = 0
        skipped = 0
        invalid = 0
        for line in raw.split():
            url = line.strip()
            if not (url.startswith("http://") or url.startswith("https://")):
                self._show_notice(notices.invalid_link(url))
                invalid += 1
                continue
            if any(video_key(self.queue_list.item(i).text())==video_key(url) for i in range(self.queue_list.count())):
                self._log(f"Already queued: {url}")
                continue
            repeat = self.db.check_exists(url)
            if repeat:
                if not self._show_notice(notices.duplicate_link(url)):
                    skipped += 1
                    continue
            self.queue_list.addItem(url)
            self.queue_list.item(self.queue_list.count()-1).setData(Qt.UserRole, repeat)
            added += 1
        parts = []
        if added:
            self.url_input.clear()
            self._update_queue_buttons()
            parts.append(f"Added {notices.plural(added, 'link')}.")
        if skipped:
            parts.append(f"Skipped {notices.plural(skipped, 'link')} already in history.")
        if invalid:
            parts.append(f"Skipped {notices.plural(invalid, 'invalid link')}.")
        if parts:
            self._on_status(" ".join(parts), -1)
            self._redraw()

    def _remove_selected(self):
        removed = len(self.queue_list.selectedItems())
        for item in self.queue_list.selectedItems():
            self.queue_list.takeItem(self.queue_list.row(item))
        self._update_queue_buttons()
        if removed:
            self._on_status(f"Removed {notices.plural(removed, 'link')}.", -1)

    def _clear_queue(self):
        if self.running:
            return
        count = self.queue_list.count()
        if not count:
            return
        self.queue_list.clear()
        self._update_queue_buttons()
        self._on_status(f"Cleared {notices.plural(count, 'link')}.", -1)

    # ------------------------------------------------------------------ history
    def _refresh_history(self):
        query = self.history_search.text().casefold().strip()
        rows = [row for row in self.db.get_all_history() if query in " ".join(map(str,row)).casefold()]
        if query and not rows:
            self.history_output.setPlainText("No matching videos.")
            return
        if not rows:
            self.history_output.setPlainText("No history yet. Finished jobs appear here.")
            return
        labels = {"youtube": "YouTube", "tiktok": "TikTok", "both": "YouTube + TikTok"}
        lines = [f"{'Date':<20} | {'Platform':<16} | {'Status':<10} | Title", "-" * 96]
        for url, title, date, account, status, _path, platform in rows:
            shown_platform = labels.get((platform or "").lower(), platform or "-")
            lines.append(
                f"{(date or ''):<20} | {shown_platform:<16} | {(status or ''):<10} | "
                f"{title or url}   ·   {account or 'default'}"
            )
        self.history_output.setPlainText("\n".join(lines))

    def _export_history(self):
        path = os.path.join(self.base_dir, "history_export.txt")
        detail = ""
        try:
            ok = self.db.export_to_txt(path)
        except Exception as e:
            ok = False
            detail = str(e)
        if ok:
            notice = notices.export_done(path)
            self._log(notice.status, "success")
            self._show_notice(notice)
        else:
            notice = notices.export_failed(detail)
            self._log(notice.status, "error")
            self._show_notice(notice)

    def _clear_history(self):
        rows = self.db.get_all_history()
        if not rows:
            self._show_notice(notices.history_empty())
            return
        if not self._show_notice(notices.clear_history(len(rows))):
            return
        if not self.db.clear_history():
            self._show_notice(notices.Notice("error", "Could not clear history", "The database could not be updated."))
            return
        self._refresh_history()
        done = notices.history_cleared(len(rows))
        self._log(done.status, "success")
        self._on_status(done.status, -1)

    def _open_data_folder(self):
        QDesktopServices.openUrl(QUrl.fromLocalFile(self.base_dir))

    # ------------------------------------------------------------------ config
    def _on_browser_changed(self, _index=None):
        browser = get_combo_value(self.browser_combo) or "auto"
        self.tiktok.set_browser_preference(browser)
        self.youtube.set_browser_preference(browser)
        self._save_config()

    _combos = ("profile", "skin", "accent", "space", "retries", "rate", "quality", "encoder", "layout_mode")
    _switches = ("clean_old", "dedup", "background", "notifications", "keep_full", "normalise", "thumbnail")

    def _save_config(self):
        if self._loading:
            return False
        data = {
            "description": self.description_input.text() if "{title}" in self.description_input.text() else "",
            "title": self.title_input.text() if "{title}" in self.title_input.text() else "",
            "tags": self.tags_input.text(),
            "dur": get_combo_value(self.duration_combo),
            "crop": self.crop_toggle.isChecked(),
            "speed": self.speed_toggle.isChecked(),
            "platform": get_combo_value(self.platform_combo),
            "throttle": get_combo_value(self.throttle_combo),
            "autodel": self.autodel_toggle.isChecked(),
            "visibility": get_combo_value(self.visibility_combo),
            "browser": get_combo_value(self.browser_combo),
            "setup_complete": self.setup_complete,
            "channels": self.channels,
            "pending": self.pending,
            "dismissed": self.dismissed,
            "presets": self.presets,
            **{key: getattr(self,key).currentData() for key in self._combos},
            **{key: getattr(self,key).isChecked() for key in self._switches},
            "auto_update": self.auto_update_toggle.isChecked(),
        }
        try:
            directory = os.path.dirname(self.config_path) or "."
            os.makedirs(directory, exist_ok=True)
            fd, tmp_path = tempfile.mkstemp(dir=directory, suffix=".tmp")
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=4)
            if os.path.isfile(self.config_path) and not getattr(self,"_backed_up",False):
                shutil.copyfile(self.config_path,self.config_path+".backup")
                self._backed_up=True
            os.replace(tmp_path, self.config_path)
            return True
        except Exception as e:
            logging.warning(f"Could not save config: {e}")
            return False

    def _load_config(self):
        if not os.path.isfile(self.config_path):
            return
        try:
            self._loading = True
            with open(self.config_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, dict):
                return
            self.setup_complete = data.get("setup_complete") is True
            self.presets = {k:v for k,v in data.get("presets",{}).items() if isinstance(v,dict)}
            self.preset.clear()
            self.preset.addItem("Saved presets","")
            for name in self.presets:
                self.preset.addItem(name,name)
            self.dismissed = [key for key in data.get("dismissed",[]) if isinstance(key,str)]
            self.pending = [url for url in data.get("pending",[]) if isinstance(url,str) and url.startswith("https://")]
            for key in self._combos:
                if key in data:
                    set_combo_value(getattr(self,key),data[key])
            for key in self._switches:
                if key in data:
                    getattr(self,key).setChecked(bool(data[key]),animate=False)
            for item in data.get("channels", []):
                try:
                    if (isinstance(item, dict) and item["platform"] in PLATFORM_LABELS
                            and item["mode"] in ("newest", "random") and isinstance(item["hours"],int) and 1 <= item["hours"] <= 720
                            and isinstance(item["due"], (int, float)) and isinstance(item["enabled"], bool)
                            and item.get("profile","default") in ("default","2","3","4","5")
                            and item.get("window","any") in ("any","6-12","12-18","18-23")
                            and item.get("daily",0) in (0,1,2,4,8)
                            and item["visibility"] in ("public", "private", "unlisted")
                            and item["url"] == channel_url(item["url"])):
                        self.channels.append({**self._job_options(), **item})
                except (KeyError, TypeError, ValueError):
                    continue
            if "{title}" in str(data.get("description","")):
                self.description_input.setText(str(data["description"]))
            if "{title}" in str(data.get("title", "")):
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
        finally:
            self._loading=False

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
            self.update_btn.setText("Checking...")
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
        self.update_btn.setText("Check for updates")
        manual = self._update_manual
        if isinstance(result, Exception):
            notice = notices.update_check_failed(result)
            logging.info(notice.status)
            self.update_status.setText(notice.status)
            if manual:
                self._show_notice(notice, update_status_bar=False)
            return
        if result is None:
            notice = notices.up_to_date(APP_VERSION)
            self.update_status.setText(notice.text)
            if manual:
                self._show_notice(notice, update_status_bar=False)
            return
        notice = notices.update_available(result["version"], APP_VERSION)
        self.update_status.setText(notice.text)
        if not manual and self._notified_update == result["version"]:
            return
        self._notified_update = result["version"]
        UpdateDialog(result, self).exec()

    # ------------------------------------------------------------------ recovery
    def _check_recovery(self):
        if self._busy:
            return
        state = self.state.load_state()
        if not state:
            return
        queue = (state.get("queue") or [])[state.get("current_index", 0):]
        if not (state.get("active") and queue):
            self.state.clear_state()
            return
        if self._show_notice(notices.restore_queue(len(queue))):
            for url in queue:
                self.queue_list.addItem(str(url))
            self._update_queue_buttons()
            self._on_status(f"Restored {notices.plural(len(queue), 'link')} to the queue.", -1)
            self._log("Previous queue restored.")
        else:
            self.state.clear_state()

    # ------------------------------------------------------------------ run
    def _job_options(self):
        platform = get_combo_value(self.platform_combo) or "youtube"
        return {
            **{key: getattr(self,key).currentData() for key in ("profile","quality","encoder","layout_mode")},
            **{key: getattr(self,key).isChecked() for key in ("dedup","keep_full","normalise","thumbnail")},
            "dur": int(get_combo_value(self.duration_combo) or 60),
            "crop": self.crop_toggle.isChecked(),
            "speed": self.speed_toggle.isChecked(),
            "platform": platform,
            "title": self.title_input.text().strip(),
            "tags": self.tags_input.text().strip(),
            "description": self.description_input.text().strip(),
            "throttle": int(get_combo_value(self.throttle_combo) or 0),
            "autodel": self.autodel_toggle.isChecked(),
            "visibility": get_combo_value(self.visibility_combo) or "public",
        }

    def _start_batch(self, checked=False, *, feed=None, scheduled_url=None, retry_source=None):
        if self._busy:
            return
        queue = [scheduled_url] if feed else [self.queue_list.item(i).text() for i in range(self.queue_list.count())]
        if retry_source is not None:
            queue = [retry_source] if retry_source in queue else []
        if not queue:
            self._show_notice(notices.queue_empty())
            return
        options = feed or self._job_options()
        self._busy = True
        self._active_feed = feed
        if feed:
            # Persist a hold before starting. A crash must not automatically repeat a post.
            feed["enabled"] = False
            self._refresh_channels()
            self.schedule_card.setEnabled(False)
        self.running = True
        self.paused = False
        self._batch_summary = None
        self.downloader.reset()
        self.processor.reset()
        for uploader in (self.tiktok,self.youtube):
            uploader.select_profile(options.get("profile","default"))
        self.tiktok.reset()
        self.youtube.reset()
        self.youtube.visibility = options["visibility"]

        if not self._save_config() and feed:
            self.running = self._busy = False
            self._active_feed = None
            self.schedule_card.setEnabled(True)
            self.feed_status.setText("Could not save schedule state. Posting stopped.")
            return

        self._hide_widget(self.start_btn)
        self._fade_in(self.pause_btn)
        self.pause_btn.setText("Pause")
        self._fade_in(self.stop_btn)
        self._locked = (self.queue_list, self.title_input, self.tags_input, self.platform_combo,
                        self.visibility_combo, self.browser_combo, self.duration_combo,
                        self.throttle_combo, self.crop_toggle, self.speed_toggle, self.autodel_toggle,
                        self.description_input, self.dedup, self.profile, self.quality, self.encoder, self.layout_mode, self.keep_full, self.thumbnail, self.normalise)
        for control in self._locked:
            control.setEnabled(False)
        self.add_btn.setEnabled(False)
        self.remove_btn.setEnabled(False)
        self.clear_btn.setEnabled(False)
        self.progress.show()
        self.progress.setValue(0, animate=False)

        self._redraw()
        self.live_bar.setValue(0,animate=False)
        self.live_pct.setText("0%")
        self.downloader.rate = self.rate.currentData()
        config = dict(options, space=self.space.currentData(), retries=self.retries.currentData(), queue=queue, repeat=set() if feed or retry_source else
                      {url for i, url in enumerate(queue) if self.queue_list.item(i).data(Qt.UserRole)})
        self._log(f"Batch started: {notices.plural(len(queue), 'item')}.")
        if hasattr(self,"bridge"):
            self.bridge.prepare(config)
        self._worker = threading.Thread(target=self._batch_work, args=(config,), daemon=True)
        self._worker.start()

    def _toggle_pause(self):
        if not self.running:
            return
        self.paused = not self.paused
        self._redraw()
        if self.paused:
            self.pause_btn.setText("Resume")
            self._log("Pause requested. The current step will finish first.")
            self._on_status("Pausing after the current step...", -1)
        else:
            self.pause_btn.setText("Pause")
            self._log("Resumed.")
            self._on_status("Resumed.", -1)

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
        self._on_status("Stopping...", -1)

    def _wait_if_paused(self):
        while self.paused and self.running:
            self.status_signal.emit("Paused", -1)
            time.sleep(0.3)

    def _batch_work(self, config):
        queue = config["queue"]
        # The persisted schedule hold handles its own recovery. Never restore a
        # scheduled URL into a manual batch with a different destination.
        def checkpoint(index, stage):
            if "due" not in config:
                self.state.save_state(queue, index, stage)
        platform = config["platform"]
        targets = []
        if platform in ("youtube", "both"):
            targets.append("youtube")
        if platform in ("tiktok", "both"):
            targets.append("tiktok")
        target_names = {"youtube": "YouTube", "tiktok": "TikTok"}
        platform_label = PLATFORM_LABELS.get(platform, platform)

        ok_jobs = 0
        failed_jobs = 0
        crashed = False
        completed = False
        from modules.automation import Prefetch,quiet,tags_for
        self.successful_sources=[]
        defaults=config
        pool=None
        try:
            if config.get("parallel",1)>1:
                pool=Prefetch(config,lambda:self.running,self.status_signal.emit,lambda:self.paused)
            if config.get("checkSession") and "due" in config:
                for target in targets:
                    client=getattr(self,target)
                    client.is_logged_in=False
                    self.status_signal.emit("Checking "+target+" sign-in…",0)
                    if not client.start() or not client.ensure_logged_in():
                        failed_jobs+=1
                        self._log("Sign-in expired. Check "+target+" before resuming.","error")
                        return
            for i, url in enumerate(queue):
                self.active_source=url
                config=dict(defaults,**defaults.get("edits",{}).get(url,{}))
                self.job_index=i
                self.job_total=len(queue)
                if not self.running:
                    break
                self._wait_if_paused()
                if not self.running:
                    break

                if targets and url not in config["repeat"] and self.db.check_exists(url) and (
                        not config.get("calendar_id") or self.db.posted_to(url,platform)):

                    self._log(f"Skipping (already posted): {url}", "muted")
                    continue

                checkpoint(i, "starting")
                self.status_signal.emit("", 0)
                self._log(f"Job {i+1} of {len(queue)}: {url}")

                # ---------------- download (0-30%)
                checkpoint(i, "download")
                self._log("Reading local video..." if os.path.isfile(url) else "Downloading...")
                stage_msg = {"text": "Starting download..."}

                def download_progress(pct, msg, stage_msg=stage_msg):
                    if msg:
                        stage_msg["text"] = msg
                    mapped = int((pct or 0) * 0.30)
                    self.status_signal.emit(stage_msg["text"], mapped)

                if shutil.disk_usage(self.base_dir).free < config["space"]*2**30:
                    self._log("Insufficient free space. Check Settings.", "error")
                    failed_jobs += 1
                    continue
                local = os.path.isfile(url)
                if local:
                    filepath = url
                    self.downloader.last_title = Path(url).stem
                    self.downloader.last_tags = ""
                elif pool:
                    filepath,client=pool.get(i)
                    self.downloader.last_title,self.downloader.last_tags=client.last_title,client.last_tags
                    self.downloader.last_error=client.last_error
                else:
                    for attempt in range(config["retries"]+1):
                        if not self.running:
                            break
                        self.downloader.reset()
                        filepath = self.downloader.download_video(url, progress_callback=download_progress)
                        if filepath or attempt == config["retries"] or not self.running:
                            break
                        self._log(f"Download failed. Retrying in {2**attempt}s…")
                        time.sleep(2**attempt)
                if not self.running:
                    break
                if not filepath or not os.path.isfile(filepath):
                    notice = notices.download_failed(self.downloader.last_error)
                    self._log(notice.status, "error")
                    self.status_signal.emit(notice.status, -1)
                    failed_jobs += 1
                    continue
                fingerprint = ""
                if config.get("dedup"):
                    digest = hashlib.sha256()
                    with open(filepath,"rb") as stream:
                        while self.running:
                            block = stream.read(1024*1024)
                            if not block:
                                break
                            digest.update(block)
                    if not self.running:
                        break
                    fingerprint = digest.hexdigest()
                    if self.db.has_content(fingerprint, platform if config.get("calendar_id") else None):
                        self._log("Skipped identical video already in history.")
                        continue
                if "tagFile" in config:
                    config["tags"]=tags_for(config["tags"],self.downloader.last_tags if config["originalTags"] else "",
                                             config["tagFile"],config["randomTags"])
                video_title = resolve_title(self.downloader.last_title, config["title"])
                self._log(f"Title: {video_title}")
                self._log(f"Source: {os.path.basename(filepath)}")

                self._wait_if_paused()
                if not self.running:
                    break

                # ---------------- process (30-70%)
                checkpoint(i, "process")
                self._log("Processing video into parts...")

                def process_progress(pct, msg):
                    if msg:
                        self.status_signal.emit(msg, -1 if pct is None else 30 + int(pct * 0.40))

                self.processor.options = config
                parts = self.processor.segment_video(
                    filepath, config["dur"], config["crop"], config["speed"],
                    progress_callback=process_progress, keep_whole=config["keep_full"] or short_form(url),
                )
                if not self.running:
                    break
                if not parts:
                    notice = notices.processing_failed(self.processor.last_error)
                    self._log(notice.status, "error")
                    self.status_signal.emit(notice.status, -1)
                    failed_jobs += 1
                    continue
                self._log(f"Ready: {notices.plural(len(parts), 'part')}.")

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
                            youtube_title = part_title(video_title, j+1, len(parts), 100)
                            target_name = target_names.get(target, target)
                            while self.running and quiet(config):
                                self.status_signal.emit("Waiting for quiet hours to end…",-1)
                                time.sleep(1)
                            if not self.running: break
                            attempt=(video_key(url),target,config["profile"],j+1)
                            if hasattr(self,"bridge"):
                                claimed=self.db.claim(*attempt)
                                if claimed!="New":
                                    if claimed=="Review":
                                        failed+=1
                                        self._log(f"Check {target_name} for {part_label} before retrying. See History.","error")
                                    else:
                                        self._log(f"Already uploaded {part_label} to {target_name}.")
                                    continue
                            checkpoint(i, f"upload-{target}")
                            self.status_signal.emit(
                                f"Uploading {part_label} to {target_name}...",
                                70 + int(op_index / max(1, total_ops) * 30),
                            )
                            self._log(f"Uploading {part_label} to {target_name}...")

                            def upload_progress(pct, msg, op_index=op_index):
                                if msg:
                                    self.status_signal.emit(msg, -1)
                                mapped = 70 + int((op_index + (pct or 0) / 100.0) / total_ops * 30)
                                self.status_signal.emit("", mapped)

                            if target == "youtube":
                                ok = self.youtube.upload_video(
                                    part, youtube_title, with_tags(config.get("description","").replace(
                                        "{title}",video_title).replace("{part}",part_label), config["tags"]),
                                    progress_callback=upload_progress,
                                )
                                uploader = self.youtube
                            else:
                                caption = make_caption(video_title, j+1, len(parts), config["tags"])
                                ok = self.tiktok.upload_video(
                                    part, caption, progress_callback=upload_progress,
                                )
                                uploader = self.tiktok

                            if not self.running:
                                break
                            if ok:
                                if hasattr(self,"bridge"):
                                    self.db.settle(*attempt,True)
                                if hasattr(self,"bridge") and getattr(uploader,"published_url",""):
                                    self.bridge.linked.put(uploader.published_url)
                                self._log(f"Uploaded {part_label} to {target_name}.", "success")
                            else:
                                failed += 1
                                notice = notices.upload_failed(target_name, uploader.last_error)
                                self._log(notice.status, "error")
                                self.status_signal.emit(notice.status, -1)
                            op_index += 1

                if not self.running:
                    break

                if targets:
                    status = "Posted" if failed == 0 else "Failed"
                    db_platform = platform_label
                else:
                    status = "Processed"
                    db_platform = ""

                if failed == 0:
                    if not self.db.add_entry(url, video_title, config["profile"], status=status, file_path=str(parts[0]) if parts and not (targets and config["autodel"]) else "", platform=db_platform, fingerprint=fingerprint):
                        failed_jobs += 1
                        self._log(f"Job {i+1}: {status}, but history could not be saved.", "error")
                        continue
                    self.successful_sources.append(url)
                    ok_jobs += 1
                    checkpoint(i+1, "finished")
                    self.status_signal.emit(f"Job {i+1} done: {status}.", 100)
                    self._log(f"Job {i+1} finished: {status}.", "success")
                else:
                    failed_jobs += 1
                    self._log(
                        f"Job {i+1} finished with {notices.plural(failed, 'failed upload')}.",
                        "error",
                    )
                    self.status_signal.emit(
                        f"{notices.plural(failed, 'upload')} failed for job {i+1}. "
                        "See the Activity log.",
                        -1,
                    )

                if targets and not failed and config["autodel"]:
                    for part in parts:
                        self.processor._safe_remove(part)
                    if not local and os.path.isfile(filepath):
                        self.processor._safe_remove(filepath)

                # throttle
                if config["throttle"] > 0 and i < len(queue) - 1 and self.running:
                    mins = config["throttle"]
                    self._log(f"Waiting {notices.plural(mins, 'minute')} before the next job...")
                    end = time.time() + mins * 60
                    while time.time() < end and self.running:
                        self._wait_if_paused()
                        remaining = int(end - time.time())
                        self.status_signal.emit(f"Next job in {remaining // 60}m {remaining % 60:02d}s", -1)
                        time.sleep(0.5)

            completed = self.running
        except Exception as e:
            crashed = True
            from modules.diagnostics import report
            report(e)
            logging.exception("Batch crashed")
            self._log(f"Unexpected error: {e}", "error")
        finally:
            self.running = False
            self.paused = False
            if pool: pool.stop()
            if completed and "due" not in config:
                self.state.clear_state()
            self._batch_summary = {
                "total": len(queue),
                "ok": ok_jobs,
                "failed": failed_jobs,
                "stopped": not completed and not crashed,
                "crashed": crashed,
            }
            self.batch_done.emit()

    def _on_batch_done(self):
        feed = self._active_feed
        if not feed:
            if hasattr(self,"bridge"):
                for i in reversed(range(self.queue_list.count())):
                    if self.queue_list.item(i).text() in getattr(self,"successful_sources",()):
                        self.queue_list.takeItem(i)
            for i in range(self.queue_list.count()):
                self.queue_list.item(i).setData(Qt.UserRole, False)
            if "{title}" not in self.title_input.text():
                self.title_input.clear()
            if "{title}" not in self.description_input.text():
                self.description_input.clear()
        if self.stack.currentIndex() == 1:
            self._refresh_history()
        self.progress.hide()
        self._hide_widget(self.pause_btn)
        self._hide_widget(self.stop_btn)
        self._fade_in(self.start_btn)
        self._busy = False
        self._active_feed = None
        if feed:
            self.schedule_card.setEnabled(True)
            if "calendar_id" in feed:
                self.bridge.plan.finish(feed["calendar_id"],self._batch_summary["ok"] == 1)
            else:
                self._finish_feed(feed)
        for control in self._locked:
            control.setEnabled(True)

        self.add_btn.setEnabled(True)
        self.clear_btn.setEnabled(True)
        self._update_queue_buttons()
        self.pause_btn.setText("Pause")
        summary = self._batch_summary or {
            "total": 0, "ok": 0, "failed": 0, "stopped": True, "crashed": False,
        }
        level, text = notices.batch_result(**summary)
        self._on_log(text, level)
        self._on_status(text, 100 if summary["ok"] == summary["total"] else -1)
        self._redraw()
        if hasattr(self,"bridge"):
            self.bridge.complete(summary,text)
        elif self.tray and self.notifications.isChecked():
            self.tray.showMessage(APP_NAME,text)

    def _finish_feed(self,feed):
        feed["enabled"] = self._batch_summary["ok"] == 1
        if feed["enabled"]:
            self._increment_feed(feed)
        message = "Scheduled job finished." if feed["enabled"] else "Schedule paused. Check Activity before resuming."
        self.feed_status.setText(message)
        self._refresh_channels()
        self._save_config()

    def closeEvent(self, event):
        if hasattr(self,"bridge"):
            if not self._exiting:
                self.hide()
                event.ignore()
                return
            QApplication.instance().quit()
        if not self._exiting and self.background.isChecked() and self.tray:
            self.hide()
            event.ignore()
            return
        self.refresh_timer.stop()
        self.scheduler.stop()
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
    if "--bridge" in sys.argv:
        from gui.bridge import Bridge
        app.setQuitOnLastWindowClosed(False)
        from PySide6.QtCore import QLockFile
        root=Path(sys.argv[sys.argv.index("--bridge")+1])
        lock=QLockFile(str(root/"engine.lock"))
        lock.setStaleLockTime(0)
        if not lock.tryLock(0): return
        Bridge(window,root,"--smoke-test" in sys.argv)
        (root/"engine.pid").write_text(str(os.getpid()))
        app.aboutToQuit.connect(lambda:(root/"engine.pid").unlink(missing_ok=True))
        sys.exit(app.exec())
    if "--smoke-test" in sys.argv and app.platformName()=="offscreen":
        window.show()
        for page in range(window.stack.count()):
            window._navigate(page)
            app.processEvents()
        wizard=SetupWizard(window)
        wizard.show()
        for step in (0,1,2):
            wizard.go(step)
            app.processEvents()
        wizard.reject()
        Path(app_dir(),"smoke-ok").write_text(APP_VERSION)
        window._quit()
        return
    if "--tray" not in sys.argv or not window.tray:
        window.show()
    QTimer.singleShot(100, window.begin_session)
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
