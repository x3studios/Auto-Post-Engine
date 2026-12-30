"""First-run setup. Sign-in is always performed by the user in a browser."""
import threading
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QStackedWidget,
                               QWidget, QLabel, QMessageBox)
from gui.fluent import Artwork, dark_frame
from gui.shell import label, button


class SetupWizard(QDialog):
    progress = Signal(str)
    login_result = Signal(str, bool, str)

    def __init__(self, owner):
        from gui.app import (make_card, make_row, make_combo, BROWSER_OPTIONS,
                             VISIBILITY_OPTIONS, PLATFORM_OPTIONS, SmoothProgressBar)
        super().__init__(owner)
        self.owner=owner
        self.setWindowTitle("Set up Auto Post Engine")
        self.setMinimumWidth(560)
        self.resize(594,505)
        self.setWindowModality(Qt.ApplicationModal)
        dark_frame(self)
        self.session=None
        self.verified=set()
        self.rows={}
        body=QVBoxLayout(self)
        body.setContentsMargins(28,24,28,22)
        body.setSpacing(14)
        self.step=label("", "caption")
        self.meter=SmoothProgressBar()
        body.addWidget(self.step)
        body.addWidget(self.meter)
        self.stack=QStackedWidget()
        body.addWidget(self.stack,1)

        def page(title, subtitle):
            panel=QWidget()
            column=QVBoxLayout(panel)
            column.setContentsMargins(0,4,0,0)
            column.setSpacing(12)
            column.addWidget(label(title,"wizardTitle"))
            column.addWidget(label(subtitle,"pageSubtitle"))
            self.stack.addWidget(panel)
            return column

        first=page("Make this workspace yours",
                   "Choose a browser and an account slot. Each slot keeps separate sign-ins for YouTube and TikTok.")
        first.addWidget(Artwork(),0,Qt.AlignCenter)
        self.browser=make_combo(BROWSER_OPTIONS,owner.browser_combo.currentData())
        self.slot=make_combo([(owner.profile.itemText(i),owner.profile.itemData(i))
                              for i in range(owner.profile.count())],owner.profile.currentData())
        first.addWidget(make_row("Browser",None,self.browser))
        first.addWidget(make_row("Account slot",None,self.slot))
        first.addStretch()
        accounts=page("Connect your accounts",
                      "Sign in on each website in the browser that opens. You can skip either service. No videos will be posted.")
        for key,name in (("youtube","YouTube Studio"),("tiktok","TikTok")):
            frame, inner=make_card("")
            action=button("Sign in",lambda k=key:self.connect_service(k))
            status=label("Optional", "captionDim")
            line=QHBoxLayout()
            line.addWidget(label(name,"cardTitle"),1)
            line.addWidget(status)
            line.addWidget(action)
            inner.addLayout(line)
            accounts.addWidget(frame)
            self.rows[key]=(status,action)
        self.message=label("")
        self.message.setTextFormat(Qt.PlainText)
        accounts.addWidget(self.message)
        accounts.addStretch()
        last=page("Choose your defaults",
                  "These options apply to the manual queue. Existing channel schedules stay unchanged.")
        self.destination=make_combo(PLATFORM_OPTIONS, owner.platform_combo.currentData())
        self.visibility=make_combo(VISIBILITY_OPTIONS,owner.visibility_combo.currentData())
        self.visibility_row=make_row("YouTube visibility",None,self.visibility)
        last.addWidget(make_row("Destination",None,self.destination))
        last.addWidget(self.visibility_row)
        self.summary=label("")
        last.addWidget(self.summary)
        last.addStretch()
        self.destination.currentIndexChanged.connect(self.refresh_summary)
        controls=QHBoxLayout()
        self.skip=button("Skip setup",self.skip_setup)
        self.back=button("Back",lambda:self.go(self.stack.currentIndex()-1))
        self.next=button("Next",self.advance,True)
        self.next.setDefault(True)
        controls.addWidget(self.skip)
        controls.addStretch()
        controls.addWidget(self.back)
        controls.addWidget(self.next)
        body.addLayout(controls)
        self.progress.connect(self.message.setText, Qt.QueuedConnection)
        self.login_result.connect(self.connected, Qt.QueuedConnection)
        self.go(0)

    def key(self, service):
        return (self.slot.currentData(),self.browser.currentData(),service)

    def go(self,index):
        if index==1:
            self.message.setText("Sign-ins stay in the browser profile. Auto Post Engine never asks for your password.")
        self.stack.setCurrentIndex(index)
        self.step.setText(f"Step {index+1} of 3    ·    "+("Workspace","Accounts","Publishing")[index])
        self.meter.setValue((index+1)*100/3)
        self.back.setVisible(index>0)
        self.next.setText("Finish" if index==2 else "Next")
        self.skip.setVisible(index<2)
        for name,(status,action) in self.rows.items():
            ok=self.key(name) in self.verified
            status.setText("Connected" if ok else "Optional")
            action.setText("Check again" if ok else "Sign in")
        self.refresh_summary()

    def refresh_summary(self):
        target=self.destination.currentData()
        self.visibility_row.setVisible(target in ("youtube","both"))
        missing=[name for key,name in (("youtube","YouTube"),("tiktok","TikTok"))
                 if target in (key,"both") and self.key(key) not in self.verified]
        self.summary.setText("Processing only. Videos stay on this computer." if target=="none" else
            ("Sign-in may be requested at upload time for "+" and ".join(missing)+"." if missing else
             "Accounts verified. Start a batch in Queue when you’re ready."))

    def connect_service(self,name):
        if self.session:
            return
        session=getattr(self.owner,name)
        self.cancelled=threading.Event()
        self.session=session
        self.verified.discard(self.key(name))
        self.message.setText("Opening browser…")
        self.back.setEnabled(False)
        self.next.setEnabled(False)
        self.skip.setText("Cancel sign-in")
        for status,action in self.rows.values():
            action.setEnabled(False)
        slot,browser,_=self.key(name)
        self.rows[name][0].setText("Waiting…")

        def sign_in():
            ok=False
            error=""
            try:
                session.close()
                session.reset()
                session.select_profile(slot)
                session.set_browser_preference(browser)
                def report(_,text):
                    if text:
                        self.progress.emit(text)
                ok=(not self.cancelled.is_set() and session.start(report)
                    and not self.cancelled.is_set() and session.ensure_logged_in(report))
                error=session.last_error or "Sign-in was not verified."
            except Exception as exc:
                error=str(exc).splitlines()[0][:180] if str(exc) else "Browser unavailable."
            finally:
                session.close()
                self.login_result.emit(name, bool(ok), error)
        threading.Thread(target=sign_in,daemon=True).start()

    def connected(self,name,ok,error):
        if self.cancelled.is_set() or self.session.cancelled:
            ok,error=False,"Sign-in cancelled."
        if hasattr(self.owner,"bridge") and not self.cancelled.is_set():
            self.owner.bridge.record(name,self.slot.currentData(),self.browser.currentData(),ok)
        self.session.select_profile(self.owner.profile.currentData())
        self.session.set_browser_preference(self.owner.browser_combo.currentData())
        self.session=None
        if ok:
            self.verified.add(self.key(name))
        self.go(1)
        self.message.setText("Sign-in verified. You can connect the other service or continue." if ok else error)
        self.skip.setText("Skip setup")
        self.skip.setEnabled(True)
        self.back.setEnabled(True)
        self.next.setEnabled(True)
        for _,action in self.rows.values():
            action.setEnabled(True)

    def advance(self):
        from gui.app import set_combo_value
        index=self.stack.currentIndex()
        if index<2:
            self.go(index+1)
            return
        for target,source in ((self.owner.profile,self.slot),(self.owner.platform_combo,self.destination),
                              (self.owner.visibility_combo,self.visibility),(self.owner.browser_combo,self.browser)):
            set_combo_value(target,source.currentData())
        self.finish()

    def finish(self):
        self.owner.setup_complete=True
        if not self.owner._save_config():
            self.owner.setup_complete=False
            QMessageBox.warning(self,"Settings not saved","Check folder permissions and try again.")
            return
        self.owner._redraw()
        self.accept()

    def skip_setup(self):
        if self.session:
            self.cancelled.set()
            self.session.cancel()
            self.skip.setEnabled(False)
            self.message.setText("Closing sign-in…")
        else:
            self.finish()

    def reject(self):
        if self.session:
            self.skip_setup()
        else:
            super().reject()
