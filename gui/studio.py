"""WinUI command handlers. All writes and UI model changes run on the engine thread."""
import datetime as dt
import os
import queue
import shutil
import time
from pathlib import Path
from modules import maintenance as m, updater, identities
from modules.automation import quiet,choose_date
from modules.paths import app_dir
from modules.update_checks import reserve, remaining, AUTO_SECONDS
from modules.channels import video_key
from gui.shell import MEDIA

DEFAULTS=dict(advanced=False,quiet=False,quietStart=22,quietEnd=7,missed='catch up',parallel=1,
    minimum=0,awake=False,guard=True,watch='',clipboard=False,randomTags=0,originalTags=True,
    channel='stable',idle=False,refresh=False,cleanup=False,bandwidth=0,retries=1,checkSession=True)


def login(client,slot,browser,popup=None):
    client.close()
    client.reset()
    client.select_profile(slot)
    client.set_browser_preference(browser)
    try:
        if client.start(popup=popup) and client.ensure_logged_in():return identities.read(client)
        raise ValueError(client.last_error or 'Not signed in.')
    finally:
        client.close()


class Studio:
    def init_studio(self):
        self.base=Path(self.w.base_dir)
        self.options={**DEFAULTS,**self.plan.get('options',{})}
        marker=self.base/'first-mode.txt'
        if marker.exists():
            self.options['advanced']=marker.read_text().strip()=='1'
            self.plan.set('options',self.options)
            marker.unlink()
        self.linked=queue.Queue()
        self.tasks={}
        self.offer={}
        self.updateText=''
        self.waiting=''
        self.condition=''
        self.override=0
        self.undo=[]
        self.previousSizes={}
        self.next_scan=self.next_metrics=self.next_update=self.next_profiles=0
        self.next_cleanup=self.next_storage=0
        self.next_dependencies=time.time()+30
        self.free=self.savings=self.forecast=0
        self.session=None
        self.last_queue=self.plan.get('queue',[])
        old=self.w.state.load_state()
        if old and old.get('active') and isinstance(old.get('queue'),list) and all(isinstance(x,str) for x in old['queue']) and isinstance(old.get('current_index',0),int):
            self.last_queue=list(dict.fromkeys(self.last_queue+old['queue'][old.get('current_index',0):]))
            self.notice='Interrupted queue recovered. Check the destination before resuming.'
            self.plan.set('queue',self.last_queue)
            self.plan.event('Recovered',self.notice)
            self.w.state.clear_state()
        self.w.queue_list.addItems(self.last_queue)
        self.w._update_queue_buttons()
        self.w.downloader.blocked=lambda:self.w.paused
        self.edits=self.plan.get('edits',{})
        self.playlists=self.plan.get('playlists',{})
        self.removed=self.plan.get('removed',[])
        self.pins=self.plan.get('pins',[])
        self.batch_start=None
        self.network_paused=False
        self.sleep_held=False
        self.network=None
        if os.name=='nt' and not self.smoke:
            from PySide6.QtNetwork import QNetworkInformation
            QNetworkInformation.loadDefaultBackend()
            self.network=QNetworkInformation.instance()
        self.sync_settings()

    def sync_settings(self):
        from gui.app import set_combo_value
        set_combo_value(self.w.rate,self.options['bandwidth'])
        set_combo_value(self.w.retries,self.options['retries'])

    def prepare(self,cfg):
        self.batch_start=time.monotonic()
        self.network_paused=False
        self.w.job_index=0
        self.w.job_total=len(cfg['queue'])
        cfg.update(self.options,tagFile=str(self.base/'hashtags.txt'),rate=self.options['bandwidth'],
                   edits=dict(self.edits) if 'due' not in cfg else {})
        if cfg.get('calendar_id'):cfg['parallel']=1
        cfg['skip']={x for x in cfg['queue'] if cfg['platform']!='none' and x not in cfg['repeat'] and self.w.db.check_exists(x)}

    def blocked(self):
        return bool(self.session or self.waiting or quiet(self.options) or self.hold())

    def hold(self):
        return self.condition if self.options['guard'] and time.time()>self.override else ''

    def submit(self,kind,fn,*args):
        if kind not in self.tasks:self.tasks[kind]=self.pool.submit(fn,*args)

    def check_release(self, automatic=False):
        if any(k in self.tasks for k in ('check','repair','rollback','install')):
            if not automatic:self.notice='An update operation is already running.'
            return
        now=time.time()
        wait=reserve(self.plan,now,automatic)
        if wait:
            if automatic:self.next_update=now+wait
            else:self.notice=f'Check again in {wait} seconds.'
            return
        self.next_update=now+AUTO_SECONDS
        self.offer={}
        self.updateText='Checking for updates…'
        self.submit('check',m.releases,self.options['channel'],'check')

    def fetch_update(self):
        def report(done,total):
            elapsed=max(.1,time.time()-start)
            self.updateText=f'{done/1048576/elapsed:.1f} MB/s · {max(0,total-done)/1048576:.1f} MB left'
        start=time.time()
        self.submit('install',m.fetch_install,dict(self.offer),report)

    def results(self):
        for key,job in list(self.tasks.items()):
            if not job.done(): continue
            del self.tasks[key]
            if key=='login':
                name,slot,browser=self.session
                self.session=None
                self.record(name,slot,browser,not job.exception())
                if not job.exception():
                    profiles=self.plan.get('identities',{})
                    profiles[f'{name} · {slot} · {browser}']=job.result() or {}
                    self.plan.set('identities',profiles)
                    from gui.app import set_combo_value
                    set_combo_value(self.w.profile,slot)
                    set_combo_value(self.w.browser_combo,browser)
                    self.w.setup_complete=True
                    self.w._save_config()
                self.notice='Sign-in verified.' if not job.exception() else 'Sign-in failed. Check the browser and retry.'
                continue
            if job.exception():
                if key in ('check','install','repair','rollback'):
                    self.updateText='Could not verify the release. Check the network and try again.'
                    self.notice=self.updateText
                elif key not in ('audience','versions') and not key.startswith('profile:'):
                    self.notice='Operation failed. Check permissions and available storage.'
                continue
            value=job.result()
            if key.startswith('profile:'):
                self.plan.set(key,value)
            elif key=='audience':
                stats=self.plan.get('audience',{})
                for ident,name,count in value:
                    row=stats.setdefault(ident,dict(name=name,days={}))
                    row['days'][str(dt.date.today())]=count
                self.plan.set('audience',stats)
            elif key=='versions':self.plan.set('versions',value)
            elif key in ('check','repair','rollback'):
                self.offer=value
                self.updateText=(key.title()+' · v'+value['version']+' available') if value else 'No matching release available.'
                if value or key!='check':self.notice=self.updateText
                if value and key=='check' and self.options['idle']: self.fetch_update()
            elif key=='install':
                self.waiting=value
                self.updateText='Verified. Waiting for idle.'
            elif key in ('backup','diagnostics'):
                self.notice='Saved '+value
                if os.name=='nt' and not self.smoke:os.startfile(str(self.base))

    def monitor(self,now):
        if not self.options['watch'] or self.w._busy:return
        folder=Path(self.options['watch'])
        if not folder.is_dir():return
        seen=self.plan.get('watched',{})
        before=len(seen)
        for path in folder.iterdir():
            if path.suffix.lower() not in MEDIA or not path.is_file() or path.is_symlink():continue
            stat=path.stat()
            stamp=[stat.st_size,stat.st_mtime_ns]
            key=str(path)
            if key in seen or not stat.st_size: continue
            if self.previousSizes.get(key)==stamp and stat.st_mtime<now-10:
                if key not in self.current_queue() and not self.w.db.check_exists(key):
                    self.w.queue_list.addItem(key)
                seen[key]=stamp
            self.previousSizes[key]=stamp
        if len(seen)>before:
            self.plan.set('watched',seen)
            self.w._update_queue_buttons()

    def current_queue(self):
        return [self.w.queue_list.item(i).text() for i in range(self.w.queue_list.count())]

    def pulse(self):
        now=time.time()
        w=self.w
        if os.name=='nt' and not self.smoke:
            import ctypes
            awake=bool(self.options['awake'] and w.running and not w.paused)
            if self.sleep_held!=awake:
                ctypes.windll.kernel32.SetThreadExecutionState(0x80000001 if awake else 0x80000000)
                self.sleep_held=awake
            heartbeat=self.root/'alive'
            if not heartbeat.exists() or now-heartbeat.stat().st_mtime>12:
                status=(ctypes.c_ubyte*12)()
                low=ctypes.windll.kernel32.GetSystemPowerStatus(status) and status[0]==0 and status[2]<20
                self.condition='Low battery' if low else 'Metered connection' if self.network and self.network.isMetered() else ''
        self.results()
        if self.waiting and not w._busy and not w._lookup and not self.session:
            if updater.launch_installer(self.waiting,str(Path(app_dir(),'AutoPostEngine.exe'))):w._quit()
            else:self.notice='Could not start installer.'
            self.waiting=''
        while not self.linked.empty():
            url=self.linked.get()
            links=self.plan.get('links','').splitlines()
            if url not in links:self.plan.set('links','\n'.join(links+[url]))
        if self.hold() and w._busy and w.running and not w.paused:
            self.network_paused=True
            w._toggle_pause()
        elif self.network_paused and not self.hold():
            if w.paused:w._toggle_pause()
            self.network_paused=False
        if now>=self.next_storage:
            self.next_storage=now+30
            self.free=round(shutil.disk_usage(self.base).free/1024**3,2)
            temp=Path(w.downloader.temp_dir)
            self.savings=round(sum(p.stat().st_size for p in temp.glob('*') if p.is_file() and not p.is_symlink()
                    and p.stat().st_mtime<now-604800)/1048576,1)
            self.forecast=round(sum(Path(s).stat().st_size*2 for s in self.current_queue()
                                  if not s.startswith('http') and Path(s).is_file())/1024**3,2)
        if self.smoke:return
        if now>=self.next_scan:
            self.next_scan=now+10
            try:self.monitor(now)
            except OSError:self.notice='Watch folder is unavailable.'
        if now>=self.next_cleanup and self.options['cleanup'] and not w._busy:
            self.next_cleanup=now+86400
            w._cleanup()
        if now>=self.next_profiles:
            self.next_profiles=now+86400
            for f in w.channels:self.submit('profile:'+f['url'],m.profile,f['url'])
        if now>=self.next_dependencies and w.auto_update_toggle.isChecked():
            self.next_dependencies=now+AUTO_SECONDS
            self.submit('versions',m.dependencies)
        if now>=self.next_update and w.auto_update_toggle.isChecked():
            self.check_release(automatic=True)
        if now>=self.next_metrics and self.options['refresh'] and self.plan.get('links'):
            self.next_metrics=now+3600
            self.command('analytics',self.plan.get('links'))

    def extra_state(self):
        w=self.w
        eta=''
        if self.batch_start and w._busy:
            elapsed=time.monotonic()-self.batch_start
            done=(w.job_index+max(0,min(100,w.live_bar.value()))/100)/max(1,w.job_total)
            if done>.01 and elapsed>4:eta=f'About {int(elapsed*(1/done-1)/60)+1} min left'
        return dict(playlists=self.playlists,pins=self.pins,removed=self.removed,
            active=getattr(w,'active_source','') if w._busy else '',startup=w.startup.isChecked(),holds=w.db.holds(),options=self.options,offer=self.offer,updateText=self.updateText,versions=self.plan.get('versions',''),
            checkWait=remaining(self.plan.get('lastReleaseCheck',0),time.time()),
            checking='check' in self.tasks,
            first=not w.setup_complete,login=self.session,undo=bool(self.undo),hold=self.hold(),eta=eta,
            free=self.free,forecast=self.forecast,savings=self.savings,audience=self.plan.get('audience',{}),
            video=w._job_options(),browser=w.browser_combo.currentData(),edits=self.edits,activity=w.log_output.toPlainText()[-3000:])

    def extended(self,action,value,args):
        from gui.app import set_combo_value
        w=self.w
        if action in ('playlist','forgetList','loadList','restore','pin','order','custom'):
            if w._busy or w._lookup or self.session:
                self.notice='Wait until the current task finishes.'
                return True
            videos=self.current_queue()
            name=value.strip()[:64]
            if action=='playlist' and name and videos:
                selected=set(args.get('sources') or videos)
                entries=[v for v in videos if v in selected]
                if entries:
                    self.playlists[name]=entries
                    self.notice='Playlist saved.'
            elif action=='forgetList':
                self.playlists.pop(name,None)
            elif action in ('loadList','restore'):
                seen={video_key(v) for v in videos}
                added=0
                for src in self.playlists.get(name,[]) if action=='loadList' else [value]:
                    if action=='restore' and src not in self.removed:continue
                    if video_key(src) in seen:continue
                    if not src.startswith(('http://','https://')) and not Path(src).is_file():continue
                    seen.add(video_key(src))
                    w.queue_list.addItem(src)
                    added+=1
                    if src in self.removed:self.removed.remove(src)
                self.notice=f'Added {added}. Duplicates and missing files skipped.'
            elif action=='custom' and value in videos:
                edit=self.edits.setdefault(value,{})
                for key,allowed in dict(dur=(30,45,60,90,120,180,240,300),quality=(18,23,28),
                                        layout_mode=('fit','crop'),keep_full=(True,False),normalise=(True,False),crop=(True,False)).items():
                    if args.get('reset'):edit.pop(key,None)
                    elif args.get(key) in allowed:edit[key]=args[key]
                self.plan.set('edits',self.edits)
                self.notice='Video options updated.'
            elif action in ('order','pin'):
                order=args.get('sources',videos)
                if sorted(order)!=sorted(videos):
                    self.notice='Queue changed. Refresh the list before reordering.'
                    return True
                if action=='pin' and value in videos:
                    if value in self.pins:self.pins.remove(value)
                    else:self.pins.append(value)
                # Preserve the Qt item and its explicit repeat permission.
                order=sorted(order,key=lambda v:v not in self.pins)
                for i,src in enumerate(order):
                    if videos[i]!=src:
                        at=videos.index(src,i)
                        videos.insert(i,videos.pop(at))
                        w.queue_list.insertItem(i,w.queue_list.takeItem(at))
            for key in ('pins','playlists','removed'):self.plan.set(key,getattr(self,key))
            w._update_queue_buttons()
            return True
        if action=='startup':
            if w.startup.isEnabled():w.startup.setChecked(args['enable'])
            return True
        if action=='resolve':
            if not w._busy:
                w.db.settle(*args['attempt'],args['posted'])
                self.notice='Upload record updated.'
            return True
        if action=='export':
            rows=w.db.get_all_history() if args['history'] else self.plan.get('metrics',[])
            self.notice='Saved '+m.export(rows,**args)
            if os.name=='nt' and not self.smoke: os.startfile(str(self.base))
            return True
        if action=='visibility':
            if w._busy or self.session:
                self.notice='Finish the current task before changing visibility.'
            elif value in ('public','private','unlisted'):
                set_combo_value(w.visibility_combo,value)
                for feed in w.channels:
                    feed['visibility']=value
                w._save_config()
                self.notice='YouTube visibility saved.'
            return True
        if action=='queuePrefs':
            if not w._busy:
                for key,control in [('profile',w.profile),('browser',w.browser_combo)]:
                    set_combo_value(control,args[key])
                w._save_config()
            return True
        if action=='conditions':
            self.condition=value
        elif action=='continue':
            self.override=time.time()+3600
        elif action=='options':
            for k in DEFAULTS:
                if k in args:self.options[k]=args[k]
            self.plan.set('options',self.options)
            if os.name=='nt' and not self.smoke:
                import winreg
                with winreg.CreateKey(winreg.HKEY_CURRENT_USER,r'Software\x3studios\AutoPostEngine') as key:
                    winreg.SetValueEx(key,'Advanced',0,winreg.REG_SZ,str(int(self.options['advanced'])))
            self.sync_settings()
            self.notice='Preferences saved.'
        elif action=='cancelLogin':
            if self.session:getattr(w,self.session[0]).cancel()
        elif action in ('backup','diagnostics'):
            self.submit(action,m.archive,action=='diagnostics')
        elif action=='check':
            self.check_release()
        elif action in ('repair','rollback'):
            if any(k in self.tasks for k in ('check','repair','rollback','install')):
                self.notice='An update operation is already running.'
                return True
            self.offer={}
            self.submit(action,m.releases,self.options['channel'],action)
            self.updateText='Checking releases…'
        elif action=='install':
            if self.offer:self.fetch_update()
        elif action in ('signOut','identity','login','setup','video','bulk','drop','undo','delete','cleanup','rule','unfollow','dismiss','hashtags'):
            if w._busy or w._lookup or self.session:
                self.notice='Wait until the current task finishes.'
                return True
            if action in ('signOut','identity'):
                accounts=self.plan.get('accounts',{})
                if value not in accounts:return True
                profiles=self.plan.get('identities',{})
                service,slot,_=value.split(' · ')
                if action=='identity':
                    info=profiles.setdefault(value,{})
                    info['name']=args['name'].strip()[:80]
                    photo=Path(args.get('photo',''))
                    if photo.is_absolute() and not str(photo).startswith('\\\\') and photo.suffix.lower() in ('.png','.jpg','.jpeg') and photo.is_file():
                        info['avatar']=photo.as_uri()
                    self.notice='Local profile saved.'
                else:
                    try:
                        identities.sign_out(getattr(w,service),slot)
                    except OSError:
                        self.notice='Could not clear this profile. Close its browser and retry.'
                        return True
                    for key in list(accounts):
                        if key.startswith(f'{service} · {slot} · '):
                            accounts.pop(key)
                            profiles.pop(key,None)
                    self.plan.set('accounts',accounts)
                    self.notice='Signed out on this device.'
                self.plan.set('identities',profiles)
            elif action=='login':
                self.session=[value,args['profile'],args['browser']]
                self.submit('login',login,getattr(w,value),args['profile'],args['browser'],args.get('popup'))
                self.notice='Complete sign-in in the small window.'
            elif action=='setup':
                for k,control in [('browser',w.browser_combo),('profile',w.profile)]:
                    set_combo_value(control,args[k])
                w.setup_complete=True
                w._save_config()
                self.notice='Account preferences saved.'
            elif action=='video':
                for k,widget in [('dur',w.duration_combo),('layout_mode',w.layout_mode),('quality',w.quality),('encoder',w.encoder),('throttle',w.throttle_combo)]:
                    set_combo_value(widget,args[k])
                for k,widget in [('crop',w.crop_toggle),('speed',w.speed_toggle),('dedup',w.dedup),('keep_full',w.keep_full),('normalise',w.normalise),('thumbnail',w.thumbnail)]:
                    widget.setChecked(args[k])
                w._save_config()
                self.notice='Video preferences saved.'
            elif action=='bulk':
                for src in args['sources']:
                    if src in self.current_queue():self.edits.setdefault(src,{}).update({k:args[k] for k in ('title','description','tags')})
                self.plan.set('edits',self.edits)
                self.notice='Post details saved.'
            elif action=='drop':
                for src in args['sources']:
                    path=Path(src)
                    if path.is_file() and path.suffix.lower() in MEDIA and src not in self.current_queue():w.queue_list.addItem(src)
            elif action=='delete':
                self.undo=[(i,s) for i,s in enumerate(self.current_queue()) if s in args['sources']]
                self.removed=list(dict.fromkeys([src for _,src in self.undo]+self.removed))[:40]
                self.plan.set('removed',self.removed)
                for i,_ in reversed(self.undo):w.queue_list.takeItem(i)
                self.notice=f'{len(self.undo)} removed from queue.'
            elif action=='undo':
                for i,s in self.undo:
                    if s not in self.current_queue():w.queue_list.insertItem(i,s)
                self.removed=[v for v in self.removed if v not in self.current_queue()]
                self.plan.set('removed',self.removed)
                self.undo=[]
                self.notice='Restored to queue.'
            elif action=='cleanup':
                w._cleanup()
                self.next_storage=0
                self.notice='Removed temporary files older than seven days.'
            elif action=='hashtags':
                path=self.base/'hashtags.txt'
                path.touch(exist_ok=True)
                if os.name=='nt':os.startfile(str(path))
            elif action=='dismiss':w._dismiss_pending()
            else:
                for f in w.channels[:]:
                    if f['url']!=value: continue
                    if action=='unfollow':w.channels.remove(f)
                    else:
                        for key in ('hours','daily','review','profile','visibility','platform','include','exclude','length','window','mode'):
                            if key in args:f[key]=args[key]
                        f['due']=time.time()+f['hours']*3600
                    w._refresh_channels()
                    w._save_config()
            w._update_queue_buttons()
        else:return False
        return True
