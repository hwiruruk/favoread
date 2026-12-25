"""최애의 책방 책마다 어느 공공도서관에 있는지 미리 모아 둔다 (인증키·하루 한도 없음).

국립중앙도서관 국가자료종합목록(KOLIS-NET) 통합검색 화면에서
  책 제목·지은이 → 같은 책의 판본 → 판본별 소장 도서관 → 도서관 주소
를 차례로 읽어 시·도별 파일로 저장한다. 방문자는 이 파일만 읽으므로 조회가 몇 번이든 상관없다.

  bookstore/library/서울.json = {"at": 날짜, "libs": [[이름, 시군구, 홈페이지]], "books": {예스24번호: [libs 순번]}}

공식 Open API가 아니라 공개 검색 화면을 읽으므로, 화면이 바뀌면 정규식을 고쳐야 한다.
서버에 부담을 주지 않게 동시 요청 4개에 매번 쉬고, 받은 결과는 캐시에 남겨 이어서 한다.
대출 중인지는 이 목록에 없다.

  python3 tools/build_library.py [캐시파일] [--limit=이번에 모을 권수] [--write-only]
"""
import concurrent.futures as cf, datetime, html, json, os, re, sys, threading, time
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


def main_title(s):
    s = re.sub(r'\[[^\]]*\]|\([^)]*\)', ' ', s)
    return norm(re.split(r'\s[:/=]\s|[:;]|\s/', s)[0])


def find(b):
    """책 한 권 → [도서관 번호]"""
    t, a = b['t'], re.split(r'[,(/]', b['a'])[0].strip()
    q = dict(tab='ALL', keywordType1='title', keyword1=t)
    page = get('search/searchResultAllList.do', **q, operator1='AND', keywordType2='author', keyword2=a)
    if 'searchParamForm' not in page:
        raise RuntimeError('검색 화면 형식이 바뀌었습니다')
    works = []
    for key, name, rest in re.findall(r"fnEdtionList\('(\d+)'\); return false;\">(.*?)</a>(.*?)</li>", page, re.S):
        n = re.search(r'<em>([\d,]+)</em>', rest)
        name = text(name)
        if n and main_title(name) == main_title(t) and not re.search('전자책|녹음자료|점자|전자자료', name):
            works.append((int(n[1].replace(',', '')), key))
    eds = {}
    for _, key in sorted(works, reverse=True)[:3]:
        page = get('search/searchResultEditonList.do', **q, ufKey=key, bibPageSize=50)
        for k, n in re.findall(r"fnLibList\('(\d+)'[^>]*>\s*([\d,]+)\s*개관", page):
            eds[k] = int(n.replace(',', ''))
    libs, seen, total = set(), 0, sum(eds.values())
    for k, n in sorted(eds.items(), key=lambda x: -x[1])[:8]:
        if seen >= total * .93:         # 판본이 많으면 소장처가 많은 것부터, 거의 다 모일 때까지만
            break
        seen += n
        libs.update(re.findall(r"fnPopupDetail\('(\d+)'", get('search/include/searchResultHoldingLib.do', bibKey=k)))
    return sorted(libs, key=int)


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
    with cf.ThreadPoolExecutor(4) as ex:
        jobs = {ex.submit(work, v): k for k, v in todo.items()}
        for n, j in enumerate(cf.as_completed(jobs), 1):
            try:
                into[jobs[j]] = j.result()
            except Exception as e:
                print('실패', label, jobs[j], e, flush=True)
            if n % 20 == 0 or n == len(jobs):
                save(c); print(label, n, '/', len(jobs), flush=True)


def write(c, books):
    out = {}
    for key, (name, kind, addr, home, _) in c['libs'].items():
        m = re.match(r'(전남광주|[가-힣]{2,3}?)(?:통합특별시|특별자치시|특별자치도|특별시|광역시|도|시)?\s+(\S+)', addr)
        area = m and AREAS.get(m[1])
        if kind != '공공' or not area or not name:
            continue
        town = '세종' if area == '세종' else m[2]
        if area == '전남' and town in GWANGJU:
            area = '광주'
        out.setdefault(area, {})[key] = [name, town, home]
    os.makedirs(OUT, exist_ok=True)
    for area, libs in out.items():
        keys = sorted(libs, key=lambda k: (libs[k][1], libs[k][0]))
        at = {k: i for i, k in enumerate(keys)}
        have = {g: sorted(at[k] for k in ks if k in at) for g, ks in c['books'].items() if g in books}
        with open(os.path.join(OUT, area + '.json'), 'w', encoding='utf-8') as f:
            json.dump({'at': c['at'], 'libs': [libs[k] for k in keys], 'books': have}, f, ensure_ascii=False, separators=(',', ':'))
    print({a: len(v) for a, v in out.items()}, '책', len(c['books']))


if __name__ == '__main__':
    d = json.load(open(os.path.join(ROOT, 'bookstore', 'books.json'), encoding='utf-8'))
    order = [i for t in d['table'] for i in t['b'] if isinstance(i, int)]
    order += [i for i in range(len(d['books'])) if i not in set(order)]
    books = {d['books'][i].get('g') or d['books'][i]['t']: d['books'][i] for i in order}
    c = json.load(open(CACHE, encoding='utf-8')) if os.path.exists(CACHE) else {'books': {}, 'libs': {}}
    c['at'] = c.get('at') or datetime.date.today().isoformat()
    limit = next((int(a[8:]) for a in sys.argv if a.startswith('--limit=')), None)
    if '--write-only' not in sys.argv:
        collect(dict([(g, b) for g, b in books.items() if g not in c['books']][:limit]), find, c['books'], c, '책')
        need = {k for v in c['books'].values() for k in v} - set(c['libs'])
        collect({k: k for k in sorted(need, key=int)}, library, c['libs'], c, '도서관')
    write(c, books)
