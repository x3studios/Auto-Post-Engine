"""Shared scheduling, prefetch and metadata rules."""
import datetime as dt
import os
import random
import re
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from modules.downloader import VideoDownloader
from modules.metadata import with_tags


def within(hour, start, end):
    return start <= hour < end if start <= end else hour >= start or hour < end


def quiet(options, now=None):
    now = now or dt.datetime.now()
    return options.get('quiet', False) and within(now.hour,options['quietStart'],options['quietEnd'])


def choose_date(base, preset, start, end):
    if preset == 'custom':
        return base
    if preset == 'evenings':
        start,end=18,22
    if not 0 <= start < end <= 24:
        raise ValueError('The end of the posting window must be after its start.')
    while (preset=='weekdays' and base.weekday()>=5) or (preset=='weekends' and base.weekday()<5):
        base+=dt.timedelta(days=1)
    return base.replace(hour=0,minute=0,second=0,microsecond=0)+dt.timedelta(minutes=random.randrange(start*60,end*60))


def tags_for(text, original, path, count):
    result=with_tags(text,original)
    if count and Path(path).is_file():
        pool=list(dict.fromkeys(re.findall(r'(?<!\w)#?[\w]+',Path(path).read_text(encoding='utf-8-sig')[:65536])))
        result=with_tags(result,' '.join(random.sample(pool,min(count,len(pool)))))
    return result


class Prefetch:
    """Bounded lookahead. Each URL has its own title, tags, retries and cancellation."""
    def __init__(self,config,active,progress,blocked):
        self.active=active
        self.progress=progress
        self.blocked=blocked
        self.cfg=config
        self.workers=config.get('parallel',1)
        self.pool=ThreadPoolExecutor(max_workers=self.workers)
        self.jobs={}
        self.current=-1

    def run(self,index,url,client):
        client.rate=self.cfg.get('rate',0)/self.workers
        client.active=self.active
        client.blocked=self.blocked
        def report(p,text):
            if index==self.current:
                self.progress(text, int((p or 0)*.3))
        for attempt in range(self.cfg['retries']+1):
            if not self.active(): break
            path=client.download_video(url,report)
            if path: return path
            if attempt<self.cfg['retries']: time.sleep(2**attempt)
        return None

    def get(self,index):
        self.current=index
        for i in range(index,min(index+self.workers,len(self.cfg['queue']))):
            url=self.cfg['queue'][i]
            if i in self.jobs or os.path.isfile(url) or url in self.cfg.get('skip',set()): continue
            client=VideoDownloader()
            self.jobs[i]=(client,self.pool.submit(self.run,i,url,client))
        client,task=self.jobs[index]
        return task.result(),client

    def stop(self):
        for client,task in self.jobs.values():
            client.cancel()
            task.cancel()
        self.pool.shutdown(wait=True,cancel_futures=True)
