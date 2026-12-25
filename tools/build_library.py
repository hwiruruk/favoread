"""최애의 책방 책마다 어느 공공도서관에 있는지 미리 모아 둔다 (인증키·하루 한도 없음).

국립중앙도서관 국가자료종합목록(KOLIS-NET) 통합검색 화면에서
  책 제목·지은이·출판사 → 그 책의 판본 → 판본별 소장 도서관 → 도서관 주소
를 차례로 읽어 저장한다. 방문자는 이 파일만 읽으므로 조회가 몇 번이든 상관없다.

  bookstore/library/libs.json = {"at": 날짜, "libs": [[이름, 시도, 시군구, 홈페이지]]}
  bookstore/library/0~127.json = {책 제목: [libs 순번]}     파일 번호는 shard(제목)

공식 Open API가 아니라 공개 검색 화면을 읽으므로, 화면이 바뀌면 정규식을 고쳐야 한다.
서버에 부담을 주지 않게 동시 요청 10개에 매번 쉬고, 받은 결과는 캐시에 남겨 이어서 한다.
대출 중인지는 이 목록에 없다.

  python3 tools/build_library.py [캐시파일] [--limit=이번에 모을 권수] [--write-only]
"""
import concurrent.futures as cf, datetime, difflib, html, json, os, re, sys, threading, time
import urllib.parse, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'bookstore', 'library')
args = [a for a in sys.argv[1:] if not a.startswith('--')]
CACHE = args[0] if args else os.path.join(ROOT, 'archive', 'library-cache.json')
BASE = 'https://www.nl.go.kr/kolisnet/'
AREAS = {'서울': '서울', '부산': '부산', '대구': '대구', '인천': '인천', '대전': '대전', '울산': '울산', '세종': '세종', '경기': '경기',
         '강원': '강원', '충북': '충북', '충청북': '충북', '충남': '충남', '충청남': '충남', '전북': '전북', '전라북': '전북', '경북': '경북', '경상북': '경북',
         '경남': '경남', '경상남': '경남', '제주': '제주', '전남광주': '전남', '전남': '전남', '전라남': '전남', '광주': '광주'}
GWANGJU = {'광산구', '남구', '동구', '북구', '서구'}
lock = threading.Lock()


def get(path, **q):
    url = f'{BASE}{path}?{urllib.parse.urlencode(q)}'
    for n in range(4):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0 (compatible; library-lookup)'})
            with urllib.request.urlopen(req, timeout=25) as r:
                body = r.read().decode('utf-8', 'replace')
            time.sleep(.25)
            return re.sub(r'<!--.*?-->', '', body, flags=re.S)
        except Exception as e:
            err = e
            time.sleep(3 * (n + 1))
    raise err


def text(s):
    return re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', ' ', s))).strip()


def norm(s):
    return re.sub(r'[^0-9a-z가-힣]', '', s.lower())


def titles(s):
    """제목을 견줄 때 쓰는 여러 모양. 괄호 말, 부제, 권 번호, 판본 이름은 있어도 없어도 같은 책으로 본다."""
    s = re.sub(r'\[[^\]]*\]', ' ', re.split(r'\s/\s', s + ' ')[0])
    out = set()
    for v in (re.sub(r'\([^)]*\)', ' ', s), re.sub(r'[()]', ' ', s)):
        v = re.sub(r'초판본|특별판|개정판|완역본|양장본?|리커버|\s세트|미니북', ' ', v)
        head = re.split(r'\s*[:;=]\s*|\s-\s', v)[0]
        for w in (v, head):
            out.add(norm(w))
            out.add(norm(re.sub(r'[\s.]+(?:제?\d+[권부]?[\s,.~-]*)+$', '', w)))
    return out - {''}


def same_title(want, name):
    if want & titles(name):
        return True
    # '이 時代의 사랑'처럼 한자로 적힌 제목은 한자 자리에 한글 한 글자가 온다고 보고 견준다
    if not re.search('[一-龥]', name.split(' / ')[0]):
        return False
    return any(re.fullmatch(re.sub('0', '.', x), w) for x in titles(re.sub('[一-龥]', '0', name)) for w in want if len(re.sub('0', '', x)) > 1)


def same_author(name, a):
    """책임표시에 지은이가 있는지. '아쿠타카와/아쿠타가와'처럼 한두 글자 다른 표기도 받아 준다."""
    who = norm(name.split(' / ', 1)[1]) if ' / ' in name else ''
    a = norm(a)
    if not a or not who or a in ('편집부', '편집국'):
        return False
    n = len(a)
    return a in who or n >= 4 and max((difflib.SequenceMatcher(None, a, who[i:i + n]).ratio() for i in range(max(1, len(who) - n + 1))), default=0) >= .74


def works_of(page, t, a=None):
    out, want = [], titles(t)
    for key, name, rest in re.findall(r"fnEdtionList\('(\d+)'\); return false;\">(.*?)</a>(.*?)</li>", page, re.S):
        n = re.search(r'<em>([\d,]+)</em>', rest)
        name = text(name)
        if n and same_title(want, name) and not re.search('전자책|녹음|점자|전자자료|테이프', name) and (a is None or same_author(name, a)):
            out.append((int(n[1].replace(',', '')), key))
    return out


def find(b):
    """책 한 권 → [도서관 번호]. 사이트에 있는 그 책(같은 출판사)을 찾고, 결과가 적을 때만 출판사를 빼고 더 찾는다."""
    t = b['t']
    a = re.sub(r'\s(?:외|편|편집|엮음|등저|저|글|지음)$', '', re.split(r'[,(/;]', b['a'])[0].strip())
    # 한 글자 이름('하퍼 리'의 '리')이 섞이면 검색이 비므로 가장 긴 낱말로 찾는다
    word = max(re.split(r'[\s.·]+', a), key=len) if a else ''
    short = re.sub(r'\s+', ' ', re.sub(r'\([^)]*\)|\[[^\]]*\]|초판본|세트', ' ', re.split(r'\s*[:;]\s*', t)[0])).strip() or t
    pub = re.sub(r'\([^)]*\)|주식회사|㈜|도서출판', '', b['p']).strip()
    works = {}
    for kw, both, by in dict.fromkeys(((short, True, pub), (short, True, ''), (short, False, ''), (t, True, ''))):
        if both and len(word) < 2:
            continue
        q = dict(tab='BKGM', keywordType1='title', keyword1=kw)
        q2 = dict(operator1='AND', keywordType2='author', keyword2=word) if both else {}
        if by:
            q2.update(operator2='AND', keywordType3='publisher', keyword3=by)
        for n in range(1, 7):                       # 한 번에 100건
            page = get('search/searchResultList.do', **q, **q2, pageSize=100, pageNum=n)
            if 'searchParamForm' not in page:
                raise RuntimeError('검색 화면 형식이 바뀌었습니다')
            works.update({key: v for v, key in works_of(page, t, None if both else a)})
            hits = re.search(r'결과\s*<span>([\d,]+)', page)
            if not hits or int(hits[1].replace(',', '')) <= n * 100 or not both and n > 1:
                break
        if sum(works.values()) >= (100 if by else 1):       # 출판사 이름이 다르게 적혀 몇 곳만 나오는 책이 있다
            break
    if not works:
        works, q = again(t, b['a'])
    libs = set()
    for key in most(works, 8):
        page = get('search/searchResultEditonList.do', **q, ufKey=key, bibPageSize=50)
        eds = {k: int(n.replace(',', '')) for k, n in re.findall(r"fnLibList\('(\d+)'[^>]*>\s*([\d,]+)\s*개관", page)}
        for k in most(eds, 4):
            libs.update(re.findall(r"fnPopupDetail\('(\d+)'", get('search/include/searchResultHoldingLib.do', bibKey=k)))
    return sorted(libs, key=int)


def again(t, author):
    """제목 표기가 조금 다른 책: 함께 적힌 영어·부제를 떼고 제목만으로 찾아, 제목이 거의 같고 지은이가 맞는 것만 받는다."""
    bare = re.sub(r'\([^)]*\)|\[[^\]]*\]|합본판|완전판|세트', ' ', t)
    cut = re.split(r'\s*[:;|]\s*|\s*[-–]\s+', bare)
    tries = [bare, cut[0], cut[-1]]
    tries += [re.sub(r"[A-Za-z][A-Za-z'’.&\s-]*", ' ', x) for x in tries if re.search('[가-힣]{2}', x)]
    who = [w for w in re.split(r'[,/;(]|\s외$', author) if len(norm(w)) > 1]
    pairs = [(x, who) for x in tries] + [(a, [t]) for a in who]            # 자료에 제목과 지은이가 바뀌어 적힌 책도 있다
    for kw, names in pairs:
        kw = re.sub(r'\s+', ' ', re.sub(r'[^\w\s]', ' ', kw)).strip()
        if len(norm(kw)) < 2:
            continue
        q = dict(tab='BKGM', keywordType1='title', keyword1=kw)
        page = get('search/searchResultList.do', **q, pageSize=100)
        out = {}
        for key, name, rest in re.findall(r"fnEdtionList\('(\d+)'\); return false;\">(.*?)</a>(.*?)</li>", page, re.S):
            n, name = re.search(r'<em>([\d,]+)</em>', rest), text(name)
            close = max((difflib.SequenceMatcher(None, norm(kw), x).ratio() for x in titles(name)), default=0) >= .88
            if n and close and any(same_author(name, w) for w in names) and not re.search('전자책|녹음|점자|전자자료|테이프', name):
                out[key] = int(n[1].replace(',', ''))
        if out:
            return out, q
    return {}, dict(tab='BKGM', keywordType1='title', keyword1=t)


def most(counts, cap):
    """소장처가 많은 것부터, 전체의 90%가 모일 때까지(많아도 cap 개)"""
    out, seen, total = [], 0, sum(counts.values())
    for k, n in sorted(counts.items(), key=lambda x: -x[1])[:cap]:
        if seen >= total * .9:
            break
        out.append(k)
        seen += n
    return out


def library(key):
    """도서관 번호 → [이름, 종류, 주소, 홈페이지]"""
    page = get('cooper/cooperDetail.do', recKey=key)
    row = {text(k): (text(v), v) for k, v in re.findall(r'<th scope="row">(.*?)</th>\s*<td[^>]*>(.*?)</td>', page, re.S)}
    pick = lambda *ks: next((row[k][0] for k in ks if k in row), '')
    home = re.search(r'href="(https?://[^"]+)"', row.get('홈페이지', ('', ''))[1])
    title = pick('도서관명', '기관명') or text((re.search(r'<caption>(.*?)</caption>|class="title">(.*?)<', page, re.S) or [''])[0])
    return [title, pick('도서관구분', '도서관종류', '구분', '관종'), pick('주소'), home[1].strip() if home else '', sorted(row)]


def save(c):
    with lock:
        with open(CACHE + '.tmp', 'w', encoding='utf-8') as f:
            json.dump(c, f, ensure_ascii=False)
        os.replace(CACHE + '.tmp', CACHE)


def collect(todo, work, into, c, label):
    with cf.ThreadPoolExecutor(10) as ex:
        jobs = {ex.submit(work, v): k for k, v in todo.items()}
        for n, j in enumerate(cf.as_completed(jobs), 1):
            try:
                into[jobs[j]] = j.result()
            except Exception as e:
                print('실패', label, jobs[j], e, flush=True)
            if n % 20 == 0 or n == len(jobs):
                save(c); print(label, n, '/', len(jobs), flush=True)


def shard(t):
    u = t.encode('utf-16-le')
    return sum(u[i] + u[i + 1] * 256 for i in range(0, len(u), 2)) % 128       # store.js 의 shard 와 같아야 한다


def write(c, books):
    libs = []
    for key, (name, kind, addr, home, _) in c['libs'].items():
        m = re.match(r'(전남광주|[가-힣]{2,3}?)(?:통합특별시|특별자치시|특별자치도|특별시|광역시|도|시)?\s+(\S+)', addr)
        area = m and AREAS.get(m[1])
        if kind != '공공' or not area or not name:
            continue
        town = '세종' if area == '세종' else m[2]
        if area == '전남' and town in GWANGJU:
            area = '광주'
        libs.append((area, town, name, home, key))
    # 순번은 모은 차례 그대로 둔다. 새 도서관은 뒤에만 붙으므로, 브라우저에 예전 파일이 남아 있어도 이름이 엇갈리지 않는다
    at = {x[4]: i for i, x in enumerate(libs)}
    files = [{} for _ in range(128)]
    for t in sorted(c['books']):
        if t in books:
            files[shard(t)][t] = sorted(at[k] for k in c['books'][t] if k in at)
    os.makedirs(OUT, exist_ok=True)
    put = lambda name, v: open(os.path.join(OUT, name), 'w', encoding='utf-8').write(json.dumps(v, ensure_ascii=False, separators=(',', ':')))
    put('libs.json', {'at': c['at'], 'libs': [[n, a, w, h] for a, w, n, h, _ in libs]})
    for i, f in enumerate(files):
        put(f'{i}.json', f)
    got = [v for f in files for v in f.values()]
    print('도서관', len(libs), '책', len(got), '못 찾은 책', sum(not v for v in got), '전체', len(books))


if __name__ == '__main__':
    books, count = {}, {}
    for v in json.load(open(os.path.join(ROOT, 'data.json'), encoding='utf-8'))['celebs'].values():
        for b in v['books']:
            books.setdefault(b['title'], {'t': b['title'], 'a': b.get('author') or '', 'p': b.get('publisher') or ''})
            count[b['title']] = count.get(b['title'], 0) + 1
    c = json.load(open(CACHE, encoding='utf-8')) if os.path.exists(CACHE) else {'books': {}, 'libs': {}}
    c['at'] = datetime.date.today().isoformat()
    limit = next((int(a[8:]) for a in sys.argv if a.startswith('--limit=')), None)
    if '--write-only' not in sys.argv:
        todo = sorted((t for t in books if t not in c['books']), key=lambda t: -count[t])[:limit]       # 많이 읽힌 책부터
        collect({t: books[t] for t in todo}, find, c['books'], c, '책')
        need = {k for v in c['books'].values() for k in v} - set(c['libs'])
        collect({k: k for k in sorted(need, key=int)}, library, c['libs'], c, '도서관')
    write(c, books)
