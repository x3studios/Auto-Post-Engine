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
            self.assertEqual(len(set(paths)), 4)
            self.assertNotEqual(Path(paths[0]).read_bytes(), Path(paths[2]).read_bytes())

    @patch("modules.uploader.time.sleep")
    def test_post_only_verified_caption(self, sleep):
        uploader = TikTokUploader()
        uploader.driver = driver = Mock()
        uploader.is_logged_in = True
        button, editor = Mock(), Mock()
        button.text = "Post"
        editor.tag_name = "div"
        driver.find_elements.side_effect = lambda by, selector: (
            [button] if selector.startswith("button") else [editor])
        editor.get_property.return_value = "wrong title"
        self.assertFalse(uploader.upload_video(__file__, "right title"))
        button.click.assert_not_called()
        editor.get_property.return_value = "right title"
        self.assertTrue(uploader.upload_video(__file__, "right title"))
        button.click.assert_called_once()


class WindowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qt = app.QApplication.instance() or app.QApplication([])

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        paths = patch.multiple(app, ROOT_DIR=folder.name,
                               CONFIG_PATH=os.path.join(folder.name, "config.json"))
        paths.start()
        self.addCleanup(paths.stop)
        self.window = app.MainWindow()
        self.window.show()
        self.addCleanup(self.window.close)

    def test_rapid_navigation(self):
        w = self.window
        for index in (2, 0, 1, 2, 1):
            w._navigate(index)
            QTest.qWait(15)
        QTest.qWait(400)
        self.assertIs(w.content_stack.currentWidget(), w.page_history)
        self.assertTrue(w.nav_history.isChecked())
        self.assertEqual(w.page_history.y(), 0)
        self.assertEqual(w.content_opacity.opacity(), 1)

    def test_two_jobs(self):
        w = self.window
        w.title_input.setText("Watch {title}")
        w.tags_input.setText("#demo #Demo")
        w.queue_list.addItems(["one", "two"])
        def download(url, progress_callback):
            w.downloader.last_title = url + " <test>"
            return __file__
        w.downloader.download_video = download
        def segment(*args, progress_callback):
            progress_callback(100, None)
            return ["clip.mp4"]
        w.processor.segment_video = segment
        w.uploader.upload_video = Mock(return_value=True)
        w._start_batch()
        w._worker.join(5)
        QTest.qWait(100)
        self.assertEqual([call.args[1] for call in w.uploader.upload_video.call_args_list],
                         ["Watch one <test> (Part 1/1) #demo", "Watch two <test> (Part 1/1) #demo"])
        self.assertEqual({row[1] for row in w.db.get_all_history()},
                         {"Watch one <test>", "Watch two <test>"})
        self.assertIn("Watch two <test>", w.log_output.toPlainText())
        self.assertTrue(w.start_btn.isVisible())
