"""Read-only engagement for published links supplied by the user."""
import datetime as dt
import json
import os
import re
from collections import defaultdict
from urllib.request import Request, urlopen
from modules.channels import video_key


def fetch(links):
    if not links.strip():
        if not any(os.getenv(k,'').strip() for k in ('APE_YOUTUBE_API_KEY','APE_TIKTOK_TOKEN')):
            raise ValueError('Missing credentials. Set APE_YOUTUBE_API_KEY or APE_TIKTOK_TOKEN and restart.')
        raise ValueError('Enter a published video link before refreshing analytics.')
    ids = {video_key(link.strip()) for link in links.splitlines() if link.strip()}
    yt = sorted(k[3:] for k in ids if re.fullmatch(r'yt:[\w-]{11}',k))
    tt = sorted(k[3:] for k in ids if re.fullmatch(r'tt:\d+',k))
    if not ids or len(yt)+len(tt)!=len(ids) or len(yt)>50 or len(tt)>20:
        raise ValueError('Use up to 50 YouTube and 20 TikTok published video links.')
    rows = []
    if yt:
        key = os.getenv('APE_YOUTUBE_API_KEY','').strip()
        if not key:
            raise ValueError('Set APE_YOUTUBE_API_KEY and restart to load YouTube metrics.')
        url = 'https://www.googleapis.com/youtube/v3/videos?part=snippet,statistics&id='+','.join(yt)
        with urlopen(Request(url,headers={'X-Goog-Api-Key':key}),timeout=15) as response:
            for video in json.load(response)['items']:
                info = video['snippet']
                stamp = dt.datetime.fromisoformat(info['publishedAt'].replace('Z','+00:00'))
                counts = video['statistics']
                rows.append(['YouTube',info['title'],stamp.astimezone().strftime('%Y-%m-%d %H:%M'),
                             *[int(counts[k]) if k in counts else None for k in ('viewCount','likeCount','commentCount')]])
    if tt:
        token = os.getenv('APE_TIKTOK_TOKEN','').strip()
        if not token:
            raise ValueError('Set APE_TIKTOK_TOKEN with video.list permission and restart.')
        url = 'https://open.tiktokapis.com/v2/video/query/?fields=id,title,create_time,view_count,like_count,comment_count'
        req = Request(url,json.dumps({'filters':{'video_ids':tt}}).encode(),
                      {'Authorization':'Bearer '+token,'Content-Type':'application/json'})
        with urlopen(req,timeout=15) as response:
            for video in json.load(response)['data']['videos']:
                stamp = dt.datetime.fromtimestamp(video['create_time'])
                rows.append(['TikTok',video.get('title',''),stamp.strftime('%Y-%m-%d %H:%M'),
                             *[video.get(k) for k in ('view_count','like_count','comment_count')]])
    if not rows:
        raise ValueError('No accessible videos. Check links and account permissions.')
    return rows


def highlights(rows):
    hours = defaultdict(lambda:defaultdict(list))
    for platform,_,stamp,views,*_ in rows:
        if views is not None:
            hours[platform][stamp[11:13]].append(views)
    result = []
    for platform,groups in hours.items():
        scores = [(sum(v)/len(v),h,len(v)) for h,v in groups.items() if len(v)>=2]
        if len(scores)>=2:
            avg,h,n = max(scores)
            result.append(f'{platform} · {h}:00 · {avg:,.0f} average views across {n} posts')
    return result or ['Compare at least two local hours with two videos each per platform.']
