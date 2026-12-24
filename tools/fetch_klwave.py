#!/usr/bin/env python3
"""KLWAVE 'Featured Titles for Rights Sales' 목록을 data/klwave_titles.csv 로 받는다.

https://klwave.or.kr/klw/books/featuredList.do
영문 제목은 공식 번역본이 없으면 가제일 수 있다(사이트 안내). 참고용이며
data.csv 와 data/titles_en.json 은 건드리지 않는다.

    python3 tools/fetch_klwave.py
    python3 tools/fetch_klwave.py --from-file page.html --dry-run   # 저장해 둔 페이지로 시험
"""
import argparse
import csv
import html
import os
import re
import sys
import time
import unicodedata
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE = 'https://klwave.or.kr'
LIST = BASE + '/klw/books/featuredList.do?pageIndex=%d'
UA = 'favorbook-titles/1.0 (+https://favorbook.co.kr)'
OUT = os.path.join(ROOT, 'data', 'klwave_titles.csv')
FIELDS = ['원제', '영문 제목', '저자', '출판사', '연도', '분류', '링크', 'data.csv 일치']


def text(s):
    s = re.sub(r'<!--.*?-->', '', s, flags=re.S)
    return ' '.join(html.unescape(re.sub(r'<[^>]+>', ' ', s)).split())


def find(pattern, s):
    m = re.search(pattern, s, re.S)
    return text(m.group(1)) if m else ''


def parse(page):
    rows = []
    for href, body in re.findall(r'<a href="(/klw/books/\d+/featuredView\.do)">(.*?)</a>', page, re.S):
        en = re.search(r'<div class="en_tit">(.*?)<p class="(?:author|pub)">', body, re.S)
        en = en.group(1) if en else ''
        en = re.sub(r'<div class="tip">.*?</div>', '', en, flags=re.S)  # 가제 안내 말풍선
        en = re.sub(r'<span>!</span>', '', en)
        rows.append({
            '원제': find(r'<p class="tit">(.*?)</p>', body),
            '영문 제목': text(en),
            '저자': find(r'<p class="author">(.*?)</p>', body),
            '출판사': find(r'<span class="name">(.*?)</span>', body),
            '연도': find(r'<span class="name">.*?</span>\s*<span>(.*?)</span>', body),
            '분류': find(r'<p class="cate">(.*?)</p>', body),
            '링크': BASE + href,
        })
    return rows


def norm(s):
    return re.sub(r'[\W_]+', '', unicodedata.normalize('NFC', s or '')).lower()


def mark_matches(rows):
    """제목이 같고 data.csv 저자 이름이 KLWAVE 저자 칸에 들어 있으면 일치."""
    books = {}
    with open(os.path.join(ROOT, 'data.csv'), encoding='utf-8-sig', newline='') as f:
        for r in csv.DictReader(f):
            title, author = (r.get('도서명') or '').strip(), (r.get('저자') or '').strip()
            if title and author:
                books.setdefault(norm(title), set()).add(author)
    for row in rows:
        hits = [a for a in books.get(norm(row['원제']), ()) if norm(a) in norm(row['저자'])]
        row['data.csv 일치'] = 'O' if hits else ''


def get(page_no):
    req = urllib.request.Request(LIST % page_no, headers={'User-Agent': UA})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=30) as res:
                return res.read().decode('utf-8', 'replace')
        except OSError:
            if attempt == 2:
                raise
            time.sleep(5)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--from-file')
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--sleep', type=float, default=1.0)
    args = ap.parse_args()

    if args.from_file:
        with open(args.from_file, encoding='utf-8') as f:
            rows = parse(f.read())
    else:
        first = get(1)
        last = max([int(n) for n in re.findall(r'pageIndex=(\d+)', first)] or [1])
        rows = parse(first)
        for n in range(2, last + 1):
            time.sleep(args.sleep)
            got = parse(get(n))
            if not got:
                sys.exit('%d페이지에서 항목을 못 읽었습니다. 저장하지 않습니다.' % n)
            rows += got
            print('%d/%d페이지, %d종' % (n, last, len(rows)), flush=True)

    rows = list({r['링크']: r for r in rows}.values())
    if not rows:
        sys.exit('읽은 항목이 없습니다. 페이지 구조가 바뀌었는지 확인하세요.')
    mark_matches(rows)
    matched = [r for r in rows if r['data.csv 일치']]
    print('총 %d종, data.csv 와 겹치는 책 %d종' % (len(rows), len(matched)))
    for r in matched:
        print('  %s → %s (%s)' % (r['원제'], r['영문 제목'], r['저자']))
    if args.dry_run:
        for r in rows[:3]:
            print(r)
        return
    # 엑셀에서 한글이 깨지지 않게 BOM 을 붙인다
    with open(OUT, 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, FIELDS)
        w.writeheader()
        w.writerows(rows)
    print('저장: data/klwave_titles.csv')


if __name__ == '__main__':
    main()
