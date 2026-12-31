import unittest
from unittest.mock import patch
from modules import insights


class MissingCredentials(unittest.TestCase):
    @patch.dict("os.environ", {"APE_YOUTUBE_API_KEY": " ", "APE_TIKTOK_TOKEN": ""})
    @patch("modules.insights.urlopen")
    def test_missing_credentials_are_actionable(self, request):
        with self.assertRaisesRegex(ValueError, "Missing credentials"):
            insights.fetch("  ")
        for video, key in [("yt:abcdefghijk", "APE_YOUTUBE_API_KEY"), ("tt:1234", "APE_TIKTOK_TOKEN")]:
            with patch.object(insights, "video_key", return_value=video):
                with self.assertRaisesRegex(ValueError, key):
                    insights.fetch("example")
        request.assert_not_called()
