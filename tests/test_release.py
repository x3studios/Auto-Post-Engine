import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtTest import QTest
from gui import app
from modules.metadata import make_caption, resolve_title
from modules.channels import channel_url, select_video, video_key, short_form
from modules.processor import VideoProcessor
from modules.uploader import TikTokUploader


class PipelineTests(unittest.TestCase):
    def test_metadata(self):
        self.assertEqual(resolve_title(" A ", "  "), "A")
        self.assertEqual(resolve_title("A", "B"), "B")
        self.assertEqual(make_caption("Test #Fun", 2, 4, "fun #wow #WOW"),
                         "Test #Fun (Part 2/4) #wow")

    def test_real_segments_do_not_collide(self):
        with tempfile.TemporaryDirectory() as root:
            processor = VideoProcessor(root)
            paths = []
            for color in ("red", "blue"):
                source = str(Path(root, "Same title " * 4 + color + ".mp4"))
                subprocess.run([processor.ffmpeg, "-loglevel", "error", "-f", "lavfi",
                                "-i", f"color={color}:s=160x120:d=1.48", source], check=True)
                parts = processor.segment_video(source, 1, False)
                self.assertEqual(len(parts), 2, processor.last_error)
                paths.extend(parts)
            whole = processor.segment_video(source, 1, False, keep_whole=True)
            self.assertEqual(len(whole), 1)
            self.assertGreater(processor._get_video_info(whole[0])[0], 1.3)
            self.assertEqual(len(set(paths)), 4)
            self.assertNotEqual(Path(paths[0]).read_bytes(), Path(paths[2]).read_bytes())

    @patch("modules.uploader.time.sleep")
    def test_post_only_verified_caption(self, sleep):
        uploader = TikTokUploader()
        uploader.driver = driver = Mock()
        uploader.ensure_logged_in = Mock(return_value=True)
        uploader.sleep = Mock()
        button, editor = Mock(), Mock()
        button.text = "Post"
        editor.tag_name = "div"
        uploader.wait_for_any = lambda selectors, **kw: button if "post-button" in selectors[0] else editor
        driver.find_elements.return_value = [Mock()]
        editor.get_property.return_value = "wrong title"
        self.assertFalse(uploader.upload_video(__file__, "right title"))
        button.click.assert_not_called()
        editor.get_property.return_value = "right title"
        self.assertTrue(uploader.upload_video(__file__, "right title"))
        button.click.assert_called_once()


class WindowTests(unittest.TestCase):
    def test_setup_skip_and_sections(self):
        w=self.window
        self.assertFalse(w.setup_complete)
        wizard=app.SetupWizard(w)
        wizard.show()
        wizard.skip.click()
        self.assertTrue(w.setup_complete)
        w.setup_complete=False
        w._load_config()
        self.assertTrue(w.setup_complete)
        with patch.object(w,"open_setup") as launch, patch.object(w,"_check_recovery"):
            w.begin_session()
            launch.assert_not_called()
        for i in range(4):
            w.queue_sections.group.button(i).click()
            self.assertEqual([j for j,p in enumerate(w.queue_sections.panels)
                              if not p.isHidden()],[i])

    def test_setup_verified_by_slot(self):
        w=self.window
        wizard=app.SetupWizard(w)
        wizard.show()
        app.set_combo_value(wizard.slot,"2")
        wizard.next.click()
        for name in ("youtube","tiktok"):
            with patch.object(w,name) as session:
                session.cancelled=False
                session.last_error=None
                session.start.return_value=session.ensure_logged_in.return_value=True
                wizard.rows[name][1].click()
                for i in range(100):
                    QTest.qWait(10)
                    if wizard.session is None:
                        break
                session.select_profile.assert_any_call("2")
                session.upload_video.assert_not_called()
                self.assertIn(wizard.key(name),wizard.verified)
        wizard.back.click()
        app.set_combo_value(wizard.slot,"3")
        wizard.next.click()
        self.assertEqual(wizard.rows["youtube"][0].text(),"Optional")
        wizard.next.click()
        app.set_combo_value(wizard.destination,"both")
        self.assertFalse(wizard.visibility_row.isHidden())
        self.assertIn("YouTube and TikTok",wizard.summary.text())
        wizard.next.click()
        self.assertEqual(w.profile.currentData(),"3")
        self.assertEqual(w.platform_combo.currentData(),"both")
        self.assertTrue(w.setup_complete)

    def test_cancel_setup_sign_in(self):
        import threading
        w=self.window
        wizard=app.SetupWizard(w)
        wizard.show()
        wizard.next.click()
        with patch.object(w,"youtube") as session:
            gate=threading.Event()
            session.start.side_effect=lambda report:gate.wait(2)
            session.last_error=None
            session.cancelled=False
            wizard.rows["youtube"][1].click()
            wizard.skip.click()
            gate.set()
            for i in range(100):
                QTest.qWait(10)
                if wizard.session is None:
                    break
            self.assertIsNone(wizard.session)
            self.assertFalse(wizard.verified)
            session.ensure_logged_in.assert_not_called()
            self.assertTrue(wizard.next.isEnabled())
        wizard.reject()
        self.assertFalse(w.setup_complete)

    def test_account_verification(self):
        for session,check,url in [(self.window.youtube,"_signed_in","https://studio.youtube.com/"),
                                  (self.window.tiktok,"_on_upload_page","https://www.tiktok.com/upload")]:
            with patch.object(session,"driver") as driver:
                driver.current_url="https://example.org/?next="+url
                driver.find_elements.return_value=[Mock()]
                self.assertFalse(getattr(session,check)())
                driver.current_url=url
                driver.find_elements.return_value=[]
                self.assertFalse(getattr(session,check)())
                driver.find_elements.return_value=[Mock()]
                self.assertTrue(getattr(session,check)())

    @classmethod
    def setUpClass(cls):
        cls.qt = app.QApplication.instance() or app.QApplication([])

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        for name in ("gui.app", "modules.paths", "modules.database", "modules.downloader", "modules.state_manager"):
            paths = patch(name + ".data_dir", return_value=folder.name)
            paths.start()
            self.addCleanup(paths.stop)
        updates = patch.object(app.MainWindow, "_auto_check_updates")
        updates.start()
        self.addCleanup(updates.stop)
        self.window = app.MainWindow()
        self.window.show()
        self.addCleanup(self.window.close)

    def test_rapid_navigation(self):
        w = self.window
        for index in (2, 0, 1, 2, 1):
            w._navigate(index)
            QTest.qWait(15)
        QTest.qWait(400)
        self.assertIs(w.stack.currentWidget(), w.stack.widget(1))
        self.assertTrue(w._nav_buttons[1].isChecked())
        self.assertEqual(w.stack.widget(1).y(), 0)
        self.assertIsNone(w.stack.widget(1).graphicsEffect())

    def test_two_jobs(self):
        w = self.window
        app.set_combo_value(w.platform_combo, "tiktok")
        w.title_input.setText("Watch {title}")
        w.tags_input.setText("#demo #Demo")
        w.queue_list.addItems(["one", "two"])
        def download(url, progress_callback):
            w.downloader.last_title = url + " <test>"
            return __file__
        w.downloader.download_video = download
        def segment(*args, progress_callback, **kwargs):
            progress_callback(100, None)
            return ["clip.mp4"]
        w.processor.segment_video = segment
        w.tiktok.upload_video = Mock(return_value=True)
        w._start_batch()
        w._worker.join(5)
        QTest.qWait(100)
        self.assertEqual([call.args[1] for call in w.tiktok.upload_video.call_args_list],
                         ["Watch one <test> #demo", "Watch two <test> #demo"])
        self.assertEqual({row[1] for row in w.db.get_all_history()},
                         {"Watch one <test>", "Watch two <test>"})
        self.assertIn("Watch two <test>", w.log_output.toPlainText())
        self.assertFalse(w.start_btn.isHidden())

    @patch("gui.app.select_video", return_value="https://www.youtube.com/shorts/abcdefghijk")
    def test_schedule(self, select):
        w = self.window
        w.queue_list.addItem("manual")
        w.source_input.setText("@demo/shorts")
        w._follow()
        w.downloader.download_video = Mock(return_value=__file__)
        w.processor.segment_video = Mock(return_value=["clip.mp4"])
        w.channels[0]["due"] = 0
        w._check_channels(False)
        for _ in range(100):
            QTest.qWait(30)
            if not w._lookup and not w._busy:
                break
        self.assertEqual(w.queue_list.item(0).text(), "manual")
        self.assertTrue(w.processor.segment_video.call_args.kwargs["keep_whole"])
        self.assertEqual(w.db.get_all_history()[0][4], "Processed")
        self.assertTrue(w.channels[0]["enabled"])
        w._check_channels(False)
        select.assert_called_once()
        w._pause_channel()
        self.assertFalse(w.channels[0]["enabled"])
        w._unfollow()
        self.assertFalse(w.channels)

    @patch("modules.channels.yt_dlp.YoutubeDL")
    def test_channel_identities(self, ydl):
        client = ydl.return_value.__enter__.return_value
        client.extract_info.return_value = {"entries": [{"id": "abcdefghijk"}, {"id": "12345678901"}]}
        seen = {video_key("https://youtu.be/abcdefghijk")}
        self.assertEqual(select_video("@demo/shorts", "random", seen),
                         "https://www.youtube.com/shorts/12345678901")
        self.assertTrue(short_form("https://vm.tiktok.com/demo/"))
        with self.assertRaises(ValueError):
            channel_url("https://youtube.com.example.org/@demo")

    def test_failed_scheduled_upload_pauses_and_preserves_manual_recovery(self):
        w = self.window
        w._check_recovery = Mock()
        w.source_input.setText("https://www.tiktok.com/@example")
        app.set_combo_value(w.destination, "tiktok")
        with patch.object(w, "_show_notice", return_value=True):
            w._follow()
        feed = w.channels[0]
        w.downloader.download_video = Mock(return_value=__file__)
        w.processor.segment_video = Mock(return_value=["clip.mp4"])
        w.tiktok.upload_video = Mock(return_value=False)
        w.tiktok.last_error = "Post unconfirmed."
        with patch.object(w.state, "save_state") as save, patch.object(w.state, "clear_state") as clear:
            w._feed_ready(feed, "https://www.tiktok.com/@example/video/123456789", "")
            w._worker.join(5)
            QTest.qWait(120)
            save.assert_not_called()
            clear.assert_not_called()
        self.assertFalse(feed["enabled"])
        self.assertEqual(w.db.get_all_history(), [])
        self.assertIn("paused", w.feed_status.text())
        self.assertIn("TikTok upload failed", w.log_output.toPlainText())

    def test_schedule_persistence(self):
        w = self.window
        w.source_input.setText("@example")
        app.set_combo_value(w.pick_mode, "random")
        w._follow()
        saved = w.channels[0].copy()
        w.channels.clear()
        w._load_config()
        self.assertEqual(w.channels, [saved])

    def test_no_upload_without_persisted_hold(self):
        w = self.window
        w.source_input.setText("@example")
        w._follow()
        with patch.object(w, "_save_config", return_value=False), patch.object(w, "_batch_work") as batch:
            w._feed_ready(w.channels[0], "https://youtu.be/abcdefghijk", "")
            batch.assert_not_called()
        self.assertFalse(w.channels[0]["enabled"])
        self.assertFalse(w._busy)
