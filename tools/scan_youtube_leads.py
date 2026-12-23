#!/usr/bin/env python3
"""유튜브 새 영상 가운데 책 이야기가 있어 보이는 것을 data/youtube_leads.csv 에 덧붙인다.

  YOUTUBE_API_KEY=... python3 tools/scan_youtube_leads.py            # 최근 3일
  YOUTUBE_API_KEY=... python3 tools/scan_youtube_leads.py --days 30  # 처음 한 번

자세한 설명은 tools/YOUTUBE_LEADS.md.
"""
import argparse
import csv
import datetime as dt
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def path(*p):
    return os.path.join(ROOT, *p)


OUT = path('data', 'youtube_leads.csv')
CACHE = path('data', 'youtube_lead_channels.json')  # {"videos": {영상ID: 채널ID}, "handles": {핸들: 채널ID}}
EXTRA = path('data', 'lead_channels.txt')
NAMES = path('data', 'lead_candidates.txt')
FIELDS = ['상태', '수집일', '게시일', '이름', '명단', '채널', '제목', '걸린 말', '본문 발췌', '링크']

# '책' 한 글자는 산책·정책·책임에도 걸리므로 구절로 찾는다.
STRONG = re.compile(r"인생\s?책|책\s?추천|추천\s?(?:도서|책)|읽(?:은|는|고\s?있는)\s?책|서재|책장|북클럽|"
                    r"왓츠\s?인\s?마이\s?백|what['’]?s\s+in\s+my\s+bag|in\s+my\s+bag|book\s?(?:recommendation|haul|shelf)", re.I)
WEAK = re.compile(r"독서|완독|필사|소설책|시집|에세이|가방\s?(?:속|털)|파우치\s?공개|북토크")
VIDEO_ID = re.compile(r"(?:youtu\.be/|youtube\.com/(?:watch\?(?:[^\s\"]*&)?v=|shorts/|live/))([\w-]{11})")


def api(resource, **params):
    req = urllib.request.Request(
        f'https://www.googleapis.com/youtube/v3/{resource}?' + urllib.parse.urlencode(params),
        headers={'X-Goog-Api-Key': os.environ['YOUTUBE_API_KEY']})  # 키는 주소에 넣지 않는다
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def load_json(p, default):
    if not os.path.exists(p):
        return default
    with open(p, encoding='utf-8') as f:
        return json.load(f)


def lines(p):
    if not os.path.exists(p):
        return []
    with open(p, encoding='utf-8') as f:
        return [s.strip() for s in f if s.strip() and not s.startswith('#')]


def channels(source_ids, cache):
    """data.csv 출처 영상의 채널 + 직접 적은 채널."""
    videos = cache.setdefault('videos', {})
    new = sorted(source_ids - set(videos))
    for i in range(0, len(new), 50):
        chunk = new[i:i + 50]
        found = {v['id']: v['snippet']['channelId']
                 for v in api('videos', part='snippet', id=','.join(chunk)).get('items', [])}
        videos.update({v: found.get(v, '') for v in chunk})  # 비공개·삭제는 빈 값
    out = {c for c in videos.values() if c}
    handles = cache.setdefault('handles', {})
    for s in lines(EXTRA):
        if re.fullmatch(r'UC[\w-]{22}', s):
            out.add(s)
            continue
        if s not in handles:
            items = api('channels', part='id', forHandle=s).get('items')
            if not items:
                print(f'⚠️ 채널을 못 찾음: {s}')
                continue
            handles[s] = items[0]['id']
        out.add(handles[s])
    return sorted(out)


def uploads(channel, cutoff):
    token = ''
    for _ in range(5):
        r = api('playlistItems', part='snippet,contentDetails', playlistId='UU' + channel[2:],
                maxResults=50, pageToken=token)
        old = False
        for item in r.get('items', []):
            published = item['contentDetails'].get('videoPublishedAt', '')
            if published < cutoff:
                old = True
                continue
            yield item['contentDetails']['videoId'], published, item['snippet']
        token = r.get('nextPageToken')
        if old or not token:
            return


def name_table():
    """{검색할 이름: (표시할 이름, 명단 여부)}. 한 글자 이름은 오탐이 많아 뺀다."""
    table = {}
    for names, listed in ((lines(NAMES), '후보'), (load_json(path('data.json'), {}).get('celebs', {}), '등록')):
        for full in names:
            base = re.sub(r'\s*\(.*', '', full).strip()
            if len(base) >= 2:
                table[base] = (full, listed)
    return table


def match(title, desc, names):
    """책 이야기 같으면 (이름들, 명단, 걸린 말, 발췌), 아니면 None."""
    text = f'{title}\n{desc}'
    strong = STRONG.search(text)
    hit = strong or WEAK.search(text)
    if not hit:
        return None
    # 이름은 앞이 한글이 아닐 때만 (예: '이준' 이 '김이준' 에 걸리지 않게)
    found = [v for k, v in names.items() if k in text and re.search(rf'(?<![가-힣]){re.escape(k)}', text)]
    if not found and not strong:
        return None
    excerpt = ' '.join(text[max(0, hit.start() - 40):hit.end() + 80].split())
    return (', '.join(n for n, _ in found[:5]), ', '.join(sorted({s for _, s in found})) or '확인 필요',
            hit.group(0), excerpt)


def safe(s):
    """시트에서 수식으로 읽히지 않게."""
    return "'" + s if s[:1] in ('=', '+', '-', '@') else s


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--days', type=int, default=3)
    args = ap.parse_args()
    if not os.environ.get('YOUTUBE_API_KEY'):
        print('YOUTUBE_API_KEY 가 없어 건너뜁니다.')
        return 0

    with open(path('data.csv'), encoding='utf-8-sig') as f:
        source_ids = set(VIDEO_ID.findall(f.read()))
    seen = set(source_ids)
    if os.path.exists(OUT):
        with open(OUT, encoding='utf-8-sig') as f:
            seen.update(VIDEO_ID.findall(f.read()))

    now = dt.datetime.now(dt.timezone.utc)
    cutoff = (now - dt.timedelta(days=args.days)).strftime('%Y-%m-%dT%H:%M:%SZ')
    today = now.astimezone(dt.timezone(dt.timedelta(hours=9))).strftime('%Y-%m-%d')

    cache = load_json(CACHE, {})
    chans = channels(source_ids, cache)
    with open(CACHE, 'w', encoding='utf-8') as f:
        json.dump(cache, f, ensure_ascii=False, indent=0, sort_keys=True)

    names, rows, failed = name_table(), [], 0
    for c in chans:
        try:
            for vid, published, sn in uploads(c, cutoff):
                m = vid not in seen and match(sn['title'], sn.get('description', ''), names)
                if not m:
                    continue
                seen.add(vid)
                values = ['', today, published[:10], m[0], m[1], sn.get('channelTitle', ''),
                          sn['title'], m[2], m[3], f'https://youtu.be/{vid}']
                rows.append([safe(v) for v in values])
        except urllib.error.HTTPError as e:
            if e.code != 404:  # 404: 올린 영상이 없는 채널
                failed += 1
                print(f'⚠️ {c}: HTTP {e.code}')
        except urllib.error.URLError as e:
            failed += 1
            print(f'⚠️ {c}: {e.reason}')

    if rows:
        fresh = not os.path.exists(OUT)
        with open(OUT, 'a', encoding='utf-8-sig' if fresh else 'utf-8', newline='') as f:
            w = csv.writer(f)
            if fresh:
                w.writerow(FIELDS)
            w.writerows(rows)
    print(f'채널 {len(chans)}개, 새 후보 {len(rows)}건, 실패 {failed}개')
    return 1 if chans and failed > len(chans) // 2 else 0


if __name__ == '__main__':
    sys.exit(main())
