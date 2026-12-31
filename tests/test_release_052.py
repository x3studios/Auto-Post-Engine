import hashlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from modules import diagnostics, identities, maintenance, processor, transfers
from modules.database import HistoryManager


class ReleaseTests(unittest.TestCase):
    def test_isolated_transfer_pause(self):
        transfers.begin('first')
        transfers.begin('second')
        transfers.pause('first',True)
        transfers.update('first','Downloading',123,'1 MB/s')
        self.assertTrue(transfers.paused('first'))
        self.assertFalse(transfers.paused('second'))
        transfers.update('first','Failed')
        self.assertFalse(transfers.paused('first'))
        transfers.begin('first')
        self.assertEqual(transfers.snapshot()[0]['percent'],0)
        transfers.update('first','Downloaded',100)
        transfers.update('second','Cancelled')

    def test_encoder_cache_and_fallback(self):
        processor.detect_encoder.cache_clear()
        with patch('modules.processor.subprocess.run',side_effect=[Mock(returncode=1),Mock(returncode=0)]) as run:
            for _ in range(2):
                self.assertEqual(processor.detect_encoder('ff1'),'h264_qsv')
            self.assertEqual(run.call_count,2)
        with patch('modules.processor.subprocess.run',side_effect=OSError):
            self.assertEqual(processor.detect_encoder('ff2'),'libx264')

    def test_profile_isolation(self):
        with tempfile.TemporaryDirectory() as d, patch.object(identities,'data_dir',return_value=d):
            root=Path(d,'browser_profiles')
            for name in ['youtube-2','youtube','tiktok-2']:
                (root/name).mkdir(parents=True)
            client=Mock(PROFILE='youtube')
            self.assertRaises(ValueError,identities.sign_out,client,'../')
            identities.sign_out(client,'2')
            self.assertEqual(sorted(f.name for f in root.iterdir()),['tiktok-2','youtube'])

    def test_summary_keeps_totals(self):
        with tempfile.TemporaryDirectory() as d:
            history=HistoryManager(str(Path(d,'history.db')))
            db=history._connect()
            with db:
                db.executemany("INSERT INTO posted_videos(url,date,status) VALUES(?,'2026-12-21 09:00','Posted')",[(str(i),) for i in range(230)])
            db.close()
            rows,total,counts=history.overview('2026-12-20')
            self.assertEqual((len(rows),total,counts),(200,230,{'2026-12-21':230}))

    def test_crash_report_omits_message(self):
        with tempfile.TemporaryDirectory() as d, patch.object(diagnostics,'data_dir',return_value=d):
            try:
                raise RuntimeError('private link')
            except RuntimeError as error:
                diagnostics.report(error)
            raw=Path(d,'.studio','engine-crash.json').read_text()
            self.assertNotIn('private link',raw)
            self.assertEqual(json.loads(raw)['error'],'RuntimeError')

    def test_full_and_incremental(self):
        with tempfile.TemporaryDirectory() as d, patch.object(maintenance,'app_dir',return_value=d), patch.object(maintenance,'data_dir',return_value=d):
            Path(d,'bin').mkdir()
            Path(d,'.studio').mkdir()
            manifest={}
            for name in ('ffmpeg.exe','ffprobe.exe'):
                Path(d,'bin',name).write_bytes(b'media')
                manifest[name]=hashlib.sha256(b'media').hexdigest()
            files={'reuse.json':json.dumps(manifest).encode(),'Setup.exe':b'full','Update.exe':b'patch'}
            files['checks']=''.join(hashlib.sha256(v).hexdigest()+'  '+k+'\n' for k,v in files.items()).encode()
            info=dict(checks='checks',action='check',delta='Update.exe',reuse='reuse.json',name='Setup.exe',url='Setup.exe',version='1')
            def download(name,path,progress):
                Path(path).write_bytes(files[name])
            with patch.object(maintenance,'urlopen',side_effect=lambda name,timeout:io.BytesIO(files[name])), patch.object(maintenance.updater,'download_update',download):
                def result():
                    return Path(maintenance.fetch_install(info,None)).read_bytes()
                self.assertEqual(result(),b'patch')
                Path(d,'bin','ffprobe.exe').write_bytes(b'changed')
                self.assertEqual(result(),b'full')
                files['Setup.exe']=b'corrupt'
                self.assertRaises(ValueError,result)
