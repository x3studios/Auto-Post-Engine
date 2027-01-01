"""Local maintenance, official releases and opt-in account statistics."""
from contextlib import closing
import datetime as dt
import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import zipfile
from pathlib import Path
from urllib.request import Request,urlopen
from modules.paths import app_dir, data_dir, find_binary
from modules import updater


def get(url,headers=None):
    with urlopen(Request(url,headers=headers or {}),timeout=15) as stream:
        return json.load(stream)


def releases(channel,action):
    rows=get(updater.API_URL.removesuffix('/latest')+'?per_page=30')
    current=Path(app_dir(),'VERSION').read_text().strip()
    for release in rows:
        if release['draft'] or (release['prerelease'] and channel!='beta'): continue
        tag=release['tag_name']
        if not re.fullmatch(r'v?\d+\.\d+\.\d+(?:-[\w.]+)?',tag): continue
        version=tag.lstrip('v')
        if action=='repair' and version!=current: continue
        if action=='rollback' and not updater.is_newer(current,version): continue
        if action=='check' and not updater.is_newer(version,current): continue
        assets={a['name']:a['browser_download_url'] for a in release['assets']}
        name=next((k for k in assets if k.lower().endswith('setup.exe')),None)
        if name and 'SHA256SUMS.txt' in assets:
            return dict(delta=assets.get('Update.exe'), reuse=assets.get('reuse.json'),
                        version=version,url=assets[name],name=name,checks=assets['SHA256SUMS.txt'],action=action)
    return {}


def fetch_install(info,progress):
    with urlopen(info['checks'],timeout=15) as stream:
        sums=stream.read(65536).decode().splitlines()
    hashes={r.split()[1]:r.split()[0] for r in sums if len(r.split())==2}
    path=Path(data_dir(),'.studio','verified-'+info['version']+'.exe')

    def download(name,url):
        updater.download_update(url,str(path),progress)
        with path.open('rb') as stream:
            if hashlib.file_digest(stream,'sha256').hexdigest()==hashes.get(name):
                return str(path)
        path.unlink()
        raise ValueError('Installer checksum failed.')

    if info.get('action')=='check' and info.get('delta') and info.get('reuse'):
        try:
            with urlopen(info['reuse'],timeout=15) as stream:
                manifest=stream.read(4096)
            if hashlib.sha256(manifest).hexdigest()==hashes.get('reuse.json') and reusable(json.loads(manifest)):
                return download('Update.exe',info['delta'])
        except (OSError,ValueError,updater.UpdateError):
            pass
    return download(info['name'],info['url'])


def reusable(manifest):
    for name in ('ffmpeg.exe','ffprobe.exe'):
        with Path(app_dir(),'bin',name).open('rb') as stream:
            if not isinstance(manifest,dict) or hashlib.file_digest(stream,'sha256').hexdigest()!=manifest.get(name):
                return False
    return True



def dependencies():
    from importlib.metadata import version
    current=version("yt-dlp")
    latest=get('https://api.github.com/repos/yt-dlp/yt-dlp/releases/latest')['tag_name']
    ff=get('https://api.github.com/repos/FFmpeg/FFmpeg/tags?per_page=100')
    newest=next((r['name'] for r in ff if re.fullmatch(r'n\d+\.\d+(?:\.\d+)?',r['name'])),'unknown')
    tool=subprocess.check_output([find_binary('ffmpeg'),'-version'],creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0),
                                 timeout=10,text=True).split()[2]
    return f'yt-dlp {current}  /  latest {latest}     ·     FFmpeg {tool}  /  upstream {newest}'


def archive(diagnostic):
    root=Path(data_dir())
    stamp=dt.datetime.now().strftime('%Y%m%d-%H%M%S')
    dest=root/(('diagnostics-' if diagnostic else 'backup-')+stamp+'.zip')
    with zipfile.ZipFile(dest,'w',zipfile.ZIP_DEFLATED) as z:
        for name in ['calendar.db','history.db']:
            if not (root/name).exists(): continue
            with closing(sqlite3.connect(root/name)) as db:
                if diagnostic: z.writestr(name+'.txt',str(db.execute('PRAGMA quick_check').fetchone()))
                else:
                    import tempfile
                    with tempfile.TemporaryDirectory() as directory:
                        snapshot=Path(directory)/name
                        copy=sqlite3.connect(snapshot)
                        try:db.backup(copy)
                        finally:copy.close()
                        z.write(snapshot,name)
        if diagnostic:
            for name in ('engine-crash.json','native-crash.json','worker-exit.json'):
                path=root/'.studio'/name
                if path.is_file() and path.stat().st_size<65536:
                    z.write(path,name)
            import platform
            z.writestr('diagnostics.txt',json.dumps(dict(system=platform.platform(),free=shutil.disk_usage(root).free,
                version=Path(app_dir(),'VERSION').read_text(),tools={n:bool(find_binary(n)) for n in ('ffmpeg','ffprobe')})))
        else:
            for name in ['config.json','appearance.txt','hashtags.txt','recovery.json']:
                if (root/name).is_file():z.write(root/name,name)
    return str(dest)


def profile(url):
    import yt_dlp
    with yt_dlp.YoutubeDL(dict(quiet=True,no_warnings=True,extract_flat=True,playlistend=1,socket_timeout=10,retries=1)) as api:
        item=api.extract_info(url,download=False)
        pics=[x for x in item.get('thumbnails') or [] if x.get('url','').startswith('https://') and
              ('avatar' in str(x.get('id','')) or x.get('width') and x.get('width')==x.get('height'))]
        return dict(name=item.get('channel') or item.get('uploader') or item.get('title') or url,
                    verified=bool(item.get('channel_is_verified')),avatar=pics[-1]['url'] if pics else '')


def audience(links):
    from modules.channels import video_key
    rows=[]
    ids=[video_key(link) for link in links.splitlines()]
    key=os.environ.get('APE_YOUTUBE_API_KEY')
    if key and any(i.startswith('yt:') for i in ids):
        base='https://www.googleapis.com/youtube/v3/'
        vids=','.join(i[3:] for i in ids if re.fullmatch(r'yt:[\w-]{11}',i))
        headers={'X-Goog-Api-Key':key}
        payload=get(base+'videos?part=snippet&id='+vids,headers)
        channels=','.join({v['snippet']['channelId'] for v in payload['items']})
        if channels:
            for item in get(base+'channels?part=snippet,statistics&id='+channels,headers)['items']:
                if not item['statistics'].get('hiddenSubscriberCount') and 'subscriberCount' in item['statistics']:
                    rows.append([item['id'],'YouTube · '+item['snippet']['title'],int(item['statistics']['subscriberCount'])])
    if os.environ.get('APE_TIKTOK_TOKEN') and any(i.startswith('tt:') for i in ids):
        try:
            user=get('https://open.tiktokapis.com/v2/user/info/?fields=open_id,display_name,follower_count',
                     {'Authorization':'Bearer '+os.environ['APE_TIKTOK_TOKEN']})['data']['user']
            rows.append([user['open_id'],'TikTok · '+user['display_name'],user['follower_count']])
        except Exception: pass
    return rows


def export(rows,history,pdf,days,platform):
    import csv
    root=Path(data_dir())
    title='History' if history else 'Analytics'
    dest=root/(title+dt.datetime.now().strftime('-%Y%m%d-%H%M%S')+('.pdf' if pdf else '.csv'))
    if history:
        header=['Source','Title','Time','Account','Result','File','Platform']
    else:
        cutoff=dt.date.today()-dt.timedelta(days=days-1)
        rows=[r for r in rows if (platform=='All' or r[0]==platform) and (not days or dt.date.fromisoformat(r[2][:10])>=cutoff)]
        header=['Platform','Title','Published','Views','Likes','Comments','Engagement']
        rows=[list(r)+[f'{100*(r[4]+r[5])/r[3]:.2f}%' if r[3] and None not in r[4:6] else '—'] for r in rows]
    if not pdf:
        with dest.open('w',newline='',encoding='utf-8-sig') as stream:
            writer=csv.writer(stream)
            for row in [header]+rows:
                writer.writerow(["'"+v if isinstance(v,str) and v.lstrip().startswith(('=','+','-','@')) else v for v in row])
    else:
        from reportlab.lib.pagesizes import A4,landscape
        from reportlab.lib.styles import getSampleStyleSheet
        from reportlab.platypus import SimpleDocTemplate,Paragraph,LongTable
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont
        from html import escape
        style=getSampleStyleSheet()['BodyText']
        font=Path(os.environ.get("WINDIR","C:/Windows"),"Fonts","segoeui.ttf")
        if font.exists():
            if "EngineUI" not in pdfmetrics.getRegisteredFontNames():
                pdfmetrics.registerFont(TTFont("EngineUI",str(font)))
            style.fontName="EngineUI"
        style.fontSize=8
        doc=SimpleDocTemplate(str(dest),pagesize=landscape(A4),leftMargin=24,rightMargin=24)
        cells=[[Paragraph(escape(str(v if v is not None else '—')),style) for v in row] for row in [header]+rows]
        doc.build([Paragraph('Auto Post Engine · '+title,getSampleStyleSheet()['Title']),
                   LongTable(cells,colWidths=[doc.width/len(header)]*len(header),repeatRows=1,splitInRow=1)])
    return str(dest)
