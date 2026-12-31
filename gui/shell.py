"""Dashboard, desktop integration and local queue actions."""
import datetime as dt
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

from PySide6.QtCore import Qt, QRectF, QTimer, QUrl
from PySide6.QtGui import QColor, QPainter, QDesktopServices, QShortcut, QKeySequence, QFont
from PySide6.QtWidgets import (QWidget, QLabel, QFrame, QHBoxLayout, QPushButton, QFileDialog,
    QMenu, QSystemTrayIcon, QLineEdit, QApplication, QMessageBox, QPlainTextEdit, QInputDialog)

from modules.channels import video_key
from gui.fluent import Artwork, glyph

MEDIA = {".mp4", ".m4v", ".webm", ".mov", ".mkv", ".avi", ".flv", ".ts"}


def label(text, role="caption"):
    widget = QLabel(text)
    widget.setTextFormat(Qt.PlainText)
    widget.setObjectName(role)
    widget.setWordWrap(True)
    return widget


def button(text, fn, primary=False):
    widget = QPushButton(text)
    widget.setCursor(Qt.PointingHandCursor)
    widget.clicked.connect(lambda checked=False: fn())
    if primary:
        widget.setObjectName("accent")
    return widget


class Week(QWidget):
    def __init__(self):
        super().__init__()
        self.days = []
        self.setMinimumHeight(142)

    def paintEvent(self, event):
        from gui.app import ACCENT
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        dx = self.width()/7
        baseline = self.height()-26
        peak = max([1]+[v for _, v in self.days])
        for i, (day, count) in enumerate(self.days):
            center = (i+.5)*dx
            h = max(3, (baseline-26)*count/peak)
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(ACCENT if count else "#545454"))
            painter.drawRoundedRect(QRectF(center-dx*.23, baseline-h, dx*.46, h), 3, 3)
            painter.setPen(QColor("#eeeeee"))
            painter.drawText(QRectF(i*dx, baseline-h-23, dx, 20), Qt.AlignCenter, str(count))
            painter.setPen(QColor("#bdbdbd"))
            painter.drawText(QRectF(i*dx, baseline+4, dx, 22), Qt.AlignCenter, day)
        painter.end()


class Desktop:
    def _dashboard(self):
        from gui.app import make_card, SmoothProgressBar
        page, layout = self._page()
        header = QHBoxLayout()
        header.addWidget(label("Dashboard", "pageTitle"), 1)
        header.addWidget(button("Account setup",self.open_setup))
        layout.addLayout(header)
        self.overview = label("", "pageSubtitle")
        layout.addWidget(self.overview)
        card, body=make_card("")
        card.setObjectName("nowPlaying")
        hero=QHBoxLayout()
        from PySide6.QtWidgets import QVBoxLayout
        copy=QVBoxLayout()
        copy.setSpacing(9)
        copy.addStretch()
        self.live_title=label("","wizardTitle")
        self.live_text=label("Add a video link or choose files from your computer.")
        self.live_bar=SmoothProgressBar()
        self.live_pct=label("","eyebrow")
        line=QHBoxLayout()
        line.addWidget(self.live_title,1)
        line.addWidget(self.live_pct)
        copy.addLayout(line)
        copy.addWidget(self.live_text)
        copy.addWidget(self.live_bar)
        actions=QHBoxLayout()
        self.dash_start=button("Start batch",self._start_batch,True)
        self.dash_pause=button("Pause",self._toggle_pause)
        self.dash_stop=button("Stop",self._stop)
        self.queue_action=button("Add videos",self._open_queue,True)
        self.files_action=button("Choose files…",self._choose_files)
        for item in (self.dash_start,self.dash_pause,self.dash_stop,self.queue_action,self.files_action):
            actions.addWidget(item)
        actions.addStretch()
        copy.addSpacing(2)
        copy.addLayout(actions)
        copy.addStretch()
        hero.addLayout(copy,1)
        self.artwork=Artwork()
        hero.addWidget(self.artwork)
        body.addLayout(hero)
        layout.addWidget(card)
        row=QHBoxLayout()
        row.setSpacing(12)
        self.metrics=[]
        for name, icon in (("Posted today","Posted"),("Queued","Queue"),("Active feeds","Channels"),("Processed","History")):
            card, body=make_card("")
            top=QHBoxLayout()
            top.addWidget(label(name),1)
            image=QLabel()
            image.setPixmap(glyph(icon,"#a9b8c8").pixmap(18,18))
            top.addWidget(image)
            body.addLayout(top)
            number=label("0","metric")
            body.addWidget(number)
            self.metrics.append(number)
            row.addWidget(card,1)
        layout.addLayout(row)
        row = QHBoxLayout()
        row.setSpacing(12)
        card, body = make_card("Posting activity")
        self.week = Week()
        body.addWidget(self.week)
        body.addWidget(label("Distinct source videos posted in the last 7 days", "captionDim"))
        row.addWidget(card, 6)
        card, body = make_card("Up next")
        self.upcoming = label("")
        body.addWidget(self.upcoming)
        body.addStretch()
        self.schedule_action=button("View schedule",self._open_schedule)
        body.addWidget(self.schedule_action)
        row.addWidget(card, 5)
        layout.addLayout(row)
        card, body = make_card("Recent activity")
        self.recent = label("")
        body.addWidget(self.recent)
        layout.addWidget(card)
        layout.addStretch()
        return page

    def _open_queue(self):
        self._navigate(0)
        self.queue_sections.show_section(3 if self._busy else 0)
        if not self._busy:
            self.url_input.setFocus()

    def _open_schedule(self):
        if any(f["enabled"] for f in self.channels):
            self._navigate(5)
        else:
            self._navigate(3)
            self.channel_sections.show_section(1)

    def _redraw(self):
        if not hasattr(self, "recent"):
            return
        rows = self.db.get_all_history()
        today = dt.date.today()
        dates = [today-dt.timedelta(days=i) for i in range(6, -1, -1)]
        posted = [str(row[2])[:10] for row in rows if row[4] == "Posted"]
        self.week.days = [(day.strftime("%a"), posted.count(day.isoformat())) for day in dates]
        self.week.update()
        active = sorted((f for f in self.channels if f["enabled"]), key=lambda f:f["due"])
        for widget, value in zip(self.metrics, (posted.count(str(today)), self.queue_list.count(),
                                               len(active), sum(r[4]=="Processed" for r in rows))):
            widget.setText(str(value))
        self.overview.setText(today.strftime("%A, %d %B") + "   ·   " +
                              f"{shutil.disk_usage(self.base_dir).free/2**30:.1f} GB free")
        self.upcoming.setText("\n\n".join(time.strftime("%a %H:%M", time.localtime(f["due"]))+
            "   ·   "+f["mode"].title()+"\n"+f["url"].split(".com/")[-1][:34] for f in active[:2])
            or "No scheduled checks. Follow a channel to get started.")
        self.recent.setText("\n".join(f"{r[2]}   ·   {r[4]}   ·   {r[1] or r[0]}" for r in rows[:4])
                            or "Your completed videos will appear here.")
        self.schedule_action.setText("View schedule" if active else "Follow a channel")
        empty = not self._busy and self.queue_list.count()==0
        self.live_bar.setVisible(self._busy)
        self.live_pct.setVisible(self._busy)
        self.artwork.setVisible(empty)
        self.files_action.setVisible(empty)
        self.queue_action.setText("Add videos" if empty else "View activity" if self._busy else "Open queue")
        self.queue_action.setObjectName("accent" if empty else "secondary")
        self.queue_action.style().polish(self.queue_action)
        self.dash_start.setVisible(not self._busy and not empty)
        self.dash_start.setEnabled(self.queue_list.count()>0)
        self.dash_pause.setVisible(self._busy)
        self.dash_pause.setText("Resume" if self.paused else "Pause")
        self.dash_stop.setVisible(self._busy)
        ready = self.queue_list.count()
        self.live_title.setText("Paused" if self.paused else "Batch in progress" if self._busy else
            (f"{ready} queued · {self.platform_combo.currentText()} · {self.profile.currentText()}" if ready else "Start a new batch"))
        if hasattr(self, "agenda"):
            self.agenda.setPlainText("\n\n".join(
                time.strftime("%a %d %b  %H:%M",time.localtime(f["due"]))+
                f"    {f['mode'].title()}  ·  {f['platform']}  ·  Every {f['hours']}h\n{f['url']}"
                for f in active) or "No upcoming checks.")
        if hasattr(self,"tray") and self.tray:
            self.tray.setToolTip("Auto Post Engine · "+self.live_title.text())
            state="paused" if self.paused else "busy" if self._busy else "idle"
            if getattr(self,"_tray_state",None)!=state:
                from PySide6.QtGui import QIcon, QPainter, QColor
                self._tray_state=state
                pixmap=self.windowIcon().pixmap(32,32)
                if not pixmap.isNull():
                    painter=QPainter(pixmap)
                    painter.setRenderHint(QPainter.Antialiasing)
                    painter.setBrush(QColor(dict(idle="#27B36D",busy="#419DFF",paused="#F2A93B")[state]))
                    painter.setPen(QColor("#222222"))
                    painter.drawEllipse(17,17,14,14)
                    painter.end()
                    self.tray.setIcon(QIcon(pixmap))

    def _schedule_page(self):
        from gui.app import make_card
        page, layout = self._page()
        layout.addWidget(label("Schedule", "pageTitle"))
        layout.addWidget(label("Next checks in local time. Keep the app running in the tray.", "pageSubtitle"))
        self.agenda = QPlainTextEdit()
        self.agenda.setObjectName("reading")
        self.agenda.setReadOnly(True)
        self.agenda.setMinimumHeight(210)
        layout.addWidget(self.agenda)
        layout.addWidget(button("Manage channels", lambda:self._navigate(3)))
        card, body = make_card("Review inbox")
        self.inbox = QPlainTextEdit()
        self.inbox.setObjectName("reading")
        self.inbox.setPlaceholderText("Links from channels with Review first enabled will appear here.")
        self.inbox.setReadOnly(True)
        self.inbox.setMinimumHeight(100)
        body.addWidget(self.inbox)
        body.addWidget(label("Review links before adding them to your manual queue. Choose the destination in Queue."))
        actions = QHBoxLayout()
        actions.addWidget(button("Add to queue", self._accept_pending, True))
        actions.addWidget(button("Dismiss first", self._dismiss_pending))
        body.addLayout(actions)
        layout.addWidget(card)
        layout.addStretch()
        return page

    def _accept_pending(self):
        if self.pending and not self._busy:
            self.url_input.setText(self.pending[0])
            self._add_to_queue()
            if self.queue_list.findItems(self.pending[0], Qt.MatchExactly):
                self._dismiss_pending()
                self._navigate(0)
                self.queue_sections.show_section(0)

    def _dismiss_pending(self):
        if self.pending:
            self.dismissed.append(video_key(self.pending.pop(0)))
            self.inbox.setPlainText("\n".join(self.pending))
            self._save_config()

    def _choose_files(self):
        if self._busy:
            return
        paths, _ = QFileDialog.getOpenFileNames(self,"Add videos","","Videos ("+" ".join("*"+x for x in sorted(MEDIA))+")")
        self._import_files(paths)

    def _import_files(self, paths):
        if self._busy:
            return
        for path in paths:
            if Path(path).suffix.lower() in MEDIA and Path(path).is_file() and not self.queue_list.findItems(path, Qt.MatchExactly):
                self.queue_list.addItem(path)
        self._update_queue_buttons()
        if paths:
            self._open_queue()

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls() and not self._busy:
            event.acceptProposedAction()

    def dropEvent(self, event):
        if self._busy:
            return
        urls = event.mimeData().urls()
        self._import_files([u.toLocalFile() for u in urls if u.isLocalFile()])
        links = [u.toString() for u in urls if u.scheme() in ("http", "https")]
        if links:
            self.url_input.setText(" ".join(links))
            self._add_to_queue()
            self._navigate(0)
            self.queue_sections.show_section(0)
        event.acceptProposedAction()

    def _priority(self):
        if self._busy:
            return
        queue = self.queue_list
        for item in sorted(queue.selectedItems(), key=queue.row, reverse=True):
            queue.insertItem(0, queue.takeItem(queue.row(item)))

    def _preview_selected(self):
        item = self.queue_list.currentItem()
        if item:
            path = item.text()
            if os.path.isfile(path):
                QDesktopServices.openUrl(QUrl.fromLocalFile(path))
            elif QUrl(path).scheme() in ("http","https"):
                QDesktopServices.openUrl(QUrl(path))

    def _desktop_settings(self):
        from gui.app import make_card, make_row, ToggleSwitch, make_combo
        card, body = make_card("Desktop")
        self.background = ToggleSwitch(False)
        self.notifications = ToggleSwitch(True)
        self.startup = ToggleSwitch(False)
        self.startup.setEnabled(os.name=="nt" and getattr(sys,"frozen",False))
        if self.startup.isEnabled():
            import winreg
            try:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run") as key:
                    self.startup.setChecked(bool(winreg.QueryValueEx(key,"AutoPostEngine")[0]),animate=False)
            except OSError:
                pass
        self.startup.toggled.connect(self._set_startup)
        body.addWidget(make_row("Close to tray","Keep schedules running until you choose Exit",self.background))
        body.addWidget(make_row("Launch at sign-in","Available in Windows builds",self.startup))
        body.addWidget(make_row("Notifications","Show batch results on the desktop",self.notifications))
        self.skin = make_combo([("Windows dark","dark"),("Midnight","black")])
        self.accent = make_combo([("Sky blue","#60CDFF"),("Mint","#72DFBE"),("Lilac","#C5ABFF"),("Amber","#FFCC71")])
        for name, control in (("Theme", self.skin), ("Accent", self.accent)):
            body.addWidget(make_row(name,None,control))
            control.currentIndexChanged.connect(self._apply_skin)
        desktop=card
        card, body = make_card("Reliability")
        self.space = make_combo([("Off",0),("1 GB",1),("5 GB",5),("10 GB",10)],1)
        self.retries = make_combo([("None",0),("1 retry",1),("2 retries",2)],1)
        self.rate = make_combo([("Unlimited",0),("2 MB/s",2),("5 MB/s",5),("10 MB/s",10)])
        for title, control in (("Minimum free space",self.space),("Download retries",self.retries),("Download limit",self.rate)):
            body.addWidget(make_row(title,None,control))
        line = QHBoxLayout()
        line.addWidget(button("Export settings", self._export_settings))
        line.addWidget(button("Restore settings", self._restore_settings))
        line.addWidget(button("Diagnostics", self._diagnostics))
        body.addLayout(line)
        return desktop,card

    def _apply_skin(self):
        from gui import app
        app.ACCENT = self.accent.currentData()
        app.ACCENT_HOVER = QColor(app.ACCENT).lighter(110).name()
        app.ACCENT_PRESSED = QColor(app.ACCENT).darker(110).name()
        app.BG_SOLID, app.BG_SIDEBAR = ("#080808","#000000") if self.skin.currentData()=="black" else ("#202020","#1B1B1B")
        self.setStyleSheet(app.get_stylesheet())

    def _set_startup(self, enabled):
        import winreg
        try:
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER,r"Software\Microsoft\Windows\CurrentVersion\Run") as key:
                if enabled:
                    winreg.SetValueEx(key,"AutoPostEngine",0,winreg.REG_SZ,subprocess.list2cmdline([os.path.join(os.path.dirname(sys.executable),"AutoPostEngine.exe"),"--tray"]))
                else:
                    winreg.DeleteValue(key,"AutoPostEngine")
        except OSError as error:
            self.startup.blockSignals(True)
            self.startup.setChecked(not enabled)
            self.startup.blockSignals(False)
            QMessageBox.warning(self,"Startup setting unchanged",str(error))

    def _export_settings(self):
        if self._busy or not self._save_config():
            return
        path, _ = QFileDialog.getSaveFileName(self,"Export settings","AutoPostEngine.json","JSON (*.json)")
        if path and os.path.abspath(path)!=self.config_path:
            shutil.copyfile(self.config_path,path)

    def _restore_settings(self):
        if self._busy or self._lookup:
            return
        path, _ = QFileDialog.getOpenFileName(self,"Restore settings","","JSON (*.json)")
        if not path:
            return
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
            if not isinstance(data,dict) or not isinstance(data.get("channels"),list):
                raise ValueError("Choose an exported Auto Post Engine settings file.")
            for feed in data["channels"]:
                feed["enabled"]=False
            data["platform"]="none"
            data["autodel"]=False
            data["pending"]=[]
            self._save_config()
            shutil.copyfile(self.config_path,self.config_path+".backup")
            Path(self.config_path).write_text(json.dumps(data),encoding="utf-8")
            self.channels.clear()
            self._load_config()
            self.inbox.clear()
            self._refresh_channels()
            self._redraw()
            QMessageBox.information(self,"Settings restored","Imported schedules are paused. Review them before resuming.")
        except (OSError,ValueError,TypeError) as exc:
            QMessageBox.warning(self,"Restore failed",str(exc))

    def _diagnostics(self):
        from gui.app import APP_VERSION, find_binary
        checks = [f"Auto Post Engine {APP_VERSION}",f"Free space   {shutil.disk_usage(self.base_dir).free/2**30:.1f} GB"]
        for name in ("ffmpeg","ffprobe"):
            checks.append(name+"   "+("Found" if find_binary(name) else "Missing"))
        checks.append("Database   "+str(len(self.db.scheduled_history()))+" entries")
        QMessageBox.information(self,"Diagnostics","\n".join(checks))

    def _desktop_init(self):
        self.setAcceptDrops(True)
        self._exiting=False
        self.tray = None
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.tray=QSystemTrayIcon(self.windowIcon(),self)
            menu = QMenu(self)
            menu.addAction("Open dashboard",self._restore_window)
            menu.addAction("Exit",self._quit)
            self.tray.setContextMenu(menu)
            self.tray.activated.connect(lambda why:self._restore_window() if why==QSystemTrayIcon.Trigger else None)
            self.tray.show()
        for key, callback in (("Ctrl+1",lambda:self._navigate(4)),("Ctrl+2",lambda:self._navigate(0)),
                              ("Ctrl+O",self._choose_files),("Ctrl+F",self._search_history),
                              ("Ctrl+Q",self._quit)):
            QShortcut(QKeySequence(key),self,activated=callback)
        self.inbox.setPlainText("\n".join(self.pending))
        self._redraw()

    def _search_history(self):
        self._navigate(1)
        self.history_search.setFocus()

    def _restore_window(self):
        if hasattr(self,"bridge"):
            alive=self.bridge.root/'alive'
            if not alive.exists() or time.time()-alive.stat().st_mtime>8:
                subprocess.Popen([os.path.join(os.path.dirname(sys.executable),"AutoPostEngine.exe")])
            self.bridge.restore+=1
            return
        self.showNormal()
        self.raise_()
        self.activateWindow()
        self._navigate(4)

    def _quit(self):
        self._exiting=True
        self.close()

    def _presets_row(self):
        from gui.app import make_combo
        self.presets = {}
        self.preset = make_combo([("Saved presets", "")])
        row = QHBoxLayout()
        row.addWidget(self.preset,1)
        row.addWidget(button("Apply",self._apply_preset))
        row.addWidget(button("Save as…",self._save_preset))
        row.addWidget(button("Delete preset",self._delete_preset))
        return row

    def _save_preset(self):
        if self._busy:
            return
        name, accepted = QInputDialog.getText(self,"Save preset","Name for processing and publishing options")
        name = name.strip()
        if not accepted or not name:
            return
        if name not in self.presets:
            self.preset.addItem(name,name)
        self.presets[name] = self._job_options()
        self.preset.setCurrentIndex(self.preset.findData(name))
        self._save_config()

    def _delete_preset(self):
        key = self.preset.currentData()
        if key and not self._busy:
            self.presets.pop(key,None)
            self.preset.removeItem(self.preset.currentIndex())
            self._save_config()

    def _apply_preset(self):
        from gui.app import set_combo_value
        options = self.presets.get(self.preset.currentData())
        if self._busy or not options:
            return
        for key, widget in (("platform",self.platform_combo),("dur",self.duration_combo),
                            ("visibility",self.visibility_combo),("throttle",self.throttle_combo),
                            ("profile",self.profile)):
            set_combo_value(widget,options.get(key))
        for key in ("quality","layout_mode","encoder"):
            set_combo_value(getattr(self,key),options.get(key))
        for key in ("thumbnail","keep_full","normalise","dedup"):
            getattr(self,key).setChecked(bool(options.get(key)))
        for key in ("crop","speed","autodel"):
            getattr(self,key+"_toggle").setChecked(bool(options.get(key)))
        self.title_input.setText(str(options.get("title","")))
        self.tags_input.setText(str(options.get("tags","")))
        self.description_input.setText(str(options.get("description","")))
        self._on_status("Preset applied. Review the destination before starting.",0)

    def _bulk_sources(self):
        from modules.channels import channel_url
        if self._busy:
            return
        raw, ok = QInputDialog.getMultiLineText(self,"Import channels",
            "One channel per line. New schedules start paused and use the current selection rules.")
        if not ok:
            return
        known = {feed["url"] for feed in self.channels}
        count = 0
        for source in raw.splitlines():
            try:
                url = channel_url(source)
            except ValueError:
                continue
            if url not in known:
                feed = self._new_feed(url)
                feed["enabled"] = False
                self.channels.append(feed)
                known.add(url)
                count += 1
        self._refresh_channels()
        self._save_config()
        self.channel_sections.show_section(0)
        self.feed_status.setText(f"Imported {count} paused schedules. Duplicate and invalid URLs were skipped.")

    def _reschedule(self):
        from PySide6.QtWidgets import QDialog, QDateTimeEdit, QVBoxLayout, QDialogButtonBox
        from PySide6.QtCore import QDateTime
        index = self.following.currentRow()
        if index < 0 or self._busy:
            return
        feed = self.channels[index]
        dialog=QDialog(self)
        dialog.setWindowTitle("Next channel check")
        layout=QVBoxLayout(dialog)
        edit=QDateTimeEdit(QDateTime.fromSecsSinceEpoch(int(feed["due"])))
        edit.setCalendarPopup(True)
        edit.setMinimumDateTime(QDateTime.currentDateTime())
        edit.setDisplayFormat("ddd d MMM yyyy   HH:mm")
        layout.addWidget(edit)
        layout.addWidget(label("The check window and daily limit still apply."))
        actions=QDialogButtonBox(QDialogButtonBox.Save|QDialogButtonBox.Cancel)
        actions.accepted.connect(dialog.accept)
        actions.rejected.connect(dialog.reject)
        layout.addWidget(actions)
        if dialog.exec():
            feed["due"]=edit.dateTime().toSecsSinceEpoch()
            self._refresh_channels()
            self._save_config()

    def _cleanup(self):
        if self._busy:
            return
        removed=0
        cutoff=time.time()-7*86400
        for file in Path(self.downloader.temp_dir).glob("*"):
            try:
                if file.is_file() and not file.is_symlink() and file.stat().st_mtime < cutoff:
                    file.unlink()
                    removed+=1
            except OSError:
                continue
        self._log(f"Removed {removed} expired temporary downloads.")

    def _draft(self):
        import threading
        from modules.drafts import draft
        model, ok = QInputDialog.getText(self,"Local writing assistant","Installed Ollama model name")
        if not ok:
            return
        brief, ok = QInputDialog.getMultiLineText(self,"Draft video details",
            "Describe the video, language and tone. Only this brief goes to Ollama on this PC.")
        if not ok:
            return
        self.draft_btn.setEnabled(False)
        self.draft_btn.setText("Drafting…")
        def run():
            try:
                result = draft(model, brief)
                self.draft_ready.emit(result,"")
            except Exception as error:
                self.draft_ready.emit(None,str(error))
        threading.Thread(target=run,daemon=True).start()

    def _show_draft(self, result, error):
        self.draft_btn.setText("Draft with local AI…")
        self.draft_btn.setEnabled(True)
        if error:
            QMessageBox.warning(self,"Draft unavailable","Start Ollama with a local model and try again.\n"+error)
            return
        if self._busy:
            return
        from gui.notices import Notice
        if self._show_notice(Notice("question","Use this draft for the manual batch?","\n\n".join(result))):
            for field,value in zip((self.title_input,self.description_input,self.tags_input),result):
                field.setText(value)
