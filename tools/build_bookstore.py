"""최애의 책방(bookstore/) 시안에 꽂을 책 데이터와 이미지를 만든다.

data.json 에서 HOT 여섯 명의 책과 가장 많이 겹치는 책 18권을 골라
  bookstore/books.json     책 정보 + 책장 안에서의 자리
  bookstore/img/*.webp     책등·표지를 줄(row) 단위로 모은 그림
을 만든다. 받은 원본 그림은 캐시 폴더에 두고 저장소에는 넣지 않는다.

  python3 tools/build_bookstore.py [캐시폴더]
"""
import collections, concurrent.futures as cf, hashlib, io, json, math, os, re, sys
import urllib.request
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'bookstore')
CACHE = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, 'archive', 'bookstore-cache')
INNER, ROWS, GAP = 1.46, 3, 0.0015      # 책장 안쪽 폭, 단 수, 책 사이 틈
SPINE_PX, COVER_PX = (56, 760), (275, 400)
THICK = 1.4                             # 책등을 읽기 좋게 실제보다 조금 두껍게


def load(name):
    with open(os.path.join(ROOT, name), encoding='utf-8') as f:
        return json.load(f)


def fetch(url):
    if not url:
        return None
    p = os.path.join(CACHE, hashlib.md5(url.encode()).hexdigest())
    if not os.path.exists(p):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
            data = urllib.request.urlopen(req, timeout=25).read()
        except Exception:
            data = b''
        with open(p, 'wb') as f:
            f.write(data)
    try:
        im = Image.open(p)
        im.load()
        return im.convert('RGB')
    except Exception:
        return None


def rnd(s, salt=''):
    return int(hashlib.md5((s + salt).encode()).hexdigest()[:8], 16) / 0xffffffff


def main():
    os.makedirs(CACHE, exist_ok=True)
    os.makedirs(os.path.join(OUT, 'img'), exist_ok=True)
    for f in os.listdir(os.path.join(OUT, 'img')):
        os.remove(os.path.join(OUT, 'img', f))
    celebs = load('data.json')['celebs']
    blurbs = load('data/blurbs.json')['books']
    info = load('data/bookinfo.json')['books']
    comments = load('data/comments.json')['comments']
    stars = [p['name'] for p in load('data/featured.json')['picks']]

    readers, first = collections.defaultdict(list), {}
    for n, v in celebs.items():
        for b in v['books']:
            if n not in readers[b['title']]:
                readers[b['title']].append(n)
            first.setdefault(b['title'], b)
    top = sorted(readers, key=lambda t: -len(readers[t]))[:18]

    need = {b['title']: b for s in stars for b in celebs[s]['books']}
    need.update({t: first[t] for t in top if t not in need})
    with cf.ThreadPoolExecutor(12) as ex:
        covers = dict(zip(need, ex.map(lambda b: fetch(b['coverUrl']), need.values())))
        spines = dict(zip(need, ex.map(lambda b: fetch(b.get('spineUrl')), need.values())))

    books = {}
    for t, b in need.items():
        cov, sp = covers[t], spines[t]
        if sp and (sp.width / sp.height > 0.4 or sp.width < 8):
            sp = spines[t] = None
        h = 0.40 + 0.05 * rnd(t)
        tint = b.get('spineColor') or '#d9d4c7'
        if cov:
            edge = cov.crop((0, 0, max(2, cov.width // 14), cov.height)).resize((1, 1), Image.BOX)
            if sp or not b.get('spineColor'):
                tint = '#%02x%02x%02x' % edge.getpixel((0, 0))
        ratio = (sp.width / sp.height) if sp else 0.05 + 0.025 * rnd(t, 't')
        gid = re.search(r'image\.yes24\.com/goods/(\d+)', b['coverUrl'] or '')
        i = info.get(t) or {}
        d = {'t': t, 'a': b['author'], 'p': b['publisher'], 'h': round(h, 4),
             'k': round(min(.085, max(.026, h * ratio * THICK)), 4),
             'w': round(h * min(.95, max(.55, cov.width / cov.height if cov else .69)), 4),
             'c': tint, 's': 1 if sp else 0, 'v': 1 if cov else 0,
             'r': sorted(readers[t], key=lambda n: n not in stars)[:14], 'n': len(readers[t])}
        if gid: d['g'] = gid.group(1)
        if (blurbs.get(t) or {}).get('ko'): d['b'] = blurbs[t]['ko']
        if i.get('publishDate'): d['d'] = i['publishDate'][:4]
        if i.get('pages'): d['q'] = i['pages']
        books[t] = d

    ids = {t: n for n, t in enumerate(books)}
    sheets = [0]

    def sheet(row):
        """한 줄의 책등·표지를 그림 두 장으로 모은다. 책은 칸 번호로 찾는다."""
        n = sheets[0]
        sheets[0] += 1
        cols = math.ceil(math.sqrt(len(row)))
        S = Image.new('RGB', (SPINE_PX[0] * len(row), SPINE_PX[1]), '#fff')
        C = Image.new('RGB', (COVER_PX[0] * cols, COVER_PX[1] * math.ceil(len(row) / cols)), '#fff')
        for j, t in enumerate(row):
            if spines[t]:
                S.paste(spines[t].resize(SPINE_PX, Image.LANCZOS), (j * SPINE_PX[0], 0))
            else:
                S.paste(books[t]['c'], (j * SPINE_PX[0], 0, (j + 1) * SPINE_PX[0], SPINE_PX[1]))
            if covers[t]:
                C.paste(covers[t].resize(COVER_PX, Image.LANCZOS),
                        (j % cols * COVER_PX[0], j // cols * COVER_PX[1]))
        S.save(os.path.join(OUT, 'img', 's%02d.webp' % n), quality=74, method=6)
        C.save(os.path.join(OUT, 'img', 'c%02d.webp' % n), quality=72, method=6)
        return {'id': n, 'cols': cols, 'n': len(row), 'rows': math.ceil(len(row) / cols)}

    shelves = []
    for s in stars:
        def cm(t):
            c = comments.get(s + '|' + t) or {}
            return c if c.get('status') == 'approved' and c.get('ko') else None
        ts = list(dict.fromkeys(b['title'] for b in celebs[s]['books']))
        ts.sort(key=lambda t: (-(bool(cm(t)) * 6 + min(len(readers[t]), 12)), t))
        total = sum(books[t]['k'] + GAP for t in ts)
        room = INNER * 0.95
        pages = max(1, math.ceil(total / (ROWS * (room - 0.56))))
        rows = [ts[i::pages * ROWS] for i in range(pages * ROWS)]
        out = []
        for ri, row in enumerate(rows):
            wide = lambda t: books[t]['w'] + 0.02
            faces, used = [], sum(books[t]['k'] + GAP for t in row)
            for t in row:                       # 앞의 책부터 표지가 보이게 돌려 꽂는다
                extra = wide(t) - books[t]['k'] - GAP
                if books[t]['v'] and len(faces) < 4 and used + extra <= room:
                    faces.append(t)
                    used += extra
            rest = sorted((t for t in row if t not in faces), key=lambda t: rnd(t, s))
            order, step = [], len(rest) / max(1, len(faces))
            offset = .25 + .5 * rnd(s + str(ri))
            cut = [round(step * (i + offset)) for i in range(len(faces))]
            for i in range(len(rest) + 1):
                order += [f for f, c in zip(faces, cut) if min(c, len(rest)) == i]
                order += rest[i:i + 1]
            free = INNER - used
            x, slot = -INNER / 2 + free / 2, []
            for t in order:
                f = t in faces
                w = wide(t) if f else books[t]['k'] + GAP
                slot.append([ids[t], round(x + w / 2, 4), 1 if f else 0])
                x += w
            out.append({'sheet': sheet(order), 'b': slot})
        notes = {ids[t]: {'k': cm(t)['ko'], 'u': cm(t).get('source', '')} for t in ts if cm(t)}
        m = re.match(r'(.+?)\((.+)\)$', s)
        shelves.append({'name': m.group(1) if m else s, 'group': m.group(2) if m else '', 'full': s,
                        'url': celebs[s]['shortUrl'], 'count': len(ts), 'notes': notes,
                        'pages': [out[p::pages] for p in range(pages)]})
        print(s, len(ts), 'pages', pages, [len(r['b']) for r in out])

    table = [{'sheet': sheet(top[i:i + 6]), 'b': [ids[t] for t in top[i:i + 6]]} for i in range(0, 18, 6)]
    doc = {'stars': len(celebs), 'books': list(books.values()), 'table': table, 'shelves': shelves}
    with open(os.path.join(OUT, 'books.json'), 'w', encoding='utf-8') as f:
        json.dump(doc, f, ensure_ascii=False, separators=(',', ':'))
    print(len(books), '권 · 책등 없음', sum(not b['s'] for b in books.values()),
          '· 표지 없음', [b['t'] for b in books.values() if not b['v']])


def storefront():
    """홈 화면 쇼윈도에 놓을 표지 14장(매대의 책)을 한 줄 그림으로 만든다."""
    d = load('bookstore/books.json')
    spots = [(t['sheet'], j) for t in d['table'] for j in range(len(t['b']))]
    order = [0, 4, 2, 7, 1, 10, 5, 12, 3, 13, 8, 16, 6, 9]
    w, h, (cw, ch) = 138, 200, COVER_PX
    out = Image.new('RGB', (w * len(order), h))
    for k, i in enumerate(order):
        sheet, j = spots[i]
        x, y = j % sheet['cols'] * cw, j // sheet['cols'] * ch
        im = Image.open(os.path.join(OUT, 'img', f"c{sheet['id']:02d}.webp")).crop((x, y, x + cw, y + ch))
        out.paste(im.resize((w, h), Image.LANCZOS), (k * w, 0))
    out.save(os.path.join(OUT, 'storefront.webp'), quality=78, method=6)


def english():
    """영문판에 덧씌울 글(books-en.json)과 영문 페이지(en/bookstore/index.html)를 만든다. 그림은 한국어판과 같이 쓴다."""
    d, celebs = load('bookstore/books.json'), load('data.json')['celebs']
    blurbs, comments = load('data/blurbs.json')['books'], load('data/comments.json')['comments']
    first = {}
    for v in celebs.values():
        for b in v['books']:
            first.setdefault(b['title'], b)
    tail = re.compile(r'\s*\((?:Source|출처):[^()]*\)\s*$')
    books = []
    for b in d['books']:
        x = first.get(b['t']) or {}
        books.append([x.get('title_en') or '', x.get('author_en') or '', (blurbs.get(b['t']) or {}).get('en') or ''])
    notes = []
    for s in d['shelves']:
        said = {i: comments.get(s['full'] + '|' + d['books'][int(i)]['t']) or {} for i in s['notes']}
        notes.append({i: tail.sub('', c['en']) for i, c in said.items() if c.get('status') == 'approved' and c.get('en')})
    names = {n: celebs[n]['nameEn'] for n in {r for b in d['books'] for r in b['r']} | {s['full'] for s in d['shelves']}
             if celebs.get(n, {}).get('nameEn')}
    with open(os.path.join(OUT, 'books-en.json'), 'w', encoding='utf-8') as f:
        json.dump({'books': books, 'notes': notes, 'names': dict(sorted(names.items()))}, f, ensure_ascii=False, separators=(',', ':'))

    with open(os.path.join(OUT, 'index.html'), encoding='utf-8') as f:
        page = f.read()
    page = re.sub(r'<meta name="claude:search"[^>]*>\n', '', page)
    page = re.sub(r'/\*.*?\*/\n?', '', page, flags=re.S)
    for ko, en in [
        ('<html lang="ko">', '<html lang="en">'), ('<title>최애의 책방</title>', '<title>My Bias Bookstore</title>'),
        ('content="아이돌과 배우가 읽은 책을 스타별 책장에 꽂아 둔 3D 온라인 책방. 책장을 걸어 다니며 최애가 읽은 책을 꺼내 보세요."',
         'content="A 3D online bookstore with a shelf for each Korean star. Walk the aisles and pull out the books your bias has read."'),
        ('rel="canonical" href="https://favorbook.co.kr/bookstore/"', 'rel="canonical" href="https://favorbook.co.kr/en/bookstore/"'),
        ('url(../assets/', 'url(../../assets/'), ('src="store.js"', 'src="../../bookstore/store.js"'),
        ('책방 내부. 왼쪽·오른쪽 화살표로 책장을 옮겨 다닙니다.', 'Inside the bookstore. Use the left and right arrow keys to walk between shelves.'),
        ('href="https://favorbook.co.kr/">최애의 책방<small>베타', 'href="https://favorbook.co.kr/en/" aria-label="My Bias Bookstore"><span>My Bias</span> Bookstore<small>Beta'),
        ('href="../en/bookstore/" hreflang="en">EN', 'href="../../bookstore/" hreflang="ko">한국어'),
        ('placeholder="최애, 그룹, 책, 작가"', 'placeholder="Star, group or book"'), ('aria-label="최애 이름, 책 제목, 작가 찾기"', 'aria-label="Search by star, book or author"'),
        ('>심야 책방<', '>Night<'), ('>책갈피 <b>', '>Saved <b>'), ('>매장 안내<', '>Guide<'),
        ('aria-label="책장 이동"', 'aria-label="Shelves"'), ('aria-label="이전 책장"', 'aria-label="Previous shelf"'),
        ('aria-label="다음 책장"', 'aria-label="Next shelf"'), ('>독서 기록 보기<', '>Reading list<'), ('>다른 최애 책장<', '>Other stars<'),
        ('"책장 캡처"', '"Take a shelf photo"'), ('창밖 풍경 고르기', 'Choose the view outside'), ('지금 책장에 꽂힌 책', 'Books on this shelf'),
        ('>도서관에서 찾기<', '>Find in a library<'), ('aria-label="최애, 책, 작가 찾기"', 'aria-label="Search stars, books and authors"'), ('검색 닫기', 'Close search'), ('>도서 정보(예스24)<', '>Book info (Yes24, Korean)<'), ('책 내려놓기', 'Put the book back'),
        ('aria-label="이전 책"', 'aria-label="Previous book"'), ('aria-label="다음 책"', 'aria-label="Next book"'),
        ('<p>최애의 책방</p><span>책을 꽂는 중이에요', '<p>My Bias Bookstore</p><span>Putting the books on the shelves'),
    ]:
        assert ko in page, ko
        page = page.replace(ko, en)
    assert not re.search('[가-힣]', page.replace('>한국어<', '')), re.findall('.*[가-힣].*', page)
    os.makedirs(os.path.join(ROOT, 'en', 'bookstore'), exist_ok=True)
    with open(os.path.join(ROOT, 'en', 'bookstore', 'index.html'), 'w', encoding='utf-8') as f:
        f.write(page)


if __name__ == '__main__':
    if '--english' not in sys.argv:         # 글이나 페이지만 고쳤으면 --english 로 영문판만 다시 만든다
        main()
        storefront()
    english()
