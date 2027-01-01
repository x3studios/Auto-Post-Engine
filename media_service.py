"""Isolated provider, FFmpeg and report integrations. Rust owns the queue and schedule."""
import datetime as dt
import hashlib
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from modules import maintenance, insights, identities, transfers, diagnostics
from modules.paths import app_dir, data_dir, find_binary
from modules.channels import video_key, short_form, channel_url, select_video
from modules.database import HistoryManager
from modules.automation import Prefetch, quiet, tags_for
from modules.metadata import with_tags, resolve_title, make_caption, part_title
from modules.processor import VideoProcessor

base = Path(data_dir())
output = sys.stdout
lock = threading.Lock()
stopped = threading.Event()
paused = guard = False
clients = {}
pool = processor = signing_in = None
config = {}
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


def emit(op,result=None,error=''):
    with lock:
        output.write(json.dumps(dict(op=op,result=result,error=error),allow_nan=False)+'\n')
        output.flush()


def progress(message,percent):
    emit('progress',dict(status=message,percent=f'{int(percent)}%',transfers=transfers.snapshot()))


def session(service,slot,browser,visibility='public'):
    from modules.youtube_uploader import YouTubeUploader
    from modules.uploader import TikTokUploader
    client=YouTubeUploader(browser,visibility) if service=='youtube' else TikTokUploader(browser)
    client.select_profile(slot)
    return client


def account(op,q):
    global signing_in
    key=q['value']
    if op=='identity':
        info=dict(name=q['name'].strip()[:80])
        photo=Path(q.get('photo',''))
        if photo.is_absolute() and not str(photo).startswith('\\\\') and photo.suffix.lower() in ('.png','.jpg','.jpeg') and photo.is_file():
            info['avatar']=photo.as_uri()
        return dict(key=key,identity=info)
    if op=='signOut':
        service,slot,browser=key.split(' · ')
        identities.sign_out(session(service,slot,browser),slot)
        return f'{service} · {slot} · '
    slot,browser=q['profile'],q['browser']
    signing_in=client=session(key,slot,browser)
    try:
        if not client.start(popup=q.get('popup')) or not client.ensure_logged_in():
            raise ValueError('No credentials saved. Sign in using the provider window.')
        return dict(key=f'{key} · {slot} · {browser}',profile=slot,browser=browser,identity=identities.read(client))
    finally:
        client.close()
        signing_in=None


def running():
    return not stopped.is_set()


def wait(post=False):
    while paused or guard or (post and quiet(config)):
        if stopped.wait(.25):
            break
    if stopped.is_set():
        raise ValueError('Stopped.')


def begin(cfg):
    global processor,pool,config
    config=cfg
    cfg['rate']=cfg.get('bandwidth',0)
    cfg['parallel']=min(4,max(1,cfg['parallel']))
    cfg['retries']=min(2,max(0,cfg['retries']))
    cfg['skip']=set()
    processor=VideoProcessor()
    pool=Prefetch(cfg,running,progress,lambda:paused or guard)
    for target in ('youtube','tiktok'):
        if cfg['platform'] in ('both',target):
            client=clients[target]=session(target,cfg['profile'],cfg['browser'],cfg['visibility'])
            if cfg['scheduled'] and cfg['checkSession'] and not (client.start() and client.ensure_logged_in()):
                raise ValueError('Sign-in failed. Reconnect the account before retrying.')


def end():
    global pool,processor
    if pool:
        pool.stop()
    for client in clients.values():
        client.close()
    clients.clear()
    pool=processor=None


def item(i):
    src=config['queue'][i]
    cfg={**config,**config.get('edits',{}).get(src,{})}
    db=HistoryManager()
    platform=cfg['platform']
    slot=cfg['profile']
    wait()
    if shutil.disk_usage(base).free<cfg['space']*2**30:
        raise ValueError('Insufficient free space. Check Settings.')
    local=Path(src).is_file() if not src.startswith(('https://','http://')) else False
    if local:
        path,title,tags=src,Path(src).stem,''
    else:
        path,client=pool.get(i)
        if not path:
            raise ValueError('Download failed. Retry from Queue.')
        title,tags=client.last_title,client.last_tags
    wait()
    fingerprint=''
    if cfg['dedup']:
        with open(path,'rb') as stream:
            fingerprint=hashlib.file_digest(stream,'sha256').hexdigest()
        if db.has_content(fingerprint,platform if cfg['scheduled'] else None):
            raise ValueError('Identical video already in History. Skipped.')
    tags=tags_for(cfg['tags'],tags if cfg['originalTags'] else '',base/'hashtags.txt',cfg['randomTags'])
    title=resolve_title(title,cfg['title'])
    processor.options=cfg
    parts=processor.segment_video(path,cfg['dur'],cfg['crop'],cfg['speed'],
        progress_callback=lambda p,m:progress(m,30+(p or 0)*.4),keep_whole=cfg['keep_full'] or short_form(src))
    if not parts:
        raise ValueError('Processing failed. Check the input video and FFmpeg.')
    links=[]
    for part_no,part in enumerate(parts,1):
        for target,uploader in clients.items():
            wait(True)
            attempt=(video_key(src),target,slot,part_no)
            state=db.claim(*attempt)
            if state=='Posted':
                continue
            if state!='New':
                raise ValueError('Check the uncertain upload in History before retrying.')
            def report(p,m):
                progress(m,70+30*(part_no-1+(p or 0)/100)/len(parts))
            if target=='youtube':
                label=f'Part {part_no}/{len(parts)}' if len(parts)>1 else 'Video'
                desc=cfg['description'].replace('{title}',title).replace('{part}',label)
                ok=uploader.upload_video(part,part_title(title,part_no,len(parts),100),with_tags(desc,tags),progress_callback=report)
            else:
                ok=uploader.upload_video(part,make_caption(title,part_no,len(parts),tags),progress_callback=report)
            if not ok:
                raise ValueError('Upload failed. Check the destination and review History.')
            db.settle(*attempt,True)
            if getattr(uploader,'published_url',''):
                links.append(uploader.published_url)
    wait()
    delete=clients and cfg['autodel']
    if not db.add_entry(src,title,slot,'Posted' if clients else 'Processed','' if delete else str(parts[0]),
                        ' + '.join('YouTube' if x=='youtube' else 'TikTok' for x in clients),fingerprint):
        raise ValueError('History could not be saved. Check the destination.')
    if delete:
        for part in parts:
            processor._safe_remove(part)
        if not local:
            processor._safe_remove(path)
    progress('Video completed.',100)
    return dict(links=links)


def handle(op,d):
    if op=='begin':
        try:
            return begin(d)
        except Exception:
            end()
            raise
    if op=='item':return item(d)
    if op=='end':return end()
    if op in ('login','signOut','identity'):return account(op,d)
    if op.startswith('preview:'):
        return preview(d,base/'.studio'/(hashlib.sha256(d.encode()).hexdigest()+'.jpg'))
    if op.startswith('profile:'):return maintenance.profile(d)
    if op=='follow':
        return dict(url=channel_url(d['value']),hours=int(d['hours']),mode=d['mode'],platform=d['target'],
                    enabled=True,due=time.time()+int(d['hours'])*3600,review=True,daily=0,length='all',window='any')
    if op=='channel':
        f,queue,pending,dismissed=d
        seen={video_key(x) for x in queue+pending+HistoryManager().scheduled_history()}|set(dismissed)
        return dict(url=f['url'],video=select_video(f['url'],f['mode'],seen,f))
    if op=='analytics':
        rows=insights.fetch(d)
        try:audience=maintenance.audience(d)
        except Exception:audience=[]
        return dict(metrics=rows,highlights=insights.highlights(rows),audience=audience)
    if op=='versions':return maintenance.dependencies()
    if op=='release':return maintenance.releases(*d)
    if op=='install':
        installer=maintenance.fetch_install(d,lambda done,total:emit('progress',dict(updateText=f'{done/1048576:.1f} / {total/1048576:.1f} MB')))
        if not maintenance.updater.launch_installer(installer,str(Path(app_dir(),'AutoPostEngine.exe'))):
            raise ValueError('Update launch failed.')
        return True
    if op=='hashtags':
        path=base/'hashtags.txt'
        path.touch(exist_ok=True)
        os.startfile(str(path))
        return
    if op in ('storage','cleanup'):
        size=0
        for p in (base/'downloads'/'temp').glob('*'):
            if p.is_file() and not p.is_symlink() and p.stat().st_mtime<time.time()-604800:
                if op=='cleanup' or d is True:p.unlink()
                else:size+=p.stat().st_size
        return round(size/1048576,1)
    if op in ('registry','startup','advanced'):
        import winreg
        if op=='advanced':
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER,r'Software\x3studios\AutoPostEngine') as reg:
                winreg.SetValueEx(reg,'Advanced',0,winreg.REG_SZ,str(int(d)))
            return
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER,r'Software\Microsoft\Windows\CurrentVersion\Run') as reg:
            if op=='startup':
                if d['enable']:winreg.SetValueEx(reg,'AutoPostEngine',0,winreg.REG_SZ,'"'+str(Path(app_dir(),'AutoPostEngine.exe'))+'" --tray')
                else:
                    try:winreg.DeleteValue(reg,'AutoPostEngine')
                    except FileNotFoundError:pass
            try:return bool(winreg.QueryValueEx(reg,'AutoPostEngine')[0])
            except FileNotFoundError:return False
    if op=='export':
        rows=HistoryManager().get_all_history() if d['history'] else d['metrics']
        path=maintenance.export(rows,d['history'],d['pdf'],d['days'],d['platform'])
    elif op in ('backup','diagnostics'):path=maintenance.archive(op=='diagnostics')
    else:raise ValueError('Unknown media request.')
    if os.name=='nt':os.startfile(str(base))
    return path


def process(op,d):
    try:emit(op,handle(op,d))
    except Exception as exc:
        diagnostics.report(exc)
        message=str(exc)[:220] if isinstance(exc,ValueError) else 'Operation failed. Check permissions and network access.'
        if op=='login':message='Sign-in failed. No credentials saved. Reconnect in Accounts.'
        emit(op,error=message)


def updates():
    last=[]
    while True:
        time.sleep(.35)
        current=transfers.snapshot()
        if current!=last:
            emit('progress',dict(transfers=current))
            last=current


def cancel():
    stopped.set()
    for client in [processor,signing_in,*clients.values()]:
        if client:client.cancel()
    if pool:
        for client,_ in list(pool.jobs.values()):client.cancel()


def main():
    global guard,paused
    sys.stdout=sys.stderr
    threading.Thread(target=updates,daemon=True).start()
    with ThreadPoolExecutor(max_workers=4) as workers:
        for line in sys.stdin.buffer:
            q=json.loads(line)
            op=q['op']
            if op=='pause':paused=q['paused']
            elif op=='guard':guard=q['paused']
            elif op=='transferPause':transfers.pause(q['source'],q['paused'])
            elif op=='cancelLogin':
                if signing_in:signing_in.cancel()
            elif op=='stop':cancel()
            else:
                if op=='begin':
                    stopped.clear()
                    paused=guard=False
                workers.submit(process,op,q.get('data'))
        cancel()
    end()


if __name__=='__main__':main()
