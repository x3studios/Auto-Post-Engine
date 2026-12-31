import datetime as dt
import json
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import Mock,patch

os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
from PySide6.QtTest import QTest
from gui import app
from gui.bridge import Bridge
from modules.automation import quiet, choose_date, tags_for, Prefetch
from modules.planner import Planner


class Rules(unittest.TestCase):
    def test_quiet_across_midnight(self):
        prefs=dict(quiet=True,quietStart=22,quietEnd=6)
        for hour in [0,5,6,10,21,22,23]:
            self.assertEqual(quiet(prefs,dt.datetime(2026,1,2,hour)),hour<6 or hour>=22)

    def test_presets(self):
        friday=dt.datetime(2030,1,4)
        for kind,weekday in [('weekends',5),('weekdays',4)]:
            date=choose_date(friday,kind,10,12)
            self.assertEqual(date.weekday(),weekday)
            self.assertTrue(10<=date.hour<12)
        self.assertRaises(ValueError,choose_date,friday,'random',12,11)

    def test_missed(self):
        for mode,state in [('skip','Skipped'),('reschedule','Pending')]:
            plan=Planner(':memory:')
            now=dt.datetime.now()+dt.timedelta(days=1)
            plan.add('https://youtu.be/abc','youtube',now,dict(profile='2'))
            self.assertIsNone(plan.reserve(now+dt.timedelta(minutes=16),mode))
            self.assertEqual(plan.entries()[0]['state'],state)
            plan.db.close()

    def test_hashtag_file(self):
        with tempfile.TemporaryDirectory() as folder:
            tags=Path(folder,'tags.txt')
            tags.write_text('#one\n#two\n#three')
            result=tags_for('#a', '#A #b', tags, 2).split()
            self.assertEqual(len(result),4)
            self.assertEqual(result[:2],['#a','#b'])

    def test_prefetch_matches_metadata(self):
        class Downloader:
            def download_video(self,url,report):
                if url=='slow':time.sleep(.05)
                self.last_title=url
                self.last_tags='#'+url
                return url
            def cancel(self):pass
        with patch('modules.automation.VideoDownloader',Downloader):
            pool=Prefetch(dict(parallel=2,retries=1,queue=['slow','fast']),lambda:True,Mock(),lambda:False)
            try:
                for i in (0,1):
                    name,client=pool.get(i)
                    self.assertEqual(name,client.last_title)
                    self.assertEqual('#'+name,client.last_tags)
            finally:pool.stop()


class StudioTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qt=app.QApplication.instance() or app.QApplication([])

    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root=Path(folder.name)
        for name in ('gui.app','modules.database','modules.downloader','modules.paths','modules.state_manager','modules.maintenance'):
            substitute=patch(name+'.data_dir',return_value=folder.name)
            substitute.start()
            self.addCleanup(substitute.stop)
        self.w=app.MainWindow()
        self.bridge=Bridge(self.w,folder.name,True)
        self.bridge.timer.stop()
        self.addCleanup(self.dispose)

    def dispose(self):
        self.bridge.plan.db.close()
        self.bridge.pool.shutdown()
        del self.w.bridge
        self.w._quit()

    def test_queue_undo_and_metadata(self):
        b=self.bridge
        videos=['https://youtu.be/abcdefghijk','https://youtu.be/bcdefghijkl']
        b.command('add',' '.join(videos))
        b.command('bulk',sources=videos,title='Clip {title}',description='Video {part}',tags='two')
        b.command('delete',sources=videos)
        self.assertFalse(b.current_queue())
        b.command('undo')
        self.assertEqual(b.current_queue(),videos)
        b.snapshot()
        state=json.loads((self.root/'state.json').read_text())
        self.assertFalse(state['options']['awake'])
        self.assertFalse(state['options']['advanced'])
        self.assertEqual(state['edits'][videos[1]]['tags'],'two')
        self.assertEqual(b.plan.get('queue'),videos)
    def test_playlists_pins_and_restore(self):
        b=self.bridge
        first,second='https://youtu.be/abcdefghijk','https://youtu.be/bcdefghijkl'
        b.command('add',first+' '+second)
        b.command('order',sources=[second,first])
        self.assertEqual(b.current_queue(),[second,first])
        b.command('order',sources=[first,first])
        self.assertEqual(b.current_queue(),[second,first])
        b.command('pin',first)
        self.assertEqual(b.current_queue(),[first,second])
        b.command('playlist','Morning',sources=[])
        b.command('delete',sources=[second])
        b.command('loadList','Morning')
        self.assertEqual(b.current_queue(),[first,second])
        self.assertFalse(self.w._busy)
        b.command('delete',sources=[first])
        b.command('delete',sources=[second])
        b.command('restore',first)
        self.assertEqual(b.current_queue(),[first])
        self.assertEqual(b.plan.get('removed'),[second])
        b.command('forgetList','Morning')
        self.assertEqual(b.plan.get('playlists'),{})

    def test_video_settings_are_scoped(self):
        b=self.bridge
        src='https://youtu.be/abcdefghijk'
        b.command('add',src)
        b.command('custom',src,dur=90,platform='both',keep_full=True,quality=500)
        b.command('bulk',sources=[src],title='My clip',description='',tags='#demo')
        self.assertEqual(b.edits[src],dict(dur=90,keep_full=True,title='My clip',description='',tags='#demo'))
        b.command('custom',src,reset=True)
        self.assertEqual(b.edits[src],dict(title='My clip',description='',tags='#demo'))


    def test_watch_waits_until_stable(self):
        b=self.bridge
        b.options['watch']=str(self.root)
        path=self.root/'test.mp4'
        path.write_bytes(b'x')
        now=time.time()+20
        b.monitor(now)
        self.assertFalse(b.current_queue())
        b.monitor(now)
        b.monitor(now)
        self.assertEqual(b.current_queue(),[str(path)])

    def test_pdf_csv_backup(self):
        b=self.bridge
        b.command('export',history=False,pdf=True,days=0,platform='All')
        self.assertTrue(next(self.root.glob('*.pdf')).read_bytes().startswith(b'%PDF'))
        b.command('export',history=True,pdf=False,days=0,platform='All')
        self.assertIn('Source',next(self.root.glob('*.csv')).read_text(encoding='utf-8-sig'))
        from modules.maintenance import archive
        self.assertTrue(Path(archive(False)).is_file())

    def test_partial_upload_stays_held(self):
        w=self.w
        b=self.bridge
        when=dt.datetime.now()+dt.timedelta(days=1)
        key=b.plan.add('https://youtu.be/01234567890','youtube',when,w._job_options())
        source,opts=b.plan.reserve(when)
        w.downloader.download_video=Mock(return_value=__file__)
        w.processor.segment_video=Mock(return_value=['part.mp4'])
        w.youtube.start=Mock(return_value=True)
        w.youtube.ensure_logged_in=Mock(return_value=True)
        w.youtube.upload_video=Mock(return_value=False)
        w._start_batch(feed=opts,scheduled_url=source)
        w._worker.join(10)
        QTest.qWait(100)
        w.youtube.ensure_logged_in.assert_called_once()
        w.youtube.upload_video.assert_called_once()
        self.assertEqual(b.plan.entries()[0]['state'],'Review')
        self.assertIsNone(b.plan.reserve(when+dt.timedelta(days=1)))
        hold=w.db.holds()[0]
        self.assertEqual(w.db.claim(*hold),'Review')
        b.command('resolve',attempt=hold,posted=True)
        self.assertEqual(w.db.claim(*hold),'Posted')
        b.command('resolve',attempt=hold,posted=False)
        self.assertEqual(w.db.claim(*hold),'Posted')
