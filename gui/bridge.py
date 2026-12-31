"""Adapter between the WinUI process and the existing Qt media worker.
Only the UI thread touches widgets and the schedule database.
"""
import datetime as dt
import json
import logging
import os
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication
from modules import insights, transfers
from modules.paths import find_binary
from modules.planner import Planner


def preview(source, output):
    if source.startswith(('http://','https://')):
        import yt_dlp
        with yt_dlp.YoutubeDL(dict(quiet=True, noplaylist=True, skip_download=True,
                                    socket_timeout=8, retries=0, playlistend=1)) as api:
            item = api.extract_info(source, download=False)
            url = item.get('thumbnail') or ''
            return (url if url.startswith('https://') else '',int(item.get('duration') or 0),item.get('title') or '')
    if Path(source).is_file():
        subprocess.run([find_binary('ffmpeg'),'-loglevel','error','-nostdin','-y','-ss','0.1',
                        '-i',source,'-frames:v','1','-vf','scale=360:-1',str(output)],
                       timeout=15, check=True, creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        try:
            seconds=int(float(subprocess.check_output([find_binary('ffprobe'),'-v','error','-show_entries',
                'format=duration','-of','csv=p=0',source],timeout=8,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))))
        except (ValueError,OSError,subprocess.SubprocessError):seconds=0
        return output.as_uri() if output.exists() else '',seconds,Path(source).stem
    return '',0,''


from gui.studio import Studio
from modules.destinations import destination
from modules.automation import choose_date
from modules import maintenance
class Bridge(Studio):
    def __init__(self, window, root, smoke=False):
        # Keep the marker alive through Python shutdown, including tray mode.
        # Windows closes the process handle automatically when the worker exits.
        if os.name == 'nt':
            import ctypes
            create = ctypes.WinDLL('kernel32', use_last_error=True).CreateMutexW
            create.argtypes = (ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p)
            create.restype = ctypes.c_void_p
            self.worker_marker = create(None, 0, r'Local\x3studios.AutoPostEngine.Worker')
        self.w = window
        self.root = Path(root)
        self.smoke = smoke
        self.plan = Planner(Path(window.base_dir)/'calendar.db')
        self.pool = ThreadPoolExecutor(max_workers=2)
        self.futures = {}
        self.images = {}
        self.details = {}
        self.notice = ''
        self.toast = ''
        self.restore = 0
        self.previous = None
        self.next_refresh = self.next_snapshot = 0
        self.locked = False
        window.bridge = self
        self.timer = QTimer(window)
        self.timer.timeout.connect(self.tick)
        self.timer.start(200)
        self.init_studio()
        if not smoke:
            QTimer.singleShot(0,self.tick)
        if smoke:
            window.scheduler.stop()

    def record(self, service, slot, browser, ok):
        accounts = self.plan.get('accounts',{})
        key = f'{service} · {slot} · {browser}'
        if ok:
            accounts[key] = dt.datetime.now().strftime('%d %b %H:%M')
        else:
            accounts.pop(key,None)
        self.plan.set('accounts',accounts)

    def complete(self, summary, text):
        w = self.w
        if self.batch_start and not any(summary[k] for k in ('failed','crashed','stopped')):
            seconds=(time.monotonic()-self.batch_start)/max(1,getattr(w,'job_total',1))
            samples=self.plan.get('jobTimes',[])
            self.plan.set('jobTimes',(samples+[round(seconds)])[-12:])
        self.toast = str(time.time_ns())+'|'+text if w.notifications.isChecked() else ''
        if self.toast and w.tray and not (self.root/'alive').exists():
            w.tray.showMessage('Auto Post Engine',text)
        self.plan.event('Failed' if summary['failed'] or summary['crashed'] else
                        'Stopped' if summary['stopped'] else 'Finished',text)
        for name in ('youtube','tiktok'):
            session = getattr(w,name)
            if session.is_logged_in:
                self.record(name,session.slot,w.browser_combo.currentData(),True)

    def tick(self):
        if self.locked:
            return
        self.locked = True
        try:
            w = self.w
            if not self.root.exists() or (not w.background.isChecked() and not w._busy and
                    time.time()-self.root.stat().st_mtime>90 and (
                    not (self.root/'alive').exists() or time.time()-(self.root/'alive').stat().st_mtime>90)):
                w._quit()
                return
            if QApplication.activeModalWidget():
                return
            commands = sorted(self.root.glob('*.cmdjson'))
            for file in commands:
                request = json.loads(file.read_text(encoding='utf-8-sig'))
                file.unlink()
                if request["action"] not in ("conditions","queuePrefs"): self.notice = ""
                self.command(**request)
            if time.monotonic()<self.next_refresh and not commands:
                return
            self.next_refresh = time.monotonic()+1
            self.pulse()
            if not self.smoke and not self.blocked() and not w._busy and not w._lookup and not QApplication.activeModalWidget():
                pending = self.plan.reserve(dt.datetime.now(),self.options["missed"])
                if pending:
                    source,opts = pending
                    w._start_batch(feed=opts,scheduled_url=source)
                    if not w._busy:
                        self.plan.finish(opts['calendar_id'],False)
            now=time.monotonic()
            if commands or w._busy or self.tasks or self.futures or self.session or now>=self.next_snapshot or self.notice!=getattr(self,'last_notice',None):
                self.snapshot()
                self.last_notice=self.notice
                self.next_snapshot=now+(1 if w._busy or self.tasks or self.futures else 5)
        except Exception as exc:
            logging.exception('Desktop command failed')
            self.notice = str(exc)[:200]
        finally:
            self.locked = False

    def command(self, action, value='', **args):
        from gui.app import set_combo_value
        w = self.w
        if action=='exit':
            w._quit()
        elif self.extended(action,value,args):
            return
        elif action=='transferPause':
            transfers.pause(value,args['paused'])
        elif action=='pause':
            if self.hold():self.notice='Download paused. Choose Continue or change automation preferences.'
            elif w._busy: w._toggle_pause()
        elif action=='stop':
            if w._busy: w._stop()
        elif action=='settings':
            for key in ('youtube','tiktok'):
                self.plan.set(key,max(1,min(100,int(args[key]))))
            for key,control in [('tray',w.background),('notify',w.notifications),('update',w.auto_update_toggle)]:
                control.setChecked(args[key])
            w._save_config()
            self.notice='Preferences saved.'
        elif action=='move':
            self.plan.change(int(value),dt.date.fromisoformat(args['day']))
        elif action=='cancel':
            self.plan.change(int(value))
        elif action=='schedule':
            opts=w._job_options()
            opts.update(profile=args['profile'],visibility=w.visibility_combo.currentData())
            for key in ('title','description'):
                if '{title}' not in opts[key]: opts[key]=''
            when=choose_date(dt.datetime.fromisoformat(args['when']),args.get('preset','custom'),int(args.get('start',0)),int(args.get('end',24)))
            opts.update(self.edits.get(value,{}))
            self.plan.add(value,args['target'],when,opts,int(args['jitter']))
            self.notice='Scheduled. Keep Auto Post Engine running for automatic posting.'
        elif action=='analytics':
            if 'analytics' not in self.futures:
                self.plan.set('links',value)
                self.submit('audience',maintenance.audience,value)
                self.futures['analytics']=self.pool.submit(insights.fetch,value)
                self.notice='Refreshing platform metrics…'
        elif action=='preview':
            self.thumbnail(value)
        elif w._busy or w._lookup or self.session:
            self.notice='Wait for the active task to finish.'
        elif action=='add':
            w.url_input.setText(value)
            w._add_to_queue()
        elif action in ('run','retryDownload'):
            slot=w.profile.currentData()
            current=destination(self.plan.get('accounts',{}),slot,w.browser_combo.currentData())
            if value!=current or args['profile']!=slot:
                self.notice='Accounts changed. Check the destination and start again.'
                return
            if self.hold() or (value!='none' and self.blocked()):
                self.notice='Waiting for quiet hours or download restrictions to end.'
                return
            set_combo_value(w.platform_combo,value)
            set_combo_value(w.profile,args['profile'])
            if action=='retryDownload':
                source=args['source']
                if source in self.current_queue() and any(t['source']==source and t['status'] in ('Failed','Cancelled') for t in transfers.snapshot()):
                    w._start_batch(retry_source=source)
                else:self.notice='This download is no longer waiting in the queue.'
            elif w.queue_list.count(): w._start_batch()
            else: self.notice='Add a video first.'
        elif action in ('remove','top'):
            for i in range(w.queue_list.count()):
                if w.queue_list.item(i).text()==value:
                    entry=w.queue_list.takeItem(i)
                    if action=='top': w.queue_list.insertItem(0,entry)
                    w._update_queue_buttons()
                    break
        elif action=='follow':
            from modules.channels import channel_url
            url=channel_url(value)
            if any(f['url']==url for f in w.channels): raise ValueError('Already following.')
            feed=w._new_feed(url)
            feed.update(visibility=w.visibility_combo.currentData(),mode=args['mode'],hours=int(args['hours']),platform=args['target'],review=True)
            w.channels.append(feed)
            self.submit('profile:'+url,maintenance.profile,url)
            w._refresh_channels()
            w._save_config()
            self.notice='Following. Review new videos before posting.'
        elif action=='toggle':
            for i,f in enumerate(w.channels):
                if f['url']==value:
                    w.following.setCurrentRow(i)
                    f['enabled']=not f['enabled']
                    if f['enabled']:f['due']=time.time()+f['hours']*3600
                    w._refresh_channels()
                    w._save_config()
                    break
        elif action=='accept':
            w._accept_pending()

    def thumbnail(self,source):
        if source not in self.futures:
            self.futures[source]=self.pool.submit(preview,source,self.root/(str(time.time_ns())+'.jpg'))

    def snapshot(self):
        w=self.w
        for key,task in list(self.futures.items()):
            if not task.done(): continue
            del self.futures[key]
            if key=='analytics':
                if task.exception():
                    error=task.exception()
                    self.notice=str(error) if type(error)==ValueError else 'Metrics unavailable. Check API permissions and links.'
                else:
                    self.plan.set('metrics',task.result())
                    self.plan.set('refreshed',dt.datetime.now().strftime('%d %b %H:%M'))
                    self.notice='Metrics updated.'
            else:
                image,seconds,title=task.result() if not task.exception() else ('',0,'')
                self.images[key]=image
                self.details[key]=dict(seconds=seconds,title=title)
                if not self.images[key]: self.notice='No preview available for this video.'
        queue=[w.queue_list.item(i).text() for i in range(w.queue_list.count())]
        if self.last_queue!=queue:
            self.plan.set('queue',queue)
            self.last_queue=queue
        for source in queue[:20]:
            if source not in self.images and not source.startswith(('https://','http://')):
                self.thumbnail(source)
        today=dt.date.today()
        week=[str(today-dt.timedelta(days=n)) for n in range(6,-1,-1)]
        history,posted,counts=w.db.overview(week[0])
        recent=[r[5] for r in history[:8] if r[5] and os.path.isfile(r[5])]
        for src in recent:
            if src not in self.images:self.thumbnail(src)
        keep=set(queue+recent)
        for src in self.images.keys()-keep:
            self.images.pop(src,None)
            self.details.pop(src,None)
        samples=self.plan.get('jobTimes',[])
        metrics=self.plan.get('metrics',[])
        events=list(self.plan.db.execute('SELECT stamp,status,detail FROM events ORDER BY id DESC LIMIT 100'))
        accounts=self.plan.get("accounts",{})
        state=dict(average=round(sum(samples)/len(samples)) if samples else 0,week={day:counts.get(day,0) for day in week},
                   details={s:self.details[s] for s in queue if s in self.details},queue=queue,images={s:self.images[s] for s in queue+recent if s in self.images},
                   busy=w._busy,paused=w.paused,status=w.status_text.text(),percent=w.live_pct.text(),
                   history=history[:200],events=events,posted=posted,
                   failed=self.plan.db.execute("SELECT count(*) FROM events WHERE status='Failed'").fetchone()[0],
                   transfers=transfers.snapshot(),identities=self.plan.get('identities',{}),accounts=accounts,restore=self.restore,toast=self.toast,
                   jobs=self.plan.entries(),youtube=self.plan.get('youtube',3),tiktok=self.plan.get('tiktok',3),
                   feeds=[dict(details=self.plan.get('profile:'+f['url'],{}),rule=f,url=f['url'],enabled=f['enabled'],target=f['platform'],mode=f['mode'],
                          due=dt.datetime.fromtimestamp(f['due']).strftime('%Y-%m-%d %H:%M')) for f in w.channels],
                   pending=w.pending,metrics=metrics,highlights=insights.highlights(metrics),
                   links=self.plan.get('links',''),refreshed=self.plan.get('refreshed',''),
                   notify=w.notifications.isChecked(),tray=w.background.isChecked(),hasTray=bool(w.tray),
                   update=w.auto_update_toggle.isChecked(),notice=self.notice,
                   profile=w.profile.currentData(),visibility=w.visibility_combo.currentData(),
                   target=destination(accounts,w.profile.currentData(),w.browser_combo.currentData()))
        state.update(self.extra_state())
        data=json.dumps(state)
        if data!=self.previous:
            tmp=self.root/'state.tmp'
            tmp.write_text(data,encoding='utf-8')
            os.replace(tmp,self.root/'state.json')
            self.previous=data
