"""Offline, isolated queue, recovery and media test for development and packaged Windows."""
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time


def test(home,exe):
    root=home/'.studio'
    root.mkdir(exist_ok=True)
    media=home/'local clip.mp4'
    ffmpeg=home/'bin/ffmpeg.exe' if os.name=='nt' else 'ffmpeg'
    subprocess.run([ffmpeg,'-loglevel','error','-y','-f','lavfi','-i','color=blue:size=320x240:rate=24','-t','1','-c:v','libx264',media],check=True)
    environment=os.environ.copy()
    for key in ['APE_YOUTUBE_API_KEY','APE_TIKTOK_TOKEN']:environment.pop(key,None)
    def launch():
        (root/'state.json').unlink(missing_ok=True)
        return subprocess.Popen([exe,'--bridge',root],cwd=home,env=environment)
    def wait(predicate):
        until=time.monotonic()+45
        state={}
        while time.monotonic()<until:
            assert app.poll() is None,app.returncode
            try:state=json.loads((root/'state.json').read_text(encoding='utf-8'))
            except (OSError,ValueError):pass
            if state and predicate(state):return state
            time.sleep(.1)
        raise AssertionError(str(state)[:2000])
    def send(action,value='',**data):
        p=root/str(time.time_ns())
        p.write_text(json.dumps(dict(action=action,value=value,**data)),encoding='utf-8')
        p.replace(p.with_suffix('.cmdjson'))
    (home/'config.json').write_text('{"auto_update":false,"encoder":"libx264","crop":false}')
    app=launch()
    try:
        wait(lambda x:x['target']=='none')
        send('drop',sources=[str(media)])
        wait(lambda x:x['queue']==[str(media)])
        send('delete',sources=[str(media)])
        wait(lambda x:x['undo'])
        send('undo')
        wait(lambda x:x['queue']==[str(media)])
        send('analytics')
        first=wait(lambda x:'Missing credentials' in x['notice'])
        send('analytics')
        wait(lambda x:x.get('noticeId',0)>first['noticeId'] and 'Missing credentials' in x['notice'])
        app.kill()
        app.wait(15)
        with sqlite3.connect(home/'calendar.db') as db:
            db.execute("""INSERT INTO jobs(source,identity,target,due,options,state) VALUES('offline','offline','youtube','2026-01-01 12:00:00','{"profile":"default"}','Running')""")
        db.close()
        app=launch()
        wait(lambda x:x['queue']==[str(media)] and x['jobs'][0]['state']=='Review')
        send('run','none',profile='default')
        result=wait(lambda x:not x['busy'] and x['history'] and not x['queue'])
        assert result['history'][0][4]=='Processed'
        assert Path(result['history'][0][5]).is_file()
        assert media.exists()
        send('export',pdf=True,history=True,days=0,platform='All')
        wait(lambda x:'Saved ' in x['notice'] and x['notice'].endswith('.pdf'))
        send('exit')
        assert app.wait(20)==0
        print('PASS: queue, undo, repeated missing credentials, forced termination, recovery, FFmpeg, history, PDF, shutdown')
    finally:
        if app.poll() is None:app.kill();app.wait()


if __name__=='__main__':
    if len(sys.argv)>1:
        home=Path(sys.argv[1]).resolve()
        test(home,home/'Engine.exe')
    else:
        with tempfile.TemporaryDirectory() as tmp:
            home=Path(tmp)
            shutil.copytree('modules',home/'modules')
            shutil.copy('media_service.py',home)
            test(home,Path('engine/target/debug/Engine').resolve())
