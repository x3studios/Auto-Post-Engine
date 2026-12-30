import datetime as dt
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from modules.planner import Planner
from modules.insights import highlights, fetch


class PlannerTests(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path=Path(folder.name)/'post.db'
        self.plan=Planner(self.path)
        self.addCleanup(self.plan.db.close)
        self.date=(dt.datetime.now()+dt.timedelta(days=2)).replace(hour=9,minute=0,second=0,microsecond=0)
        self.options=dict(profile='2',keep_full=False)

    def test_move_jitter_and_recovery(self):
        with patch('modules.planner.random.randint',return_value=8):
            key=self.plan.add('https://example.org/video','youtube',self.date,self.options,30)
        later=self.date+dt.timedelta(days=2,minutes=8)
        self.plan.change(key,later.date())
        self.assertIsNone(self.plan.reserve(later-dt.timedelta(seconds=1)))
        source,opts=self.plan.reserve(later)
        self.assertTrue(opts['keep_full'])
        self.assertEqual(opts['profile'],'2')
        self.assertIsNone(self.plan.reserve(later))
        recovered=Planner(self.path)
        self.addCleanup(recovered.db.close)
        self.assertEqual(recovered.entries()[0]['state'],'Review')
        self.assertIsNone(recovered.reserve(later))
        recovered.change(key)
        self.assertFalse(recovered.entries())

    def test_separate_limits_and_duplicate_links(self):
        self.plan.set('youtube',1)
        for target in ['youtube','tiktok']:
            self.plan.add('https://youtu.be/123',target,self.date,self.options)
        with self.assertRaises(ValueError):
            self.plan.add('https://www.youtube.com/shorts/123','youtube',self.date,self.options)
        self.plan.add('https://youtu.be/456','youtube',self.date,self.options)
        for target in ['youtube','tiktok']:
            _,opts=self.plan.reserve(self.date)
            self.assertEqual(opts['platform'],target)
            self.plan.finish(opts['calendar_id'],True)
        self.assertIsNone(self.plan.reserve(self.date))
        self.assertTrue(self.plan.reserve(self.date+dt.timedelta(days=1)))

    def test_metrics(self):
        yt={'items':[{'snippet':{'publishedAt':'2026-10-03T13:00:00Z','title':'Sample'},
                      'statistics':{'viewCount':'57','likeCount':'7'}}]}
        tt={'data':{'videos':[dict(create_time=1770012000,view_count=29,like_count=4,comment_count=0)]}}
        with patch.dict(os.environ,APE_YOUTUBE_API_KEY='mock',APE_TIKTOK_TOKEN='mock'),patch(
                'modules.insights.urlopen',side_effect=[io.BytesIO(json.dumps(v).encode()) for v in (yt,tt)]):
            rows=fetch('https://youtu.be/ABCDEFGHIJK\nhttps://www.tiktok.com/@user/video/1234')
        self.assertEqual(rows[0][3:],[57,7,None])
        self.assertEqual(rows[1][3:],[29,4,0])
        sample=[['YouTube','title',f'2026-10-01 {h}:00',v] for h,v in [('13',20),('13',22),('17',40),('17',50),('11',1000)]]
        self.assertIn('17:00',highlights(sample)[0])
