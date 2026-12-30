import datetime as dt
import os
from pathlib import Path
import subprocess
import tempfile
from unittest import TestCase
from unittest.mock import Mock, patch

import test_release as base
from modules.channels import eligible, matches
from modules.processor import VideoProcessor
from modules.database import HistoryManager
from gui import app
from PySide6.QtTest import QTest


class Processing(TestCase):
    def test_time_and_filters(self):
        feed = dict(enabled=True,due=0,window="12-18",daily=2,count=2,day="2026-12-30")
        self.assertFalse(eligible(feed,dt.datetime(2026,12,30,14)))
        self.assertFalse(eligible(feed,dt.datetime(2026,12,31,18)))
        self.assertTrue(eligible(feed,dt.datetime(2026,12,31,14)))
        filters = dict(include="Cars, news",exclude="adverts",length="short")
        self.assertTrue(matches(dict(title="NEWS",duration=179),filters))
        self.assertFalse(matches(dict(title="Cars and adverts",duration=100),filters))
        self.assertFalse(matches(dict(title="Cars",duration=240),filters))

    def test_encode(self):
        with tempfile.TemporaryDirectory() as root:
            processor=VideoProcessor(root)
            processor.options=dict(layout_mode="crop",thumbnail=True,normalise=True,quality="28")
            source=os.path.join(root,"source.mp4")
            subprocess.run([processor.ffmpeg,"-loglevel","error","-f","lavfi","-i","testsrc2=s=160x120:d=1.2",
                "-f","lavfi","-i","sine=frequency=200:duration=1.2","-shortest",source],check=True)
            parts=processor.segment_video(source,1,True,keep_whole=True)
            self.assertEqual(len(parts),1,processor.last_error)
            self.assertEqual(processor._get_video_info(parts[0])[1:],(720,1280))
            self.assertTrue(Path(parts[0]).with_suffix(".jpg").exists())

    def test_duplicate_migration(self):
        with tempfile.TemporaryDirectory() as root:
            db = HistoryManager(Path(root,"test.db"))
            db.add_entry("a","Video","default",fingerprint="media")
            self.assertTrue(db.has_content("media"))
            self.assertFalse(db.has_content("other"))
            db.clear_history()
            self.assertFalse(db.has_content("media"))


class DesktopTests(TestCase):
    setUpClass = classmethod(base.WindowTests.setUpClass.__func__)
    setUp = base.WindowTests.setUp

    def test_dashboard_search(self):
        w=self.window
        self.assertEqual(w.stack.currentIndex(),4)
        w.db.add_entry("https://example.org/a","Night sky","default",platform="YouTube")
        w._redraw()
        self.assertEqual(w.metrics[0].text(),"1")
        w._search_history()
        w.history_search.setText("sky")
        self.assertIn("Night sky",w.history_output.toPlainText())
        w.history_search.setText("trees")
        self.assertNotIn("Night sky",w.history_output.toPlainText())

    def test_local_import_never_deletes_original(self):
        w=self.window
        source=Path(w.base_dir,"a video.mp4")
        source.write_bytes(b"original")
        part=Path(w.base_dir,"part.mp4")
        part.touch()
        w._import_files([str(source),str(source)])
        self.assertEqual(w.queue_list.count(),1)
        w.autodel_toggle.setChecked(True)
        app.set_combo_value(w.platform_combo,"tiktok")
        w.processor.segment_video=Mock(return_value=[str(part)])
        w.tiktok.upload_video=Mock(return_value=True)
        w._start_batch()
        w._worker.join(5)
        QTest.qWait(100)
        self.assertTrue(source.exists())
        self.assertFalse(part.exists())
        self.assertIn("a video",w.tiktok.upload_video.call_args.args[1])

    def test_review_and_preset(self):
        w=self.window
        w.review.setChecked(True)
        w.source_input.setText("@example")
        w._follow()
        url="https://www.youtube.com/shorts/abcdefghijk"
        w._feed_ready(w.channels[0],url,"")
        self.assertEqual(w.pending,[url])
        self.assertFalse(w.running)
        w._accept_pending()
        self.assertEqual(w.queue_list.item(0).text(),url)
        w.tags_input.setText("#skies")
        with patch("gui.shell.QInputDialog.getText",return_value=("preset",True)):
            w._save_preset()
        w.tags_input.clear()
        w._apply_preset()
        self.assertEqual(w.tags_input.text(),"#skies")

    def test_only_two_publishers(self):
        self.assertEqual(set(app.PLATFORM_LABELS),{"none","tiktok","youtube","both"})
        self.window.url_input.setText("https://vimeo.com/123456 https://example.org/video.mp4")
        self.window._add_to_queue()
        self.assertEqual(self.window.queue_list.count(),2)
