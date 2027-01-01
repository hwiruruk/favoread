import csv, datetime, os, json, re, html, subprocess, io, hashlib
from urllib.parse import parse_qs, quote, urlparse

BASE = "https://favorbook.co.kr/"
# 사이트 대표 공유 카드 (tools/make_og.py 가 그린다). 셀럽 한 명이 아닌 페이지의 og:image.
OG_SITE = BASE + 'og/_site.jpg'
OG_SITE_EN = BASE + 'og/_site-en.jpg'
NO_PHOTO = BASE + 'assets/no-photo.svg'

# ── Google Analytics 4 (gtag.js) ─────────────────────────────────
# 공개 페이지 <head> 최상단에 공통으로 삽입되는 측정 태그.
# 내부 관리 도구(editor/, cardnews/)는 noindex이며 통계를 왜곡하므로 제외한다.
GA_MEASUREMENT_ID = "G-42YXZRRS25"
# 봇 거르기: gtag.js 는 사람이 보고 있다는 신호(터치·클릭·키·휠)가 있거나
# 화면에 10초 머문 뒤에만 불러온다. 자동 브라우저(webdriver·headless)는 끝까지 안 부른다.
# 그 전의 gtag() 호출은 dataLayer 에 쌓였다가 불러온 뒤 전송된다.
# 손으로 쓴 페이지(index.html, bookstore/, match/ 등)에도 같은 코드가 있으니 함께 고친다.
GA_TAG = """  <!-- Google tag (gtag.js) -->
  <script>
    window.dataLayer = window.dataLayer || [];
    function gtag(){dataLayer.push(arguments);}
    gtag('js', new Date());
    gtag('config', '__GA_ID__');
    (function () {
      if (navigator.webdriver || /HeadlessChrome|PhantomJS/.test(navigator.userAgent)) return;
      // 실제 기기에 거의 없는 화면 크기 — 2026-12 싱가포르발 봇이 쓴 값
      if (/^(1280x1200|1366x1366)$/.test(screen.width + 'x' + screen.height)) return;
      var events = ['pointerdown', 'touchstart', 'keydown', 'wheel'];
      var done = false, seen = 0;
      function load() {
        if (done) return;
        done = true;
        clearInterval(timer);
        events.forEach(function (e) { removeEventListener(e, load, true); });
        var s = document.createElement('script');
        s.async = true;
        s.src = 'https://www.googletagmanager.com/gtag/js?id=__GA_ID__';
        document.head.appendChild(s);
      }
      events.forEach(function (e) { addEventListener(e, load, {capture: true, passive: true}); });
      var timer = setInterval(function () {
        if (document.visibilityState === 'visible' && ++seen >= 10) load();
      }, 1000);
    })();
  </script>
""".replace('__GA_ID__', GA_MEASUREMENT_ID)
TODAY = datetime.date.today().isoformat()

# 변경된 파일 추적: path → True/False (이번 실행에서 내용이 바뀐 경우 True)
changed_files = {}

def write_if_changed(path, content):
    """기존 파일 내용과 동일하면 쓰지 않음. lastmod 정확도용."""
    try:
        with open(path, 'r', encoding='utf-8') as f:
            if f.read() == content:
                changed_files[path] = False
                return False
    except FileNotFoundError:
        pass
    with open(path, 'w', encoding='utf-8') as f:
        f.write(content)
    changed_files[path] = True
    return True

def git_lastmod(path):
    """파일의 git 최종 커밋 날짜(YYYY-MM-DD). 미추적 파일은 TODAY."""
    try:
        r = subprocess.run(
            ['git', 'log', '-1', '--format=%cs', '--', path],
            capture_output=True, text=True, timeout=5, check=False
        )
        d = r.stdout.strip()
        return d if d else TODAY
    except Exception:
        return TODAY

def lastmod_for(path):
    """이번 실행에서 변경됐으면 TODAY, 아니면 git mtime."""
    if changed_files.get(path, False):
        return TODAY
    return git_lastmod(path)

# 셀럽·책 페이지의 lastmod는 파일이 아니라 '내용'이 바뀐 날로 적는다.
# 디자인·CSS만 고쳐도 파일이 모두 바뀌어 sitemap의 lastmod가 거의 전부
# 오늘이 되면, 구글은 lastmod를 믿지 않고 무시한다. 그러면 새 책이 들어온
# 페이지를 먼저 가져갈 신호가 사라진다. 그래서 페이지에 들어가는 데이터
# (책·코멘트·소개 등)의 지문과 그 지문이 처음 나온 날을 따로 적어 둔다.
PAGE_LASTMOD_FILE = 'data/page_lastmod.json'
try:
    with open(PAGE_LASTMOD_FILE, encoding='utf-8') as f:
        _page_lastmod = json.load(f)
except (FileNotFoundError, json.JSONDecodeError):
    _page_lastmod = {}
_page_lastmod_used = set()

def content_lastmod(path, data, seed=''):
    """data(페이지 내용을 결정하는 값)가 지난번과 같으면 적어 둔 날짜를,
    바뀌었으면 TODAY를 돌려준다. 처음 보는 페이지는 seed(모르면 git 날짜)."""
    fp = hashlib.sha1(json.dumps(data, ensure_ascii=False, sort_keys=True)
                      .encode('utf-8')).hexdigest()[:16]
    _page_lastmod_used.add(path)
    prev = _page_lastmod.get(path)
    if prev and prev.get('fp') == fp and prev.get('date'):
        return prev['date']
    if prev:
        date = TODAY
    else:
        date = (seed() if callable(seed) else seed) or git_lastmod(path)
    _page_lastmod[path] = {'fp': fp, 'date': date}
    return date

def save_page_lastmod():
    # 없어진 페이지는 지운다 — 같은 이름으로 다시 생기면 새 페이지로 본다
    kept = {p: v for p, v in _page_lastmod.items() if p in _page_lastmod_used}
    write_if_changed(PAGE_LASTMOD_FILE,
                     json.dumps(kept, ensure_ascii=False, indent=1, sort_keys=True) + '\n')

LINK_CLASS = (
    'inline-block px-3 py-1.5 border-2 border-ink rounded-none '
    'bg-white hover:bg-neo-yellow shadow-neo-sm hover:shadow-neo '
    'hover:-translate-y-0.5 transition-all text-[11px] sm:text-xs '
    'font-bold font-sans text-ink'
)

# ── 유틸리티 함수 ────────────────────────────────────────────────────

# 계정 노출을 원하지 않는 분 목록. data/source_credits.json 의 {"hide": ["계정", ...]} (없으면 아무도 숨기지 않는다)
try:
    with open('data/source_credits.json', encoding='utf-8') as _f:
        _SOURCE_HIDE = {str(x).lower().lstrip('@') for x in json.load(_f).get('hide', [])}
except (OSError, ValueError):
    _SOURCE_HIDE = set()


def source_credit(url, lang='ko'):
    """출처 URL에서 기여자 라벨(예: '@계정 님의 X 게시글')을 만든다. 모르면 ''."""
    try:
        u = urlparse(url)
    except Exception:
        return ''
    host = re.sub(r'^(www|m)\.', '', (u.netloc or '').lower())
    seg = [x for x in u.path.split('/') if x]
    ko = (lang == 'ko')
    if host in ('x.com', 'twitter.com'):
        if seg and seg[0] not in ('i', 'home', 'search', 'intent', 'hashtag') and seg[0].lower() not in _SOURCE_HIDE:
            h = '@' + seg[0]
            return (h + ' 님의 X 게시글') if ko else (h + "'s post on X")
        return 'X 게시글' if ko else 'Post on X'
    if host == 'blog.naver.com':
        if seg and seg[0] not in ('PostView.naver', 'PostView.nhn') and seg[0].lower() not in _SOURCE_HIDE:
            return (seg[0] + ' 님의 블로그 글') if ko else (seg[0] + "'s blog post")
        return '네이버 블로그 글' if ko else 'Naver blog post'
    if host == 'instagram.com':
        if seg and seg[0] not in ('p', 'reel', 'reels', 'stories', 'tv') and seg[0].lower() not in _SOURCE_HIDE:
            h = '@' + seg[0]
            return (h + ' 님의 인스타그램 게시글') if ko else (h + "'s Instagram post")
        return '인스타그램 게시글' if ko else 'Instagram post'
    if host in ('youtube.com', 'youtu.be'):
        return '유튜브 영상' if ko else 'YouTube video'
    if host.endswith('tistory.com'):
        return '블로그 글' if ko else 'Blog post'
    return ''

def source_button(url, label_text, lang='ko'):
    """출처 버튼. 기여자를 알 수 있으면 버튼 안에 '출처 : @계정 님의 X 게시글' 처럼 표기한다."""
    credit = source_credit(url, lang)
    if credit:
        label_text = '🔗 ' + ('출처 : ' if lang == 'ko' else 'Source : ') + esc(credit)
    else:
        label_text = label_text.replace('📺', '🔗')
    return ('<a class="rl-source" href="' + esc(url)
            + '" rel="nofollow noopener noreferrer" target="_blank">' + label_text + '</a>')

def esc(text):
    """HTML 특수문자 이스케이프"""
    return html.escape(text, quote=True)

def esc_xml(text):
    """XML용 이스케이프 (sitemap/feed)"""
    return (text
        .replace('&', '&amp;')
        .replace('<', '&lt;')
        .replace('>', '&gt;')
        .replace('"', '&quot;')
        .replace("'", '&apos;'))

def write_moved_page(path, target, lang='en'):
    """옛 주소에 남기는 이동 페이지. GitHub Pages라 301을 못 써서
    canonical + 즉시 이동(meta refresh) 조합을 쓴다 (/s/ 짧은 주소와 같은 방식)."""
    moved = 'This page has moved' if lang == 'en' else '페이지 주소가 바뀌었어요'
    write_if_changed(path,
        '<!DOCTYPE html>\n<html lang="' + lang + '">\n<head>\n'
        '  <meta charset="UTF-8">\n'
        '  <title>' + moved + '</title>\n'
        '  <link rel="canonical" href="' + esc(target) + '">\n'
        '  <meta http-equiv="refresh" content="0; url=' + esc(target) + '">\n'
        '  <script>location.replace(' + json.dumps(target) + ');</script>\n'
        '</head>\n<body>\n'
        '  <p>' + moved + ': <a href="' + esc(target) + '">' + esc(target) + '</a></p>\n'
        '</body>\n</html>\n')


# 그룹 주소가 바뀐 경우 (옛 slug → 새 slug). 그룹 페이지는 영문 그룹명에서 주소를
# 만들어서, 그룹명 오타를 고치면 주소도 바뀐다. 옛 주소엔 이동 페이지를 남긴다.
GROUP_SLUG_MOVED = {
    'courtis': 'cortis',   # 코르티스 영문 표기 오타(COURTIS) 수정
}


def safe_filename(name):
    """파일명 안전 변환"""
    return name.replace('/', '_').replace('\\', '_')

def safe_book_filename(title):
    """책 제목 → 안전한 파일명"""
    return title.replace('/', '_').replace('\\', '_').replace(':', '_').replace('"', '_').replace('?', '_')

def make_celeb_url(name):
    """셀럽 share 페이지 URL"""
    return BASE + 'share/' + quote(safe_filename(name), safe='') + '.html'

def make_book_url(title):
    """책 share 페이지 URL"""
    return BASE + 'share/book/' + quote(safe_book_filename(title), safe='') + '.html'

# ── 영문 페이지용 헬퍼 ───────────────────────────────────────────────
import unicodedata

def safe_en_filename(text):
    """영문 텍스트를 ASCII 슬러그로. 'The Vegetarian' → 'the-vegetarian'."""
    text = (text or '').lstrip('?').strip()
    text = unicodedata.normalize('NFKD', text)
    text = text.encode('ascii', 'ignore').decode('ascii')
    text = re.sub(r"[^\w\s-]", '', text).strip().lower()
    text = re.sub(r"[\s_]+", '-', text)
    text = re.sub(r"-+", '-', text)
    return text or 'untitled'

def clean_en(value):
    """`?The Vegetarian` 같은 미검수 제안값은 None 반환. 검수 완료 값만 사용."""
    if not value:
        return None
    v = value.strip()
    if not v or v.startswith('?'):
        return None
    return v

# 편집기의 "직역*" 버튼이 기계 번역한 값에는 끝에 ` *` 를 붙인다
# (editor/app.js의 cased + ' *'). 공식 영문판 제목이나 표준 로마자 표기가
# 확인되지 않았다는 뜻이라, 영문 페이지에서는 이 표시가 뭔지 알려줘야 한다.

def is_auto_translated(value):
    return bool(re.search(r'\*\s*$', (value or '').strip()))


def has_auto_translated(*values):
    """값 중 하나라도 직역 표시가 붙어 있으면 True."""
    return any(is_auto_translated(v) for v in values)


def plain_en(value):
    """직역 표시(*)를 뗀 값.

    *는 사람에게 '이건 기계 번역'이라고 알려주는 표시라 본문 목록에만 쓴다.
    alt·aria-label·메타 설명·구조화 데이터처럼 기계가 읽고 검색 결과에
    그대로 나오는 자리에서는 오타처럼 보이므로 뗀다.
    """
    return re.sub(r'\s*\*\s*$', '', (value or '').strip())


# ── 영문 책 제목 검수 (data/titles_en.json) ─────────────────────────
# tools/fetch_titles_en.py 가 원제·위키백과에서 모은 후보를 편집기의
# '🔤 영문 제목 검수' 창에서 사람이 고른 결과. data.csv 의 도서명_en 보다 우선한다.
#   approved  공식 영문판 제목 → value 그대로
#   none      공식 영문판 없음 → value 에 직역 표시(*)를 붙여서, 비었으면 영문 페이지에서 뺌
#   pending   아직 안 봄 → data.csv 값을 그대로 쓴다

# 사이트에 나가면 안 되는 흔적. tools/fetch_titles_en.py 의 PROBLEM_RULES 와 같이 고친다.
EN_TITLE_PROBLEMS = [
    (re.compile(r'\(\s*or\b', re.I), '"(or ...)" 대안 문구'),
    (re.compile(r'\bor similar\b|\bno (?:widely )?confirmed\b|\bofficial english\b'
                r'|\bunofficial\b|\bnot (?:officially )?translated\b', re.I), 'AI 설명 문구'),
    (re.compile(r'[가-힣ㄱ-ㅎㅏ-ㅣ]'), '한글이 섞임'),
]


def en_title_problem(title_ko, value):
    """영문 제목에 AI 답변 문구나 후보 나열이 섞였는지. 문제 없으면 None."""
    v = (value or '').strip()
    if not v:
        return None
    for rx, why in EN_TITLE_PROBLEMS:
        if rx.search(v):
            return why
    if ' / ' in v and '/' not in (title_ko or ''):
        return '"A / B" 후보 나열'
    return None


# 영문 제목 표기 원칙: 단어 첫 글자만 대문자 (Title Case).
# tools/fetch_titles_en.py 의 en_title_case(), editor/app.js 의 enTitleCase() 와 같은 규칙.
#   · 전부 대문자로 온 제목(THE WHITE BOOK)은 풀어서 맞추고, iPhone·BTS·1Q84 같은 표기는 그대로
#   · a, the, of, and 같은 짧은 말은 첫 단어·끝 단어·콜론 뒤가 아니면 소문자
#   · 영어가 아닌 제목(La lenteur)은 그 언어 관례가 달라 손대지 않는다
EN_TITLE_SMALL = {'a', 'an', 'the', 'and', 'but', 'or', 'nor', 'for', 'so', 'yet', 'as', 'at',
                  'by', 'in', 'of', 'on', 'to', 'up', 'via', 'with', 'from', 'into', 'onto',
                  'over', 'per', 'than', 'vs'}
EN_ROMAN_RE = re.compile(r'^(?=[ivxlcdm]+$)m{0,3}(cm|cd|d?c{0,3})(xc|xl|l?x{0,3})(ix|iv|v?i{0,3})$', re.I)
EN_FOREIGN_RE = re.compile(
    r"[àâäçéèêëîïôöùûüÿñãõáíóúōūāēīåøæœß]"
    r"|\b(?:le|la|les|des|du|l'|d'|et|der|das|und|ein|eine|um|uma|os|il|della|och|jag|het|een)\b",
    re.I)


def en_title_case(value):
    v = (value or '').strip()
    star = ''
    m = re.search(r'\s*\*\s*$', v)
    if m:
        star, v = ' *', v[:m.start()]
    if not v or EN_FOREIGN_RE.search(v):
        return v + star
    letters = [c for c in v if c.isalpha()]
    shouting = len(letters) > 3 and sum(c.isupper() for c in letters) / len(letters) > 0.8
    tokens = re.split(r'(\s+)', v)
    words = [i for i, t in enumerate(tokens) if t.strip()]
    for n, i in enumerate(words):
        w = tokens[i]
        core = re.sub(r"^\W+|\W+$", '', w)
        if not core:
            continue
        edge = n == 0 or n == len(words) - 1 or re.search(r'[:.?!—–]$', tokens[words[n - 1]])
        low = core.lower()
        if EN_ROMAN_RE.match(core) and (shouting or core.isupper()):
            new = core.upper()
        elif shouting or core.islower():
            base = low if shouting else core
            new = base if (low in EN_TITLE_SMALL and not edge) else base[:1].upper() + base[1:]
        elif low in EN_TITLE_SMALL and not edge and core[:1].isupper() and core[1:].islower():
            new = low
        else:
            new = core
        tokens[i] = w.replace(core, new, 1)
    return ''.join(tokens) + star


def load_titles_en():
    path = os.path.join('data', 'titles_en.json')
    if not os.path.exists(path):
        return {}
    try:
        with open(path, encoding='utf-8') as fp:
            return json.load(fp) or {}
    except (json.JSONDecodeError, OSError) as e:
        print('⚠️ data/titles_en.json 읽기 실패 — data.csv 값만 씁니다: %s' % e)
        return {}


_TITLES_EN_DOC = load_titles_en()
TITLES_EN = _TITLES_EN_DOC.get('titles') or {}
# 저자 영문 이름 검수 — 키는 data.csv 의 저자 칸 그대로. 같은 검수 창에서 제목과 함께 본다.
AUTHORS_EN = _TITLES_EN_DOC.get('authors') or {}
EN_TITLE_SKIPPED = {}   # 도서명 → 뺀 이유 (빌드 끝에 한 번에 알린다)


def resolve_title_en(title_ko, author_ko, csv_value):
    """검수 결과 > data.csv 순으로 영문 제목을 정하고, 문제 있는 값은 뺀다."""
    ent = TITLES_EN.get(title_ko + '|' + (author_ko or ''))
    value = csv_value
    if ent and ent.get('status') == 'approved' and (ent.get('value') or '').strip():
        value = ent['value'].strip()
    elif ent and ent.get('status') == 'none':
        v = re.sub(r'\s*\*\s*$', '', (ent.get('value') or '').strip())
        value = (v + ' *') if v else None
    why = en_title_problem(title_ko, value)
    if why:
        EN_TITLE_SKIPPED[title_ko] = '%s — %s' % (why, value)
        return None
    return en_title_case(value) if value else value


def resolve_author_en(author_ko, csv_value):
    """검수 결과 > data.csv 순으로 영문 저자를 정한다.

    approved 면 그 저자의 모든 행이 같은 표기(value)로, none 이면 value 에 * 을 붙여 나간다.
    미검수면 data.csv 값 그대로 (행마다 다를 수 있다).
    """
    ent = AUTHORS_EN.get((author_ko or '').strip())
    if not ent or ent.get('status') not in ('approved', 'none'):
        return csv_value
    v = re.sub(r'\s*\*\s*$', '', (ent.get('value') or '').strip())
    if not v or en_title_problem(author_ko, v):
        return csv_value
    return v if ent['status'] == 'approved' else v + ' *'


JA_KANA_RE = re.compile(r'[぀-ヿ]')
JA_HANGUL_RE = re.compile(r'[가-힣]')
# 알라딘 원제에 섞여 오는 옛 자체(한국 한자)를 일본 서점에서 쓰는 표기로 바꾼다 (자주 나오는 것만).
# 이름에 그대로 쓰는 龍·德 같은 글자는 넣지 않는다.
JA_OLD_KANJI = {ord(a): b for a, b in zip(
    '歲體驗國學藝寫眞對戀傳廣澤黑關醫兒總續讀假莊惡獻燈禮團雜迹聽驛樣說邊靜'
    '拔會圓氣與舊獨擧發實樂戰單營榮歸壞戲劍晝圖縣區變譯鐵點當黨聲處觀權兩亂佛來價參雙'
    '寶將專帶彈從應擇收數斷條樓歷殘淺溫滿燒爭狀畫盡碎禪稱經繪繼臺藏蟲裝覺覽觸證豐賣轉辭遲醉釋錢險隱靈顯驅髮鬪默齒',
    '歳体験国学芸写真対恋伝広沢黒関医児総続読仮荘悪献灯礼団雑跡聴駅様説辺静'
    '抜会円気与旧独挙発実楽戦単営栄帰壊戯剣昼図県区変訳鉄点当党声処観権両乱仏来価参双'
    '宝将専帯弾従応択収数断条楼歴残浅温満焼争状画尽砕禅称経絵継台蔵虫装覚覧触証豊売転辞遅酔釈銭険隠霊顕駆髪闘黙歯')}
# 한자만 있는 원제 중 일본어가 아닌 것(한국 고전·중국 작가)의 저자. 나머지 한자 원제는 일본 책으로 본다.
JA_NOT_JAPANESE_AUTHORS = {'이순신', '공자', '최술', '쯔진천', '류츠신', '위화', '천팅이'}


def script_lang(s):
    """글자로 짐작한 언어. tools/fetch_titles_en.py 의 script_lang() 과 같다.
    가나 ja, 한자만 han(일본어·중국어 모름), 키릴 ru, 라틴 latin …"""
    s = s or ''
    for rx, lang in ((r'[぀-ヿ]', 'ja'), (r'[一-鿿]', 'han'), (r'[Ѐ-ӿ]', 'ru'),
                     (r'[Ͱ-Ͽ]', 'el'), (r'[֐-׿]', 'he'), (r'[؀-ۿ]', 'ar'),
                     (r'[฀-๿]', 'th'), (r'[\u0980-\u09ff]', 'bn'), (r'[\u0900-\u097f]', 'hi'),
                     (r'[A-Za-zÀ-ɏ]', 'latin')):
        if re.search(rx, s):
            return lang
    return ''


NON_LATIN_LANGS = {'ja', 'zh', 'ru', 'uk', 'el', 'he', 'ar', 'fa', 'th'}


def _guess_native_lang(text, author_ko, hint=''):
    """글자와 단서(hint: 저자 원어 이름의 언어)로 언어 코드를 정한다. 모르면 ''."""
    sc = script_lang(text)
    base = (hint or '').split('-')[0]
    if sc == 'han':
        if base in ('ja', 'zh'):
            return hint
        return 'zh' if (author_ko or '').strip() in JA_NOT_JAPANESE_AUTHORS else 'ja'
    if sc == 'latin':
        return hint if base and base not in NON_LATIN_LANGS else ''
    return sc


def resolve_author_native(author_ko):
    """저자 원어 이름 (이름, 언어). 없으면 None.

    data/titles_en.json authors 의 native_status 가 approved 면 native_value,
    none 이면 없음, 정하지 않았으면 위키데이터·위키백과에서 찾은 첫 후보(native_candidates).
    """
    ent = AUTHORS_EN.get((author_ko or '').strip()) or {}
    st = ent.get('native_status')
    cands = ent.get('native_candidates') or []
    if st == 'none':
        return None
    v = ent.get('native_value') if st == 'approved' else (cands[0].get('name') if cands else '')
    v = (v or '').strip()
    if not v or JA_HANGUL_RE.search(v):
        return None
    # 자동 후보의 라틴 문자 이름은 본명·전체 이름이라(Eric Arthur Blair) 싣지 않는다. 사람이 정한 값은 둔다
    if st != 'approved' and script_lang(v) == 'latin':
        return None
    lang = next((c.get('lang') for c in cands if c.get('name') == v and c.get('lang')), '')
    if not lang:
        sc = script_lang(v)
        hint = next((c.get('lang') or '' for c in cands if script_lang(c.get('name')) == sc), '')
        lang = _guess_native_lang(v, author_ko, hint) if sc in ('han', 'latin') else sc
    return v, lang


def resolve_original(title_ko, author_ko):
    """원제 (제목, 언어). 없으면 None.

    data/titles_en.json 의 orig_status 가 approved 면 orig_value, none 이면 없음,
    정하지 않았으면 알라딘·예스24가 적어 둔 원제(original). 한글이 섞인 값은 원제가 아니다.
    한자만 있는 원제는 저자 원어 이름의 언어로 일본어·중국어를 가르고, 그것도 없으면
    JA_NOT_JAPANESE_AUTHORS 가 아닐 때 일본어로 본다.
    """
    ent = TITLES_EN.get((title_ko or '') + '|' + (author_ko or '').strip()) or {}
    st = ent.get('orig_status')
    if st == 'none':
        return None
    v = ((ent.get('orig_value') if st == 'approved' else ent.get('original')) or '').strip()
    if not v or JA_HANGUL_RE.search(v):
        return None
    nat = resolve_author_native(author_ko)
    sc = script_lang(v)
    if sc == 'latin':
        # 라틴 문자 원제는 영어·포르투갈어(Veronika decide morrer)를 글자로 못 가른다 — 모르면 비운다
        lang = nat[1] if nat and script_lang(nat[0]) == 'latin' else ''
    else:
        lang = _guess_native_lang(v, author_ko, nat[1] if nat else '')
    if lang == 'ja':
        v = re.sub(r'(?<=[゠-ヿ])[-―—]', 'ー', v)   # ゴ-ルデン・パレ―ド → ゴールデン・パレード
        v = v.translate(JA_OLD_KANJI)
    return v, lang


def original_title_ja(title_ko, author_ko):
    """일본어 원제. 없으면 ''. 한국어 책 페이지 제목 옆에 붙인다."""
    r = resolve_original(title_ko, author_ko)
    return r[0] if r and r[1] == 'ja' else ''


def _latin_key(s):
    s = unicodedata.normalize('NFKD', html.unescape(str(s or '')))
    return re.sub(r'[^0-9a-z]+', '', ''.join(c for c in s if not unicodedata.combining(c)).lower())


# 영어 원제로 볼 낱말. 다른 언어에도 흔한 a·i·in·no·me·on·de 는 넣지 않는다 (A hora da estrela)
EN_ORIG_WORDS = {
    'the', 'of', 'and', 'an', 'to', 'is', 'are', 'was', 'be', 'will', 'can', 'not', 'never', 'let',
    'you', 'your', 'my', 'we', 'our', 'he', 'she', 'his', 'her', 'they', 'their', 'it', 'its',
    'for', 'with', 'at', 'from', 'by', 'this', 'that', 'all', 'how', 'what', 'why', 'who', 'when',
    'where', 'there', 'do', "don't",
    'one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine', 'ten', 'twenty', 'thirty',
    'forty', 'fifty', 'sixty', 'seventy', 'eighty', 'ninety', 'hundred', 'thousand', 'nineteen',
}


def _en_words(s):
    return re.findall(r"[a-z][a-z']*", unicodedata.normalize('NFKD', html.unescape(str(s or ''))).lower())


def is_english_original(orig, title_en):
    """라틴 문자 원제가 영어인가. 영어 원서면 영문 제목과 나란히 둘 까닭이 없다
    (The Martian / Martian, Fifty Shades of Grey, 1984 / Nineteen Eighty-Four)."""
    if script_lang(orig) != 'latin' or EN_FOREIGN_RE.search(orig):
        return False
    a, b = _latin_key(orig), _latin_key(plain_en(title_en))
    if not a or (b and (a.startswith(b) or b.startswith(a))):
        return True
    words = _en_words(orig)
    if set(words) & EN_ORIG_WORDS:
        return True
    long_words = [w for w in words if len(w) >= 3]
    en_words = set(_en_words(plain_en(title_en)))
    return bool(long_words) and sum(w in en_words for w in long_words) / len(long_words) > 0.6


def en_original(title_ko, author_ko, title_en):
    """영문 페이지에서 영문 제목과 나란히 둘 원제 (제목, 언어). 영어 원서면 None."""
    r = resolve_original(title_ko, author_ko)
    if r and is_english_original(r[0], title_en):
        return None
    return r


def en_author_native(author_ko, author_en):
    """영문 페이지에 덧붙일 저자 원어 이름. 라틴 문자로 영어 이름과 같으면 None."""
    r = resolve_author_native(author_ko)
    if r and script_lang(r[0]) == 'latin' and _latin_key(r[0]) == _latin_key(plain_en(author_en)):
        return None
    return r


def lang_span(r):
    """(값, 언어) → <span lang="ja">村上春樹</span>. 글꼴(한자 자형)과 읽기 도구가 언어를 알게."""
    v, lang = r
    return '<span' + ((' lang="' + esc(lang) + '"') if lang else '') + '>' + esc(v) + '</span>'


# 영문 셀럽/책 페이지(자체 <style> 사용)용 각주
EN_TR_NOTE_CSS = (
    '    .tr-note { margin: 24px 0 0; padding: 10px 12px; background: #fff8e7; '
    'border-left: 4px solid #000; font-size: 13px; line-height: 1.5; color: #444; }\n'
)
EN_TR_NOTE_TEXT = (
    'Book titles and author names marked with an asterisk (<strong>*</strong>) are '
    'machine-translated from Korean. No official English edition was confirmed for '
    'them, so read them as approximations of the Korean original shown next to them.'
)
EN_TR_NOTE_HTML = '  <p class="tr-note">' + EN_TR_NOTE_TEXT + '</p>\n'


# ── 책등(spine) ──────────────────────────────────────────────────────
# 예스24는 표지와 같은 상품 ID로 책등 이미지를 준다.
#   표지  https://image.yes24.com/goods/91901136/L
#   책등  https://image.yes24.com/goods/91901136/side
# 그래서 표지 URL만 있으면 책등 URL이 나온다. 다만 상품이 있다고 책등
# 사진까지 있는 건 아니다(아래 NO_SPINE). 없으면 표지에서 가장 많이 쓰인
# 색(spine_color)으로 칠한 색 책등으로 대신한다.

YES24_ID_RE = re.compile(r'image\.yes24\.com/goods/(?:detail/)?(\d+)', re.I)


def yes24_goods_id(url):
    """예스24 이미지 URL에서 상품 ID를 뽑는다. 못 뽑으면 None."""
    m = YES24_ID_RE.search(url or '')
    return m.group(1) if m else None


def yes24_spine_url(cover_url):
    """표지 URL에서 예스24 책등 이미지 URL을 유도. 못 하면 None."""
    gid = yes24_goods_id(cover_url)
    return 'https://image.yes24.com/goods/' + gid + '/side' if gid else None


YES24_PRODUCT_RE = re.compile(r'yes24\.com/(?:product/)?goods/(?:detail/)?(\d+)', re.I)


def yes24_book_url(title, link='', cover_url=''):
    """예스24 책 정보 페이지 URL.
    '도서 정보' 칸의 예스24 상품 URL → 예스24 표지 URL의 상품 ID → 제목 검색 순으로 찾는다."""
    m = YES24_PRODUCT_RE.search(html.unescape(link or ''))
    gid = m.group(1) if m and 'image.yes24.com' not in (link or '') else None
    gid = gid or yes24_goods_id(cover_url)
    if gid:
        return 'https://www.yes24.com/product/goods/' + gid
    return 'https://www.yes24.com/product/search?domain=BOOK&query=' + quote(title)


def normalize_spine_value(v):
    """spines.json 값을 책등 이미지 URL로 맞춘다.

    손으로 채워 넣기 쉽게 세 가지를 다 받는다.
      · 상품 번호만          "13137546"
      · 예스24 상품 페이지 URL "https://www.yes24.com/product/goods/13137546"
      · 책등 이미지 URL 그대로 "https://image.yes24.com/goods/13137546/side"
    """
    v = str(v or '').strip()
    if not v:
        return None
    if v.isdigit():
        return 'https://image.yes24.com/goods/' + v + '/side'
    m = re.search(r'yes24\.com/(?:product/)?goods/(?:detail/)?(\d+)', v, re.I)
    if m:
        return 'https://image.yes24.com/goods/' + m.group(1) + '/side'
    return v if v.startswith('http') else None


NO_SPINE_RE = re.compile(r'goods (\d+)')


def load_spines():
    """tools/fetch_spines.py 가 채운 두 표. 없으면 빈 표 둘.

    spines  제목 → 책등 URL
    misses  제목 → 넘긴 이유. 그중 '책등 이미지 없음 (goods N)'은 상품은
            찾았지만 책등 사진이 없더라는 기록이라, 제목 → 상품 ID로 읽어
            둔다. 표지에서 책등을 유도하지 않을 근거가 된다.
    """
    path = os.path.join('data', 'spines.json')
    if not os.path.exists(path):
        return {}, {}
    try:
        with open(path, encoding='utf-8') as fp:
            doc = json.load(fp) or {}
    except (json.JSONDecodeError, OSError) as e:
        print('⚠️ data/spines.json 읽기 실패 — 표지 URL에서만 유도합니다: %s' % e)
        return {}, {}
    out = {}
    for title, v in (doc.get('spines') or {}).items():
        u = normalize_spine_value(v)
        if u:
            out[str(title).strip()] = u
        else:
            print('⚠️ data/spines.json 의 %r 값을 알아볼 수 없어 건너뜁니다: %r' % (title, v))
    no_spine = {}
    for title, reason in (doc.get('misses') or {}).items():
        if '책등 이미지 없음' not in str(reason):
            continue
        m = NO_SPINE_RE.search(str(reason))
        if m:
            no_spine[str(title).strip()] = m.group(1)
    return out, no_spine


SPINES, NO_SPINE = load_spines()


def spine_image_url(title, cover_url):
    """배치가 찾아둔 책등이 우선. 없으면 표지 URL에서 유도.

    표지가 예스24라고 책등 사진까지 있는 건 아니다. 없는 자리에는 예스24가
    '이미지 준비중' 안내 그림을 404가 아니라 200으로 내려준다. 배치가
    확인해 둔 상품이면 아예 부르지 않는다 — 브라우저에서 비율로 걸러내기는
    하지만(SPINE_IMG_GUARD), 그 전에 잠깐 비치는 걸 막는다.
    """
    t = (title or '').strip()
    if t in SPINES:
        return SPINES[t]
    if t in NO_SPINE and NO_SPINE[t] == yes24_goods_id(cover_url):
        return None
    return yes24_spine_url(cover_url)


def spine_tint(title):
    """책등 이미지가 없을 때 쓸 색. 제목에서 만들어 항상 같은 색이 나온다."""
    h = 0
    for ch in (title or ''):
        h = (h * 31 + ord(ch)) & 0xFFFFFFFF
    hue = h % 360
    sat = 32 + (h >> 9) % 26          # 32~57%
    lig = 26 + (h >> 17) % 22         # 26~47% — 흰 글자가 읽히는 범위
    return 'hsl(' + str(hue) + ',' + str(sat) + '%,' + str(lig) + '%)'


def load_cover_colors():
    """tools/cover_colors.py 가 채운 표 — 표지 URL → 표지 대표색("#rrggbb")."""
    path = os.path.join('data', 'cover_colors.json')
    if not os.path.exists(path):
        return {}
    try:
        with open(path, encoding='utf-8') as fp:
            doc = json.load(fp) or {}
    except (json.JSONDecodeError, OSError) as e:
        print('⚠️ data/cover_colors.json 읽기 실패 — 제목으로 만든 색을 씁니다: %s' % e)
        return {}
    return {u: c for u, c in (doc.get('colors') or {}).items()
            if re.fullmatch(r'#[0-9a-fA-F]{6}', str(c or ''))}


COVER_COLORS = load_cover_colors()


def is_light_color(hex_color):
    """밝은 바탕이면 True — 흰 제목이 안 읽히니 검은 글자로 바꾼다.

    기준 0.179는 흰 글자와 검은 글자의 대비가 같아지는 밝기다. 이보다 밝으면
    검은 글자가 더 잘 읽힌다. 예전 기준(0.4)에서는 중간 톤 바탕에 흰 글자가
    올라가 흐릿했다.
    """
    r, g, b = (int(hex_color[i:i + 2], 16) / 255 for i in (1, 3, 5))
    lin = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in (r, g, b)]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2] > 0.179


def spine_color(title, cover_url):
    """색 책등 바탕색과 밝은지 여부. 표지 대표색이 있으면 그 색, 없으면 제목에서 만든 색."""
    c = COVER_COLORS.get((cover_url or '').strip())
    if c:
        return c, is_light_color(c)
    return spine_tint(title), False


# 미리 연결해 둘 이미지 호스트. 표지를 예스24로 옮긴 뒤로 알라딘 표지는
# 몇 권뿐이라, 모든 페이지에 알라딘을 걸어두면 쓰지도 않을 연결을 연다.
# 그래서 그 페이지가 실제로 부르는 호스트만 적는다.
IMAGE_HOSTS = ('image.yes24.com', 'image.aladin.co.kr')


def image_preconnect(*parts):
    """페이지 마크업에 실제로 나온 이미지 호스트만 preconnect로 적는다."""
    hay = ''.join(p or '' for p in parts)
    out = ''
    for host in IMAGE_HOSTS:
        if host in hay:
            out += ('  <link rel="preconnect" href="https://' + host + '">\n'
                    '  <link rel="dns-prefetch" href="https://' + host + '">\n')
    return out


SPINE_H = 310                        # 책등 높이는 모두 같게


def spine_width(title):
    """두께도 책마다 조금씩. 얇은 책 두꺼운 책이 섞여야 책장처럼 보인다.

    예스24 책등 사진이 붙는 책은 사진 비율대로 폭이 정해진다.
    사진이 없어 색 책등으로 그리는 책만 이 값을 쓴다. 실제 책은 높이가 두께의
    10배 남짓이라, 그보다 넓으면 책등이 납작하고 뭉툭해 보인다.
    """
    h = 0
    for ch in (title or ''):
        h = (h * 13 + ord(ch)) & 0xFFFFFFFF
    return 24 + h % 10                # 24~33px


# 책등에 적는 제목 — 서점 목록 제목을 그대로 쓰면 부제까지 다 들어가
# "하버드 상위 1퍼센트의 비밀 (2021 리커버 에디션) - 신호를 차단하고…"가 된다.
# 실제 책등에는 본제목만 찍히므로 부제와 끝에 붙은 판형 표기를 뗀다.
# 링크와 툴팁에는 원래 제목을 그대로 남긴다.
SPINE_SUBTITLE_RE = re.compile(r'\s+[-–—]\s+')
SPINE_TRAILING_RE = re.compile(r'\s*[\(\[][^)\]]*[\)\]]\s*$')


def spine_title(title):
    t = (title or '').strip()
    t = SPINE_SUBTITLE_RE.split(t)[0]
    t = SPINE_TRAILING_RE.sub('', t).strip()
    return t or (title or '').strip()


# 색 책등 제목은 세로 한 줄이라 글자 수가 곧 길이다. 기본 크기로 넘치면
# 말줄임(…) 대신 글자를 줄여 끝까지 보이게 한다.
SPINE_FS = 10                        # 기본 글자 크기 (너무 크면 책등이 답답해 보인다)
SPINE_FS_MIN = 8                     # 이보다 작아지면 읽기 어려우니 여기서 멈춘다
SPINE_TEXT_PAD = 14                  # .sp-t 위아래 여백
# 세로쓰기에서 한 글자가 잡아먹는 높이(em). 브라우저에서 직접 재서 넣었다 —
# 한글은 글자 칸에 줄 간격이 더해져 1em보다 훨씬 크다.
SPINE_EM_KO = 1.56
SPINE_EM_ETC = 0.65


def spine_font_size(title):
    """책등 높이 안에 제목이 다 들어가는 글자 크기."""
    em = 0.0
    for ch in (title or ''):
        em += SPINE_EM_KO if ord(ch) > 0x2E7F else SPINE_EM_ETC
    if em <= 0:
        return SPINE_FS
    room = SPINE_H - SPINE_TEXT_PAD * 2
    return max(SPINE_FS_MIN, min(SPINE_FS, int(room / em)))


# 예스24가 책등 사진이 없는 책에 '이미지 준비중' 안내 그림을 대신 내려준다.
# 404가 아니라 200으로 오므로 onerror로는 못 거른다. 대신 비율을 본다 —
# 진짜 책등은 아주 홀쭉하고(가로/세로 0.1~0.3), 안내 그림은 표지처럼 네모나다(0.65쯤).
# 걸리면 이미지를 지워 색 책등 + 제목으로 떨어뜨린다.
SPINE_MAX_RATIO = 0.4
SPINE_IMG_GUARD = (
    ' onerror="this.parentNode.classList.add(\'sp-fail\');this.remove()"'
    ' onload="if(this.naturalWidth/this.naturalHeight>' + str(SPINE_MAX_RATIO) + ')'
    '{this.parentNode.classList.add(\'sp-fail\');this.remove()}"'
)


# 책장 이미지로 저장 — 한국어 share 페이지와 /en/ 페이지가 함께 쓴다.
#
# 책장(책등)과 그 아래 표지 목록을 함께 PNG로 내려받는다. NEW 표시와 함께 추천한
# 셀럽 목록은 빼고, 인물 사진도 넣지 않는다 — 독서 리스트만 오려 공유하는 용도다.
#
# html2canvas는 처음 누를 때만 받아 온다. 이 페이지는 평소엔 자바스크립트가
# 거의 없는 정적 페이지라 미리 받아 둘 이유가 없다.
#
# 섹션을 통째로 넘기면 html2canvas가 숨겨 둔 쪽(display:none)까지 그려 버려서,
# 책등을 보고 있는데 목록이 찍히는 일이 있었다. 그래서 '지금 보이는 상자'
# 하나만 넘기고, 제목과 출처 한 줄은 그린 뒤에 캔버스에 직접 얹는다.
#
# 외부 이미지(예스24·알라딘)는 CORS 헤더가 없어 캔버스를 오염시킨다.
# 그리는 동안만 이미지 프록시 주소로 바꿔 두고 끝나면 되돌린다.
SHELF_CAPTURE_JS_TEMPLATE = (
    '  <script>\n'
    '  (function () {\n'
    '    var btns = [document.getElementById("shelf-cap"), document.getElementById("shelf-cap-clear"), document.getElementById("shelf-cap-list")]\n'
    '      .filter(Boolean);\n'
    '    if (!btns.length) return;\n'
    '    var H2C = "https://cdnjs.cloudflare.com/ajax/libs/html2canvas/1.4.1/html2canvas.min.js";\n'
    '    var PROXY = "https://images.weserv.nl/?url=";\n'
    '    var PAPER = "#fcfaf5";\n'
    '    var FONT = \'-apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif\';\n'
    '    // 캔버스 한계. 넘기면 빈 그림이 나오거나 아예 실패한다. 사파리는 한 변보다\n'
    '    // 넓이를 먼저 막는다(약 1677만 픽셀). 제목·여백을 얹을 몫을 빼고 잡는다.\n'
    '    var MAX_SIDE = 32767, MAX_AREA = 14000000;\n'
    '\n'
    '    /* 어느 한 걸음이라도 영영 안 끝나면 버튼이 "저장 중…"에 갇힌다.\n'
    '       모든 걸음에 시간 제한을 걸어 둔다. */\n'
    '    function guard(p, ms, tag) {\n'
    '      return new Promise(function (ok, no) {\n'
    '        var t = setTimeout(function () { no(new Error("시간 초과: " + tag)); }, ms);\n'
    '        Promise.resolve(p).then(\n'
    '          function (v) { clearTimeout(t); ok(v); },\n'
    '          function (e) { clearTimeout(t); no(e); });\n'
    '      });\n'
    '    }\n'
    '\n'
    '    function loadH2C() {\n'
    '      if (window.html2canvas) return Promise.resolve();\n'
    '      return new Promise(function (ok, no) {\n'
    '        var s = document.createElement("script");\n'
    '        s.src = H2C; s.onload = ok; s.onerror = no;\n'
    '        document.head.appendChild(s);\n'
    '      });\n'
    '    }\n'
    '    /* 사진을 받는 길은 셋이다. 예스24가 CORS를 허용하면 바로 받는 게 가장 빠르고 안전하다\n'
    '       (엣지의 추적 방지가 외부 프록시를 막아도 상관없다). 안 되면 프록시를 차례로 쓴다. */\n'
    '    var PROXY2 = "https://wsrv.nl/?url=";\n'
    '    function proxied(u, base) {\n'
    '      if (!u || u.indexOf("data:") === 0) return u;\n'
    '      return base + encodeURIComponent(u.replace(/^https?:\\/\\//i, "")) + "&output=jpg&q=92";\n'
    '    }\n'
    '    function probe(u, ms) {\n'
    '      return new Promise(function (ok) {\n'
    '        var im = new Image(), t = setTimeout(function () { im.onload = im.onerror = null; ok(false); }, ms);\n'
    '        im.crossOrigin = "anonymous"; im.referrerPolicy = "no-referrer";\n'
    '        im.onload = function () { clearTimeout(t); ok(im.naturalWidth > 0); };\n'
    '        im.onerror = function () { clearTimeout(t); ok(false); };\n'
    '        im.src = u;\n'
    '      });\n'
    '    }\n'
    '    function firstWorking(list, i) {\n'
    '      if (i >= list.length) return Promise.resolve(null);\n'
    '      return probe(list[i], 6000).then(function (good) { return good ? list[i] : firstWorking(list, i + 1); });\n'
    '    }\n'
    '    /* 받아질 길을 먼저 화면 밖에서 찾고, 찾은 주소로만 바꾼다. 그래서 저장을 누를 때\n'
    '       책등 사진이 색 책등으로 깜빡 바뀌지 않는다. 셋 다 안 되는 것만 감춰서\n'
    '       색 책등으로 떨어뜨린다 — 반쯤 그려진 그림이 남는 것보다 낫다.\n'
    '       화면 밖 표지는 loading="lazy"라 주소만 바꿔서는 받아 오지 않는다.\n'
    '       건드린 것은 끝나고 모두 원래대로 되돌린다. */\n'
    '    function swapImages(root) {\n'
    '      var undo = [];\n'
    '      /* 같은 사진은 한 번만 시험한다(책등과 표지가 같은 주소를 쓴다). 그리고 동시에 6장까지만\n'
    '         받는다 — 사파리는 한 서버에 몇 개만 동시에 열어 주므로, 수십 장을 한꺼번에 시험하면\n'
    '         뒤쪽 사진은 줄을 서는 동안 6초가 지나 멀쩡한데도 실패로 처리되고 다음 길로 넘어간다.\n'
    '         그 시간이 쌓여 "저장 중…"이 몇 분씩 이어졌다. */\n'
    '      var cache = {}, active = 0, waiting = [];\n'
    '      function next() { if (waiting.length && active < 6) waiting.shift()(); }\n'
    '      function queued(fn) {\n'
    '        return new Promise(function (ok) {\n'
    '          function run() { active++; fn().then(function (v) { active--; ok(v); next(); }); }\n'
    '          if (active < 6) run(); else waiting.push(run);\n'
    '        });\n'
    '      }\n'
    '      function resolveSrc(src) {\n'
    '        if (!cache[src]) {\n'
    '          cache[src] = queued(function () {\n'
    '            return firstWorking([src, proxied(src, PROXY), proxied(src, PROXY2)], 0);\n'
    '          });\n'
    '        }\n'
    '        return cache[src];\n'
    '      }\n'
    '      var jobs = [].slice.call(root.querySelectorAll("img")).map(function (img) {\n'
    '        var src = img.getAttribute("src"), lazy = img.getAttribute("loading"), cors = img.getAttribute("crossorigin");\n'
    '        var par = img.parentNode, hid = false;\n'
    '        // 접어 둔 표지처럼 화면에 안 그려지는 그림은 찍히지도 않는다. 건드리지 않는다.\n'
    '        if (!img.getClientRects().length) return Promise.resolve();\n'
    '        undo.push(function () {\n'
    '          img.onload = img.onerror = null;\n'
    '          if (lazy != null) img.setAttribute("loading", lazy);\n'
    '          if (cors == null) img.removeAttribute("crossorigin"); else img.setAttribute("crossorigin", cors);\n'
    '          img.style.display = "";\n'
    '          if (hid && par) par.classList.remove("sp-fail");\n'
    '          if (src != null) img.setAttribute("src", src);\n'
    '        });\n'
    '        function drop() {\n'
    '          // 주소까지 떼어 둔다. 남겨 두면 복사본 쪽에서 또 기다린다.\n'
    '          img.removeAttribute("src");\n'
    '          img.style.display = "none";\n'
    '          if (par && par.classList && par.classList.contains("sp") && !par.classList.contains("sp-fail")) {\n'
    '            par.classList.add("sp-fail"); hid = true;\n'
    '          }\n'
    '        }\n'
    '        if (!src || src.indexOf("data:") === 0) return Promise.resolve();\n'
    '        return resolveSrc(src).then(function (url) {\n'
    '          if (!url) { drop(); return; }\n'
    '          return new Promise(function (done) {\n'
    '            var t = setTimeout(function () { drop(); done(); }, 6000);\n'
    '            img.onload = function () { clearTimeout(t); done(); };\n'
    '            img.onerror = function () { clearTimeout(t); drop(); done(); };\n'
    '            img.removeAttribute("loading");\n'
    '            img.crossOrigin = "anonymous";\n'
    '            if (img.getAttribute("src") === url && img.complete && img.naturalWidth) { clearTimeout(t); done(); return; }\n'
    '            img.src = url;\n'
    '          });\n'
    '        });\n'
    '      });\n'
    '      // 전체 대기에도 상한을 둔다. 넘으면 받아진 것만으로 그린다.\n'
    '      var ready = Promise.race([\n'
    '        Promise.all(jobs),\n'
    '        new Promise(function (ok) { setTimeout(ok, 45000); })\n'
    '      ]);\n'
    '      return { ready: ready, undo: undo };\n'
    '    }\n'
    '\n'
    '    /* 아이폰에서 버튼이 "저장 중…"에 멈춰 있던 진짜 이유.\n'
    '\n'
    '       html2canvas는 찍을 상자만 보는 게 아니라 문서를 통째로 복사한 뒤,\n'
    '       사파리에서는 그 복사본 안의 <img>가 하나도 빠짐없이 다 받아지기를\n'
    '       기다린다(시간 제한 없음). 그런데 지금 안 보고 있는 쪽 — 책등을 보는\n'
    '       중이면 목록의 표지 수십 장 — 은 hidden 안에 있고 loading="lazy"라\n'
    '       사파리에서는 영영 받아지지 않는다. 그래서 그 기다림이 끝나지 않는다.\n'
    '\n'
    '       찍는 동안만 그런 그림의 주소를 떼어 둔다. 주소가 없는 <img>는\n'
    '       기다릴 것이 없다고 보고 바로 넘어간다. 아직 안 받아진 것만 건드리니\n'
    '       화면에서 사라지는 그림은 없다. */\n'
    '    function muteUnloaded(view) {\n'
    '      var off = [];\n'
    '      [].slice.call(document.images).forEach(function (img) {\n'
    '        if ((view.contains(img) && img.getClientRects().length) || img.complete) return;\n'
    '        off.push([img, img.getAttribute("src")]);\n'
    '        img.removeAttribute("src");\n'
    '      });\n'
    '      return off;\n'
    '    }\n'
    '    function unmute(off) {\n'
    '      off.forEach(function (p) {\n'
    '        if (p[0].parentNode && p[1] != null) p[0].setAttribute("src", p[1]);\n'
    '      });\n'
    '    }\n'
    '\n'
    '    /* 긴 목록은 두 배로 찍으면 사파리 캔버스 한계를 넘는다. 넘칠 만큼만 줄인다. */\n'
    '    function fitScale(w, h) {\n'
    '      var s = Math.min(2, MAX_SIDE / w, MAX_SIDE / h, Math.sqrt(MAX_AREA / (w * h)));\n'
    '      return Math.max(0.5, s);\n'
    '    }\n'
    '\n'
    '    /* 찍은 그림 둘레에 여백을 두고 제목과 출처를 얹는다 */\n'
    '    function compose(inner, clear) {\n'
    '      var pad = Math.round(inner.width * 0.035) + 16;\n'
    '      var fs = Math.max(26, Math.round(inner.width / 24));\n'
    '      var head = Math.round(fs * 2.2), foot = Math.round(fs * 1.9);\n'
    '      var c = document.createElement("canvas");\n'
    '      c.width = inner.width + pad * 2;\n'
    '      c.height = inner.height + head + foot;\n'
    '      var g = c.getContext("2d");\n'
    '      // 투명 배경으로 받을 때는 종이색을 깔지 않는다\n'
    '      if (!clear) { g.fillStyle = PAPER; g.fillRect(0, 0, c.width, c.height); }\n'
    '      g.fillStyle = "#111";\n'
    '      g.font = "800 " + fs + "px " + FONT;\n'
    '      g.textBaseline = "middle"; g.textAlign = "left";\n'
    '      g.fillText(__TITLE__, pad, head / 2);\n'
    '      g.drawImage(inner, pad, head);\n'
    '      g.fillStyle = "#8a8578";\n'
    '      g.font = "600 " + Math.round(fs * 0.62) + "px " + FONT;\n'
    '      g.textAlign = "right"; g.textBaseline = "bottom";\n'
    '      g.fillText("favorbook.co.kr", c.width - pad, c.height - Math.round(foot * 0.35));\n'
    '      return c;\n'
    '    }\n'
    '\n'
    '    /* 책등 줄은 오른쪽에 투명한 빈칸이 남기도 한다. 마지막 책등 끝까지만 남기고 자른다. */\n'
    '    function trimRight(c, pad) {\n'
    '      var w = c.width, h = c.height, d;\n'
    '      try { d = c.getContext("2d").getImageData(0, 0, w, h).data; } catch (e) { return c; }\n'
    '      var last = -1, x, y;\n'
    '      for (x = w - 1; x >= 0 && last < 0; x--) {\n'
    '        for (y = 0; y < h; y++) { if (d[(y * w + x) * 4 + 3] > 8) { last = x; break; } }\n'
    '      }\n'
    '      if (last < 0) return c;\n'
    '      var nw = Math.min(w, last + 1 + pad);\n'
    '      if (nw >= w) return c;\n'
    '      var o = document.createElement("canvas");\n'
    '      o.width = nw; o.height = h;\n'
    '      o.getContext("2d").drawImage(c, 0, 0);\n'
    '      return o;\n'
    '    }\n'
    '\n'
    '    /* 사파리는 큰 캔버스에서 toBlob이 null을 주기도 한다. 그때는 주소로 받는다. */\n'
    '    function toBlob(c) {\n'
    '      return new Promise(function (ok, no) {\n'
    '        if (!c.toBlob) { no(new Error("toBlob 없음")); return; }\n'
    '        c.toBlob(function (b) { b ? ok(b) : no(new Error("toBlob null")); }, "image/png");\n'
    '      }).catch(function () {\n'
    '        var d = c.toDataURL("image/png");\n'
    '        var bin = atob(d.slice(d.indexOf(",") + 1));\n'
    '        var buf = new Uint8Array(bin.length);\n'
    '        for (var i = 0; i < bin.length; i++) buf[i] = bin.charCodeAt(i);\n'
    '        return new Blob([buf], { type: "image/png" });\n'
    '      });\n'
    '    }\n'
    '\n'
    '    function download(blob, clear, kind) {\n'
    '      var url = URL.createObjectURL(blob);\n'
    '      var a = document.createElement("a");\n'
    '      a.href = url; a.rel = "noopener";\n'
    '      a.download = kind === "list" ? __FILE__.replace(/\\.png$/, __LIST__ + ".png")\n'
    '        : clear ? __FILE__.replace(/\\.png$/, __CLEAR__ + ".png") : __FILE__;\n'
    '      document.body.appendChild(a);\n'
    '      a.click();\n'
    '      a.remove();\n'
    '      setTimeout(function () { URL.revokeObjectURL(url); }, 6000);\n'
    '    }\n'
    '\n'
    '    function capture(btn) {\n'
    '      // 표지 저장: 표지 격자만(접어 둔 줄까지 전부). 책등 보기에서는 책등 한 줄. 리스트 저장: 독서 리스트만.\n'
    '      var kind = btn.id === "shelf-cap-list" ? "list" : "cover";\n'
    '      var clear = btn.id === "shelf-cap-clear";\n'
    '      var view = document.getElementById("shelf-area") || document.getElementById("shelf");\n'
    '      if (!view) return;\n'
    '      var shelf = document.getElementById("shelf");\n'
    '      var covers = document.getElementById("covers"), rlist = document.getElementById("rlist");\n'
    '      var strip = kind === "cover" && !!shelf && !view.classList.contains("show-covers");\n'
    '      var target = strip ? shelf : kind === "list" ? (rlist || view) : (covers || view);\n'
    '      if (strip) { clear = true; shelf.classList.add("is-strip"); }\n'
    '      var reopen = kind === "cover" && !strip && view.classList.contains("covers-collapsed");\n'
    '      if (reopen) view.classList.remove("covers-collapsed");\n'
    '      var was = btn.textContent;\n'
    '      btns.forEach(function (b) { b.disabled = true; });\n'
    '      btn.textContent = __BUSY__;\n'
    '      var swap = null, muted = null;\n'
    '      // 저장하는 그림에는 NEW 표시와 함께 추천한 셀럽 목록을 넣지 않는다.\n'
    '      // html2canvas가 문서를 복사할 때 이 클래스도 따라가서 복사본에서만 빠진 채 그려진다.\n'
    '      view.classList.add("is-capturing");\n'
    '      // 화면에 보이는 그대로 담는다. 표지를 접어 둔 상태면 보이는 3줄만, 펼쳤으면 전체.\n'
    '      // 책등 글꼴(코펍 바탕체)은 글자를 처음 그릴 때 받아 온다. 안 받아진 채 찍으면 기본 바탕체로 나온다.\n'
    '      var fontReady = document.fonts && document.fonts.load\n'
    '        ? guard(document.fonts.load("300 10px \\"KoPubWorld Batang\\"", "가나다abc"), 8000, "글꼴").catch(function () {})\n'
    '        : Promise.resolve();\n'
    '      guard(Promise.all([loadH2C(), fontReady]), 15000, "html2canvas").then(function () {\n'
    '        swap = swapImages(target);\n'
    '        return swap.ready;\n'
    '      }).then(function () {\n'
    '        muted = muteUnloaded(target);\n'
    '        // 책등은 상자 왼쪽에만 서 있어서 그대로 찍으면 오른쪽이 휑하다.\n'
    '        // 내용이 실제로 차지한 폭까지만 자른다.\n'
    '        if (strip) {\n'
    '          // scrollWidth는 책등 사진이 들어오기 전 폭이 섞여 오른쪽이 휑해진다. 마지막 책등의 오른쪽 끝까지만 잰다.\n'
    '          var sl = shelf.getBoundingClientRect().left, sr = 0;\n'
    '          [].forEach.call(shelf.children, function (ch) {\n'
    '            var cb = ch.getBoundingClientRect();\n'
    '            if (cb.right > sr) sr = cb.right;\n'
    '          });\n'
    '          var sw = Math.ceil(sr - sl) + 14, sh = shelf.offsetHeight;\n'
    '          var sc = fitScale(sw, sh);\n'
    '          return guard(html2canvas(shelf, {\n'
    '            backgroundColor: null, scale: sc,\n'
    '            useCORS: true, logging: false, imageTimeout: 8000,\n'
    '            width: sw, height: sh, windowWidth: Math.max(document.documentElement.clientWidth, sw + 40),\n'
    '          }).then(function (c) { return trimRight(c, Math.round(8 * sc)); }), 40000, "그리기");\n'
    '        }\n'
    '        var left = target.getBoundingClientRect().left, right = 0;\n'
    '        [].forEach.call(target.children, function (ch) {\n'
    '          var b = ch.getBoundingClientRect();\n'
    '          if (b.right > right) right = b.right;\n'
    '        });\n'
    '        var w = right > left ? Math.ceil(right - left) + 4 : target.offsetWidth;\n'
    '        w = Math.min(w, target.offsetWidth);\n'
    '        return guard(html2canvas(target, {\n'
    '          backgroundColor: clear ? null : PAPER, scale: fitScale(w, target.offsetHeight),\n'
    '          useCORS: true, logging: false, imageTimeout: 8000,\n'
    '          width: w, windowWidth: document.documentElement.clientWidth,\n'
    '        }), 40000, "그리기");\n'
    '      }).then(function (inner) {\n'
    '        // data: 주소는 길어지면 브라우저가 파일 이름을 무시한다. Blob으로 넘긴다.\n'
    '        return guard(toBlob(strip ? inner : compose(inner, clear)), 25000, "내보내기");\n'
    '      }).then(function (blob) {\n'
    '        download(blob, clear, kind);\n'
    '      }).catch(function (e) {\n'
    '        console.error(e);\n'
    '        alert(__FAIL__ + "\\n(" + (e && e.message ? e.message : e) + ")");\n'
    '      }).then(function () {\n'
    '        if (swap) swap.undo.forEach(function (f) { f(); });\n'
    '        if (muted) unmute(muted);\n'
    '        view.classList.remove("is-capturing");\n'
    '        if (reopen) view.classList.add("covers-collapsed");\n'
    '        if (shelf) shelf.classList.remove("is-strip");\n'
    '        btns.forEach(function (b) { b.disabled = false; });\n'
    '        btn.textContent = was;\n'
    '      });\n'
    '    }\n'
    '    btns.forEach(function (b) {\n'
    '      b.addEventListener("click", function () { capture(b); });\n'
    '    });\n'
    '  })();\n'
    '  </script>\n'
)


def cover_tile(title, cover_url, anchor, added, alt):
    """표지 보기의 한 칸. 표지가 없으면 제목을 적은 빈 표지.
    누르면 예스24로 나가지 않고 아래 본 목록의 같은 책(#b번호)으로 부드럽게 내려간다
    (SHELF_VIEW_JS). 예스24 링크는 목록 카드의 표지·제목·'책 정보' 버튼에 그대로 있다."""
    inner = (('<img src="' + esc(cover_url) + '" alt="' + esc(alt) + '" loading="lazy">')
             if (cover_url or '').startswith('http')
             else '<span class="cv-no">' + esc(title) + '</span>')
    return ('    <a class="cv" href="#' + anchor + '" title="' + esc(title) + '">' + inner + '</a>\n')


def cover_shelf_html(tiles):
    """표지 보기 — 책 전체를 격자로 늘어놓는다."""
    return ''.join(tiles)


# 표지가 이 권수를 넘으면 처음엔 3줄까지만 보이고 마지막 줄은 흐리게 가린다(5열 기준 15권).
# 열 수가 바뀌어도(4열·3열) 3줄이 되도록 CSS가 nth-child 로 자른다. 그 아래 목록이 멀어지는 걸 막는다.
COVER_COLLAPSE_OVER = 15


def covers_collapsed_class(n):
    return ' covers-collapsed' if n > COVER_COLLAPSE_OVER else ''


def covers_more_html(n, lang='ko'):
    if n <= COVER_COLLAPSE_OVER:
        return ''
    label = ('표지 전체 ' + str(n) + '권 보기 \u25BE') if lang == 'ko' else ('Show all ' + str(n) + ' covers \u25BE')
    return ('    <div class="covers-more"><button type="button" class="sh-cap" id="covers-more-btn">'
            + label + '</button></div>\n')


def shelf_view_tabs(spine_label, cover_label):
    """책장 보기 전환 — 표지 / 책등. 표지가 기본이고, 누른 쪽은 다음 방문에도 기억한다."""
    return ('        <span class="view-tabs" role="group">'
            '<button type="button" class="vt" data-view="cover" aria-pressed="true">' + cover_label + '</button>'
            '<button type="button" class="vt" data-view="spine" aria-pressed="false">' + spine_label + '</button>'
            '</span>\n')


SHELF_VIEW_JS = (
    '  <script>\n'
    '  (function () {\n'
    '    var area = document.getElementById("shelf-area");\n'
    '    var tabs = document.querySelectorAll(".view-tabs .vt");\n'
    '    if (!area || !tabs.length) return;\n'
    '    function set(v, save) {\n'
    '      area.classList.toggle("show-covers", v === "cover");\n'
    '      tabs.forEach(function (t) { t.setAttribute("aria-pressed", String(t.dataset.view === v)); });\n'
    '      if (save) { try { localStorage.setItem("shelfView2", v); } catch (e) {} }\n'
    '    }\n'
    '    var saved = null;\n'
    '    try { saved = localStorage.getItem("shelfView2"); } catch (e) {}\n'
    '    if (saved === "spine") set("spine", false);\n'
    '    tabs.forEach(function (t) { t.addEventListener("click", function () { set(t.dataset.view, true); }); });\n'
    '    var more = document.getElementById("covers-more-btn");\n'
    '    if (more) more.addEventListener("click", function () { area.classList.remove("covers-collapsed"); });\n'
    # 표지·책등·NEW 칸을 누르면 본 목록의 그 책(#b번호)으로 부드럽게 내려가 화면 가운데에 세운다
    '    var sec = document.getElementById("shelf-sec") || area;\n'
    '    var still = window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches;\n'
    '    var flashT;\n'
    '    sec.addEventListener("click", function (e) {\n'
    '      if (e.defaultPrevented || e.button || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;\n'
    '      var a = e.target.closest && e.target.closest("a[href^=\\"#b\\"]");\n'
    '      if (!a) return;\n'
    '      var id = a.getAttribute("href").slice(1);\n'
    '      var el = document.getElementById(id);\n'
    '      if (!el || !el.classList.contains("rl-item")) return;\n'
    '      e.preventDefault();\n'
    '      el.scrollIntoView({ behavior: still ? "auto" : "smooth", block: "center" });\n'
    '      try { history.replaceState(null, "", "#" + id); } catch (err) {}\n'
    '      var prev = sec.querySelector(".rl-item.rl-flash");\n'
    '      if (prev) prev.classList.remove("rl-flash");\n'
    '      clearTimeout(flashT);\n'
    '      var done = false;\n'
    '      function arrive() {\n'
    '        if (done) return; done = true;\n'
    '        window.removeEventListener("scrollend", arrive);\n'
    '        el.classList.remove("rl-flash"); void el.offsetWidth; el.classList.add("rl-flash");\n'
    '        el.setAttribute("tabindex", "-1");\n'
    '        try { el.focus({ preventScroll: true }); } catch (err) {}\n'
    '        flashT = setTimeout(function () { el.classList.remove("rl-flash"); }, 1900);\n'
    '      }\n'
    '      if (still) arrive();\n'
    '      else { window.addEventListener("scrollend", arrive); setTimeout(arrive, 900); }\n'
    '    });\n'
    '  })();\n'
    '  </script>\n'
)


def shelf_capture_js(busy, filename, fail, headline, clear_suffix='_투명', list_suffix='_리스트'):
    """언어별 문구만 갈아 끼운다. clear_suffix 는 투명 배경 파일 이름 끝에 붙는다."""
    j = lambda v: json.dumps(v, ensure_ascii=False)
    return (SHELF_CAPTURE_JS_TEMPLATE
            .replace('__CLEAR__', j(clear_suffix))
            .replace('__LIST__', j(list_suffix))
            .replace('__BUSY__', j(busy))
            .replace('__FILE__', j(filename))
            .replace('__FAIL__', j(fail))
            .replace('__TITLE__', j(headline)))


# 책장 CSS — 한국어 share 페이지와 /en/ 페이지가 함께 쓴다.
# 책장(책등)은 독서 리스트 맨 위에 늘 보이고, 그 아래로 표지 목록이 이어진다.
SHELF_CSS = (
    '    .shelf-head { display: flex; align-items: baseline; justify-content: space-between; gap: 12px; flex-wrap: wrap; }\n'
    '    .shelf-head h2 { margin-bottom: 0; border-bottom: none; padding-bottom: 0; }\n'
    '    .shelf-tabs { display: flex; gap: 6px; flex-wrap: wrap; }\n'
    '    .sh-cap { font: inherit; font-size: 12px; font-weight: 700; cursor: pointer; padding: 5px 12px;\n'
    '              background: #fff; color: #000; border: 2px solid #000; box-shadow: 2px 2px 0 0 #000; }\n'
    '    .sh-cap:hover { background: #fde047; }\n'
    '    .sh-cap[disabled] { opacity: .55; cursor: default; }\n'
    # 보기 전환 (책등 / 표지)
    '    .view-tabs { display: inline-flex; border: 2px solid #000; box-shadow: 2px 2px 0 0 #000; background: #fff; }\n'
    '    .vt { font: inherit; font-size: 12px; font-weight: 700; padding: 5px 10px; background: #fff; color: #000; border: 0; cursor: pointer; }\n'
    '    .vt + .vt { border-left: 2px solid #000; }\n'
    '    .vt[aria-pressed="true"] { background: #000; color: #fff; }\n'
    # 표지 보기 — 책등 대신 표지를 격자로 늘어놓는다
    # 한 줄 5권(표지 ~150px). 예전 auto-fill 84px 는 데스크톱에서 9권씩 들어가 87권짜리 목록의 표지가 자글자글했다.
    # 화면 폭에 따라 열 수를 고정한다: 5열 → 700px 이하 4열 → 480px 이하 3열(auto-fill).
    '    .covers { display: none; grid-template-columns: repeat(5, minmax(0, 1fr)); gap: 22px 18px; margin: 14px 0 22px; }\n'
    '    .show-covers .covers { display: grid; }\n'
    # 처음엔 3줄까지만(5열 15권 · 4열 12권 · 3열 9권), 마지막 줄은 아래 그라데이션으로 흐리게 가린다
    '    .covers-more { display: none; }\n'
    '    .show-covers.covers-collapsed .covers .cv:nth-child(n+16) { display: none; }\n'
    '    .show-covers.covers-collapsed .covers-more { display: flex; position: relative; z-index: 1; height: 150px; margin: -172px 0 22px;\n'
    '        align-items: flex-end; justify-content: center; pointer-events: none;\n'
    '        background: linear-gradient(to bottom, rgba(252,250,245,0) 0%, rgba(252,250,245,.85) 55%, #fcfaf5 100%); }\n'
    '    .covers-more .sh-cap { pointer-events: auto; padding: 8px 18px; font-size: 13px; }\n'
    '    .show-covers .shelf { display: none; }\n'
    '    .cv { position: relative; display: block; aspect-ratio: 2/3; border: 1.5px solid #000; box-shadow: 2px 2px 0 0 #000;\n'
    '          background: #f4f4f0; overflow: hidden; color: #000; text-decoration: none; transition: transform .12s; }\n'
    '    .cv:hover { transform: translateY(-3px); text-decoration: none; }\n'
    '    .cv img { width: 100%; height: 100%; object-fit: cover; display: block; }\n'
    '    .cv-no { display: flex; height: 100%; align-items: center; justify-content: center; padding: 6px;\n'
    '             font-size: 11px; font-weight: 700; line-height: 1.3; text-align: center; word-break: keep-all; }\n'
    # 이미지 저장 — 접힌 상태면 보이는 3줄만 담고, 흐린 가림막과 '전체 보기' 버튼은 빼고 찍는다
    '    .is-capturing .covers-more, .is-capturing .taste { display: none !important; }\n'
    # 책장 — 책등을 같은 높이로 세워 바닥에 붙여 늘어놓는다. 선반 판(검은 바닥)은 두지 않는다.
    '    .shelf { --sh-h: ' + str(SPINE_H) + 'px;\n'
    '             display: flex; flex-wrap: wrap; align-items: flex-end; gap: 11px 1px;\n'
    '             margin: 14px 0 22px; padding: 0 8px; }\n'
    # 최근 추가된 책 칸 — 본 목록 위에 따로 모은다
    '    .new-sec { margin: 12px 0 6px; padding: 8px 12px; background: #fffbe6; border: 1.5px dashed #000; }\n'
    '    .new-sec[open] { padding-bottom: 2px; }\n'
    '    .new-sec-h { display: flex; align-items: center; gap: 8px; margin: 0; font-size: 13px; font-weight: 700; cursor: pointer; list-style: none; }\n'
    '    .new-sec-h::-webkit-details-marker { display: none; }\n'
    '    .new-sec[open] .new-sec-h { margin-bottom: 10px; }\n'
    '    .new-sec-more { margin-left: auto; font-size: 12px; text-decoration: underline; }\n'
    '    .new-sec-more::after { content: attr(data-show) " ▾"; }\n'
    '    .new-sec[open] .new-sec-more::after { content: attr(data-hide) " ▴"; }\n'
    '    .rl-item { scroll-margin-top: 16px; }\n'
    '    .rl-item:target { outline: 3px solid #fde047; outline-offset: 2px; }\n'
    '    .rl-item:focus { outline: none; }\n'
    # 표지·책등을 눌러 내려온 카드 — 노란 테두리와 바탕이 잠깐 떴다가 서서히 사라진다
    '    .rl-item.rl-flash { animation: rl-flash 1.8s ease-out; }\n'
    '    @keyframes rl-flash { 0%, 30% { outline: 3px solid #fde047; outline-offset: 3px; background-color: #fffbe6; }\n'
    '                          100% { outline: 3px solid rgba(253,224,71,0); outline-offset: 3px; background-color: #fff; } }\n'
    '    @media (prefers-reduced-motion: reduce) { .rl-item.rl-flash { animation-duration: .01s; outline: 3px solid #fde047; outline-offset: 3px; } }\n'
    '    .new-tiles { display: flex; flex-wrap: wrap; gap: 12px; padding-bottom: 10px; }\n'
    '    .new-tile { width: 84px; color: #000; text-decoration: none; display: flex; flex-direction: column; gap: 5px; }\n'
    '    .new-tile:hover { text-decoration: none; transform: translateY(-2px); }\n'
    '    .nt-cover { display: block; width: 84px; aspect-ratio: 2/3; border: 1.5px solid #000; box-shadow: 2px 2px 0 0 #000; background: #f4f4f0; overflow: hidden; }\n'
    '    .nt-cover img { width: 100%; height: 100%; object-fit: cover; display: block; }\n'
    '    .nt-no-cover { display: flex; width: 100%; height: 100%; align-items: center; justify-content: center; font-size: 22px; }\n'
    '    .nt-title { font-size: 12px; font-weight: 700; line-height: 1.3; word-break: keep-all; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }\n'
    '    .rl-new-tag { font-size: 9px; font-weight: 800; letter-spacing: .06em; line-height: 1; padding: 3px 5px;\n'
    '                  background: #fde047; color: #000; border: 1.5px solid #000; }\n'
    '    .sp { position: relative; flex: none; width: auto; height: var(--sh-h);\n'
    '          background: var(--c, #555); border: 1px solid rgba(0,0,0,.45); border-radius: 2px 2px 0 0;\n'
    '          box-shadow: inset -3px 0 6px rgba(0,0,0,.28), inset 3px 0 5px rgba(255,255,255,.14);\n'
    '          overflow: hidden; text-decoration: none; transition: transform .12s; }\n'
    '    .sp:hover { transform: translateY(-7px); z-index: 2; text-decoration: none; }\n'
    # 색 책등의 제목 — 세로쓰기 한 줄. 길면 말줄임한다.
    # 실제 책등 이미지가 오면 그 위에 덮여 안 보인다.
    # align-items를 stretch로 둬야 안쪽 i의 높이가 확정된다. flex-start면 높이가
    # 내용 기준이 되고, 거기에 max-height:100%를 걸면 엉뚱한 값으로 풀려서
    # 제목이 중간에 잘린다.
    '    .sp-t { position: absolute; inset: 0; display: flex; align-items: stretch;\n'
    '            justify-content: center; padding: 14px 2px; overflow: hidden; }\n'
    # 책등 제목은 바탕(세리프)으로 — 시스템 고딕은 책등에 얹으면 안내문처럼 보인다.
    # 굵기 300이라 kopubworld.css의 light 한 벌만 받는다(swap).
    # 바탕체 획이 가늘어 검은 책등에서는 흐려 보인다. 같은 색 외곽선으로 획을 살짝
    # 두껍게 하고, 바깥에 촘촘한 그림자를 둘러 중간 톤 바탕에서도 글자를 띄운다.
    '    .sp-t i { writing-mode: vertical-rl; text-orientation: mixed; font-style: normal;\n'
    '              white-space: nowrap; overflow: hidden; text-overflow: ellipsis;\n'
    '              font-family: "KoPubWorld Batang", "Noto Serif KR", Batang, serif;\n'
    '              font-size: var(--fs, 10px); font-weight: 300; line-height: 1; letter-spacing: .02em; color: #fff;\n'
    '              text-shadow: 0 0 1px rgba(0,0,0,.35); }\n'
    '    .sp-i { position: relative; z-index: 1; display: block;\n'
    '            height: 100%; width: auto; max-width: 92px; object-fit: fill; }\n'
    # 책등 이미지가 없거나 못 불러오면 색 책등 폭으로 돌아간다
    '    .sp.no-img, .sp.sp-fail { width: var(--w, 28px); }\n'
    # 책등 사진이 없는 책은 표지 대표색 한 가지로 칠한다. 그림자는 은은하게, 제목은 세로로 얹는다.
    "    .sp.no-img { box-shadow: inset -2px 0 5px rgba(0,0,0,.14), inset 2px 0 4px rgba(255,255,255,.1); }\n"
    # 표지가 밝은 색이면 흰 제목이 묻히므로 검은 글자로 바꾼다
    "    .sp.sp-light .sp-t i { color: #111; text-shadow: none; }\n"
    # 책등 보기에서 저장할 때만 쓰는 모양 — 실제 책장 사진처럼 책등만 가로 한 줄로 세운다.
    # 책마다 간격을 두고 모서리를 둥글게 한다. 그림자·음영 없이 플랫하게, 배경은 칠하지 않는다(투명 PNG).
    # 화면 폭과 상관없이 한 줄이라 높이는 늘 같게 되돌린다.
    '    .shelf.is-strip { flex-wrap: nowrap; gap: 0 2px; width: max-content; max-width: none;\n'
    '                      margin: 0; padding: 4px 4px; --sh-h: ' + str(SPINE_H) + 'px; }\n'
    '    .shelf.is-strip .sp { border: 0; border-radius: 9px; box-shadow: none; transform: none; }\n'
    '    .shelf.is-strip .sp.no-img, .shelf.is-strip .sp.sp-fail { width: var(--w, 28px); }\n'
    '    .shelf.is-strip .sp-i { max-width: 92px; }\n'
    '    .shelf.is-strip .sp-t i { font-size: var(--fs, 10px); }\n'
    # 그림으로 저장할 때: html2canvas는 세로쓰기 글자의 윗부분을 상자 밖으로 그려 overflow:hidden 에 잘라 먹힌다
    # (어→거, 엘→겔). 저장하는 동안만 상자를 열어 두고 줄 높이를 넉넉히 준다.
    '    .is-capturing .sp-t i, .shelf.is-strip .sp-t i { overflow: visible; text-overflow: clip; line-height: 1.5;\n'
    # html2canvas는 세로쓰기 글자를 칸 왼쪽으로 치우쳐 그린다(글자 크기의 0.3배쯤). 저장할 때만 되돌려 가운데로 맞춘다.
    '                                                 position: relative; left: .3em; }\n'
    '    .shelf.is-strip .sp-t { padding: 14px 2px; }\n'
    # 이미지로 저장하는 동안에는 NEW 표시와 함께 추천한 셀럽 목록을 뺀다
    '    .is-capturing .rl-new, .is-capturing .rl-shared, .is-capturing .rl-comment { display: none !important; }\n'
    # 좁은 화면에서는 한 줄에 너무 적게 들어가므로 조금 줄인다
    # 좁은 화면에서는 책등을 낮추므로 글자도 그 비율(235/310)만큼 줄인다
    '    @media (max-width: 700px) { .covers { grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 16px 14px; }\n'
    '                                 .show-covers.covers-collapsed .covers .cv:nth-child(n+13) { display: none; } }\n'
    '    @media (max-width: 480px) { .covers { grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 14px 12px; }\n'
    '                                 .show-covers.covers-collapsed .covers .cv:nth-child(n+10) { display: none; }\n'
    '                                 .show-covers.covers-collapsed .covers-more { height: 120px; margin-top: -142px; }\n'
    '                                 .shelf { --sh-h: 235px; }\n'
    '                                 .sp.no-img, .sp.sp-fail { width: calc(var(--w, 28px) * .88); }\n'
    '                                 .sp-i { max-width: 70px; }\n'
    '                                 .sp-t i { font-size: calc(var(--fs, 10px) * .76); }\n'
    '                                 .sp-t { padding: 10px 2px; } }\n'
)

# 일본어·중국어 표기 — 본문에는 드러내지 않고 Person의 alternateName과 meta keywords에만 쓴다.
# 실제 쓰이는 이름 표기만 data/names_ja_zh.json에 손으로 넣는다(없는 셀럽은 건너뜀).
try:
    with open('data/names_ja_zh.json', encoding='utf-8') as _f:
        NAMES_JA_ZH = json.load(_f)
except OSError:
    NAMES_JA_ZH = {}

def ja_zh_names(name):
    e = NAMES_JA_ZH.get(name) or {}
    out = []
    for k in ('ja', 'zh-CN', 'zh-TW'):
        for v in e.get(k, []):
            if v and v not in out:
                out.append(v)
    return out


def make_en_celeb_url(name_en):
    return BASE + 'en/share/' + safe_en_filename(name_en) + '.html'

def make_en_book_url(title_en):
    return BASE + 'en/share/book/' + safe_en_filename(title_en) + '.html'

# ── '링크 복사' 버튼 ─────────────────────────────────────────────────
#
# 페이지에 직접 들어온 사람도 짧은 주소를 바로 가져갈 수 있게 한다.
# 한글 주소는 주소창에서 복사하면 퍼센트 인코딩돼 60~200자가 된다.

COPY_BTN_CSS = (
    '    .heart-row { display: flex; flex-wrap: wrap; align-items: center; gap: 10px; }\n'
    '    .copy-btn { display: inline-flex; align-items: center; gap: 6px; padding: 7px 14px; border: 2px solid #000; background: #fde047; box-shadow: 2px 2px 0 0 #000; font-family: inherit; font-size: 14px; font-weight: 800; color: #000; cursor: pointer; transition: transform .1s, box-shadow .1s, background .1s; }\n'
    '    .copy-btn:hover { transform: translate(-1px,-1px); box-shadow: 3px 3px 0 0 #000; background: #fef08a; }\n'
    '    .copy-btn:active { transform: none; box-shadow: 1px 1px 0 0 #000; }\n'
    '    .copy-btn.done { background: #86efac; }\n'
    '    a.shelf-link { background: #a7f3d0; text-decoration: none; }\n'
    '    a.shelf-link:hover { background: #6ee7b7; text-decoration: none; }\n'
)

# 한/영 전환 버튼 — body 를 기준으로 잡아 넓은 화면에서도 본문 칸 오른쪽 위에 붙는다
LANG_TOGGLE_CSS = (
    '    body { position: relative; }\n'
    '    .lang-toggle { position: absolute; top: 16px; right: 20px; display: flex; gap: 6px; }\n'
)


def copy_btn_html(url, label='🔗 공유 링크 복사', done='복사했어요!'):
    return ('<button class="copy-btn" type="button"'
            ' data-url="' + esc(url) + '" data-done="' + esc(done) + '"'
            ' title="' + esc(url) + '">' + esc(label) + '</button>')


def bookstore_link_html(name, label, base=BASE):
    """최애의 책방(3D)에서 이 사람 책장 앞으로 바로 가는 버튼. 책방이 ?star=이름 을 읽는다."""
    return ('<a class="copy-btn shelf-link" href="' + base + 'bookstore/?star='
            + quote(name, safe='') + '">' + esc(label) + '</a>')


COPY_BTN_JS = (
    '  <script>\n'
    '  document.querySelectorAll(".copy-btn").forEach(function (b) {\n'
    '    b.addEventListener("click", function () {\n'
    '      var u = b.dataset.url, was = b.textContent;\n'
    '      function done() {\n'
    '        b.textContent = b.dataset.done; b.classList.add("done");\n'
    '        setTimeout(function () { b.textContent = was; b.classList.remove("done"); }, 1600);\n'
    '      }\n'
    '      function fallback() {\n'
    '        var ta = document.createElement("textarea");\n'
    '        ta.value = u; ta.style.cssText = "position:fixed;top:-9999px;left:-9999px";\n'
    '        document.body.appendChild(ta); ta.focus(); ta.select();\n'
    '        try { document.execCommand("copy"); done(); } catch (e) { prompt(was, u); }\n'
    '        document.body.removeChild(ta);\n'
    '      }\n'
    '      if (navigator.clipboard && navigator.clipboard.writeText) {\n'
    '        navigator.clipboard.writeText(u).then(done, fallback);\n'
    '      } else { fallback(); }\n'
    '    });\n'
    '  });\n'
    '  </script>\n'
)


# ── 하트 버튼 ────────────────────────────────────────────────────────
#
# 방문자가 셀럽·책에 하트를 누르고 모두가 같은 하트 수를 본다.
# 동작과 모양은 assets/hearts.js가, 하트 수는 tools/hearts-worker/가 맡는다.
# hearts.js에 서버 주소가 없으면 버튼은 hidden 그대로 남아 보이지 않는다.
#
# 키는 한국어 이름·제목이라 한국어와 영문 페이지의 하트 수가 합쳐진다.

# 이 작가들의 책은 하트 버튼 없이 숫자만 보여 준다 (worker.js의 BURST_AUTHORS와 같이 맞춘다).
NO_HEART_AUTHORS = ['박노해']
NO_HEART_KEYS = set()   # data.json을 만들 때 채운다


def heart_btn_html(key, label, small=False):
    if key in NO_HEART_KEYS:
        return '<span class="heart-count" data-heart-count="' + esc(key) + '" hidden></span>'
    return ('<button type="button" class="heart-btn' + (' sm' if small else '') + '"'
            ' data-heart="' + esc(key) + '" aria-pressed="false"'
            ' aria-label="' + esc(label) + '" title="' + esc(label) + '" hidden>'
            '<span class="heart-ico" aria-hidden="true">♡</span>'
            '<span class="heart-n"></span></button>')


def celeb_heart_key(name):
    return 'c:' + name


def book_heart_key(title):
    return 'b:' + title.strip()


def group_heart_key(name):
    return 'g:' + name


HEART_JS = '  <script src="' + BASE + 'assets/hearts.js" defer></script>\n'

# ── 업데이트 내역 (git log of data.csv) ─────────────────────────────

def _parse_csv_pairs(text):
    """data.csv 본문 → (celeb, title) 페어 집합. 비어있으면 빈 set."""
    pairs = set()
    if not text or not text.strip():
        return pairs
    rdr = csv.reader(io.StringIO(text))
    try:
        hdr = next(rdr)
    except StopIteration:
        return pairs
    def find(kws):
        for i, h in enumerate(hdr):
            hl = h.lower()
            if any(k in hl for k in kws) and '_en' not in hl and '이미지' not in hl:
                return i
        return -1
    ci_name = find(['연예인', '이름', '인물'])
    ci_title = find(['도서명', '제목', '책'])
    if ci_name < 0:
        return pairs
    for row in rdr:
        if len(row) <= ci_name:
            continue
        name = (row[ci_name] or '').strip()
        title = (row[ci_title] or '').strip() if 0 <= ci_title < len(row) else ''
        if not name:
            continue
        pairs.add((name, title))
    return pairs

def _git_blob_csv(commit_ish):
    """`git show <commit>:data.csv` 본문. 실패시 ''."""
    try:
        r = subprocess.run(
            ['git', 'show', f'{commit_ish}:data.csv'],
            capture_output=True, check=False, timeout=10,
        )
        if r.returncode != 0:
            return ''
        return r.stdout.decode('utf-8', errors='replace')
    except Exception:
        return ''

def build_updates_entries(limit=80):
    """data.csv를 건드린 커밋들을 최신순으로 훑어, 새로 추가된 (celeb, title)을 정리.
    반환: 최신순 dict 리스트."""
    try:
        r = subprocess.run(
            ['git', 'log', '--no-merges', f'-n{limit}',
             '--pretty=format:%H|%at|%s', '--', 'data.csv'],
            capture_output=True, check=False, timeout=20,
        )
        out = r.stdout.decode('utf-8', errors='replace').strip()
    except Exception:
        out = ''
    if not out:
        return []
    entries = []
    for line in out.split('\n'):
        try:
            sha, ts, msg = line.split('|', 2)
        except ValueError:
            continue
        # 고스트 발행([ghost] 머리말)은 사이트 내용에는 들어가지만 업데이트 내역·NEW 표시에서는 뺀다.
        # 커밋별 diff라서, 빠진 커밋이 넣은 책은 다음 커밋에서도 '새 책'으로 다시 잡히지 않는다.
        if re.match(r'\[ghost\]', msg.strip(), re.IGNORECASE):
            continue
        cur_pairs = _parse_csv_pairs(_git_blob_csv(sha))
        par = subprocess.run(
            ['git', 'rev-parse', f'{sha}^'],
            capture_output=True, check=False, timeout=5,
        )
        if par.returncode == 0:
            prev_pairs = _parse_csv_pairs(_git_blob_csv(par.stdout.decode().strip()))
        else:
            prev_pairs = set()
        added = cur_pairs - prev_pairs
        if not added:
            continue
        by_celeb = {}
        for name, title in added:
            by_celeb.setdefault(name, []).append(title or '')
        try:
            date = datetime.datetime.fromtimestamp(int(ts))
        except Exception:
            continue
        new_celebs = sorted(c for c in by_celeb if c not in {n for n, _ in prev_pairs})
        new_books = sum(1 for v in by_celeb.values() for t in v if t.strip())
        entries.append({
            'sha': sha,
            'date_iso': date.strftime('%Y-%m-%d'),
            'date_short': date.strftime('%y-%m-%d'),
            'message': msg,
            'celebs': by_celeb,
            'celeb_count': len(by_celeb),
            'new_celebs': new_celebs,
            'new_celeb_count': len(new_celebs),
            'book_count': new_books,
        })
    return entries

def headline_for(entry):
    """'26-08-01 #카리나, #안효섭 등 N명 도서 추가 📕'."""
    celebs = sorted(entry['celebs'].keys())
    shown = celebs[:2]
    more = max(0, len(celebs) - len(shown))
    tags = ', '.join('#' + c for c in shown)
    if more:
        return f"{entry['date_short']} {tags} 등 {more}명 도서 추가 📕"
    return f"{entry['date_short']} {tags} 도서 추가 📕"


def clean_none(obj):
    """JSON-LD에서 None 값 재귀적으로 제거."""
    if isinstance(obj, dict):
        return {k: clean_none(v) for k, v in obj.items() if v is not None}
    if isinstance(obj, list):
        return [clean_none(i) for i in obj]
    return obj

# ── 셀럽 한 줄 소개(bio) 로더 ────────────────────────────────────────
# data/bios.json: { "bios": { "셀럽이름": {"ko": "...", "en": "..."} } }
# CSV의 '코멘트' 칸이 비어있지 않으면 그게 우선 (수동 override)

def load_bios():
    path = 'data/bios.json'
    if not os.path.exists(path):
        return {}
    try:
        with open(path, encoding='utf-8') as f:
            d = json.load(f)
        return d.get('bios', {})
    except Exception as e:
        print(f"⚠️ bios.json 로드 실패: {e}")
        return {}

BIOS = load_bios()

# ── 책 한 줄 소개 로더 ───────────────────────────────────────────────
# data/blurbs.json: { "books": { "도서명": {"ko": "...", "en": "..."} } }
# tools/blurb_queue.py · blurb_merge.py 가 매일 채운다. 없으면 소개 문단을 만들지 않는다.
def load_blurbs():
    path = 'data/blurbs.json'
    if not os.path.exists(path):
        return {}
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f).get('books', {})
    except Exception as e:
        print(f"⚠️ blurbs.json 로드 실패: {e}")
        return {}

BLURBS = load_blurbs()

def get_blurb(title, lang='ko'):
    return ((BLURBS.get(title) or {}).get(lang) or '').strip()

# 괄호/소속 표기 제거한 짧은 이름 — 본문 반복 노출 시 사용
# "윤덕원(브로콜리너마저)" → "윤덕원", "RM(BTS)" → "RM"
_SHORT_NAME_RE = re.compile(r'\s*\([^)]*\)\s*$')
def short_name(name):
    return _SHORT_NAME_RE.sub('', name).strip() or name

def get_bio(name, lang='ko'):
    """bios.json에서 한 줄 소개 가져오기. 없으면 빈 문자열."""
    entry = BIOS.get(name) or {}
    return (entry.get(lang) or '').strip()

# ── 1. CSV 파싱 ──────────────────────────────────────────────────────

celebs = {}

with open("data.csv", encoding="utf-8") as f:
    reader = csv.reader(f)
    headers = next(reader)

    def find_col(keywords, fallback):
        for i, h in enumerate(headers):
            if any(w in h.lower() for w in keywords):
                return i
        return fallback

    def find_exact(col_name):
        return headers.index(col_name) if col_name in headers else None

    C = {
        'name':    find_col(['연예인', '이름', '인물'], 0),
        'title':   find_col(['도서명', '제목', '책'], 1),
        'author':  find_col(['저자', '작가'], 2),
        'pub':     find_col(['출판사'], 3),
        'src':     find_col(['출처', '근거'], 4),
        'link':    find_col(['도서 정보', '링크', 'url'], 5),
        'cover':   find_col(['도서 이미지', '표지'], 6),
        'img':     find_col(['연예인 이미지', '연예인이미지', 'photo', '이미지주소'], 7),
        'comment': find_col(['코멘트', '한마디'], 8),
        'name_en':   find_exact('연예인_en'),
        'title_en':  find_exact('도서명_en'),
        'author_en': find_exact('저자_en'),
    }

    for row in reader:
        if not row or not row[C['name']].strip():
            continue
        name  = row[C['name']].strip()
        title = row[C['title']].strip() if len(row) > C['title'] else ''
        if not title:
            continue

        def get(col):
            return row[col].strip() if len(row) > col else ''

        img_url = get(C['img'])
        if not img_url.startswith('http'):
            img_url = NO_PHOTO   # 사진이 없으면 사이트 공유 카드 대신 회색 이미지

        name_en   = clean_en(get(C['name_en']))   if C['name_en']   is not None else None
        title_en  = clean_en(get(C['title_en']))  if C['title_en']  is not None else None
        title_en  = resolve_title_en(title, get(C['author']), title_en)
        author_en = clean_en(get(C['author_en'])) if C['author_en'] is not None else None
        author_en = resolve_author_en(get(C['author']), author_en)

        if name not in celebs:
            celebs[name] = {'img': img_url, 'books': [], 'name_en': name_en}
        # 같은 셀럽의 name_en이 행마다 다르면 첫 비어있지 않은 값 우선
        if name_en and not celebs[name].get('name_en'):
            celebs[name]['name_en'] = name_en

        celebs[name]['books'].append({
            'title':     title,
            'author':    get(C['author']),
            'publisher': get(C['pub']),
            'source':    get(C['src']),
            'link':      get(C['link']),
            'coverUrl':  get(C['cover']),
            'comment':   get(C['comment']),
            'title_en':  title_en,
            'author_en': author_en,
        })

# 편집기 '💬 코멘트 검수'에서 사람이 승인한 자동 코멘트를 반영한다.
# data.csv의 코멘트 칸에 사람이 직접 쓴 값이 있으면 그쪽이 항상 우선.
COMMENTS_FILE = 'data/comments.json'
try:
    with open(COMMENTS_FILE, encoding='utf-8') as f:
        _comments_db = json.load(f).get('comments', {})
except (FileNotFoundError, json.JSONDecodeError):
    _comments_db = {}

_auto_comment_count = 0
for _name, _info in celebs.items():
    for _b in _info['books']:
        _entry = _comments_db.get(_name + '|' + _b['title'])
        if not (_entry and _entry.get('status') == 'approved'):
            continue
        # 영문 페이지용 — 사람이 쓴 한국어 코멘트가 있어도 승인된 영문은 쓴다
        if (_entry.get('en') or '').strip():
            _b['comment_en'] = _entry['en'].strip()
        if _b['comment'] or not (_entry.get('ko') or '').strip():
            continue
        _b['comment'] = _entry['ko'].strip()
        _auto_comment_count += 1
print(f"💬 검수 승인된 자동 코멘트 {_auto_comment_count}건 반영")

# 코멘트 끝의 '(출처: X)' 같은 꼬리표는 떼어 낸다. 책 카드 아래 '출처' 버튼이
# 같은 출처를 이미 보여 주므로 문장에 또 적을 필요가 없다.
_SRC_TAIL_RE = re.compile(r'\s*\(출처:[^()]*\)\s*$')
for _info in celebs.values():
    for _b in _info['books']:
        for _k in ('comment', 'comment_en'):
            if _b.get(_k):
                _b[_k] = _SRC_TAIL_RE.sub('', _b[_k]).rstrip()

# ── 책 취향 통계 ─────────────────────────────────────────────────────
# 책 정보(번역서·출간일·쪽수·시리즈)는 data/bookinfo.json(tools/fetch_bookinfo.py),
# 분야는 data/categories.json(tools/fetch_categories.py — 예스24 카테고리),
# 작가·출판사는 data.csv 에서 센다. 기준은 tools/taste.py 맨 위에 있다.
# 믿을 만한 것만 내고, 모자라면 아무것도 안 낸다.
import sys as _sys
_sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'tools'))
import taste as _taste
try:
    with open('data/bookinfo.json', encoding='utf-8') as f:
        _bookinfo_db = json.load(f).get('books', {})
except (FileNotFoundError, json.JSONDecodeError):
    _bookinfo_db = {}
# 분야는 data/categories.json (tools/fetch_categories.py — 예스24 카테고리)
try:
    with open('data/categories.json', encoding='utf-8') as f:
        _subjects_db = json.load(f).get('books', {})
except (FileNotFoundError, json.JSONDecodeError):
    _subjects_db = {}
# 사람이 정한 분야 (편집기 '🏷️ 분야 검수' → data/genres.json) — 자동 분류보다 먼저 쓴다
try:
    with open('data/genres.json', encoding='utf-8') as f:
        for _t, _g in (json.load(f).get('genres') or {}).items():
            if (_g or {}).get('genre'):
                _subjects_db[_t] = dict(_subjects_db.get(_t) or {}, genre_override=_g['genre'])
except (FileNotFoundError, json.JSONDecodeError):
    pass
_taste_year = datetime.date.today().year
TASTE = {}
for _name, _info in celebs.items():
    _t = _taste.compute(_info['books'], _bookinfo_db, _taste_year, _subjects_db)
    if _t:
        TASTE[_name] = _t
print(f"📊 책 취향 통계 {len(TASTE)}명 / {len(celebs)}명 (책 정보 확인 {len(_bookinfo_db)}권 · 분야 확인 {len(_subjects_db)}권)")

# 📊 독서 취향 카드 — 한 줄 요약 · 분야 막대 · 키워드 칩 · 숫자 타일.
# 다른 셀럽이나 사이트 평균과 비교하지 않는다. 그 사람이 읽은 책을 그대로 센다.
# 분야 색은 사이트에 이미 쓰는 파스텔. tools/taste.py 의 GENRE_EN 과 같은 분야 목록.
TASTE_GENRE_COLOR = {
    '소설': '#fde047', '시': '#ddd6fe', '에세이': '#a7f3d0', '기타 문학': '#fbcfe8',
    '인문': '#fed7aa', '사회': '#bae6fd', '경제·경영': '#c7d2fe', '자기계발': '#fecaca',
    '과학': '#99f6e4', '실용·생활': '#d6d3d1', '예술': '#f5d0fe', '만화': '#fdba74',
    '여행': '#a5f3fc', '어린이책': '#bef264', '기타': '#f5f5f4',
}
TASTE_CSS = (
    '    .taste { margin: 16px 0; background: #fff; border: 2px solid #000; box-shadow: 4px 4px 0 0 #000; font-size: 14px; line-height: 1.6; }\n'
    '    .taste-head { display: flex; flex-wrap: wrap; align-items: center; gap: 4px 10px; padding: 10px 14px; background: #ff8cc6; cursor: pointer; list-style: none; }\n'
    '    .taste-head::-webkit-details-marker { display: none; }\n'
    '    .taste-head:hover { background: #ff6fb6; }\n'
    '    .taste-head:focus-visible { outline: 3px solid #2563eb; outline-offset: 2px; }\n'
    '    .taste[open] > .taste-head { border-bottom: 2px solid #000; }\n'
    '    .taste-open { margin-left: auto; padding: 3px 10px; font-size: 12px; font-weight: 800; background: #fff; border: 2px solid #000; box-shadow: 2px 2px 0 0 #000; white-space: nowrap; }\n'
    '    .taste-open::after { content: attr(data-show); }\n'
    '    .taste[open] .taste-open::after { content: attr(data-hide); }\n'
    '    .taste-head h2 { margin: 0; padding: 0; border: 0; font-size: 16px; font-weight: 900; }\n'
    '    .taste-head span { font-size: 12px; color: #111; }\n'
    '    .taste-body { padding: 14px; display: grid; gap: 18px; }\n'
    '    .taste-sum { margin: 0; font-size: 18px; font-weight: 900; line-height: 1.4; word-break: keep-all; }\n'
    '    .taste-sum mark { background: linear-gradient(transparent 55%, #fde047 55%); color: inherit; padding: 0 2px; }\n'
    '    .taste-label { margin: 0 0 6px; font-size: 12px; font-weight: 800; color: #555; }\n'
    '    .taste-label small { font-weight: 600; }\n'
    '    .taste-bar { display: flex; height: 28px; border: 2px solid #000; overflow: hidden; }\n'
    '    .taste-bar span { min-width: 0; display: flex; align-items: center; justify-content: center; font-size: 12px; font-weight: 800; white-space: nowrap; overflow: hidden; border-right: 1.5px solid #000; }\n'
    '    .taste-bar span:last-child { border-right: 0; }\n'
    '    .taste-legend { list-style: none; padding: 0; margin: 8px 0 0; display: flex; flex-wrap: wrap; gap: 4px 14px; font-size: 13px; }\n'
    '    .taste-legend li { display: flex; align-items: center; gap: 6px; }\n'
    '    .taste-legend i { width: 12px; height: 12px; border: 1.5px solid #000; flex-shrink: 0; }\n'
    '    .taste-chips { display: flex; flex-wrap: wrap; gap: 8px; }\n'
    '    .taste-kw { position: relative; display: inline-block; }\n'
    '    .taste-chip { display: inline-flex; align-items: baseline; gap: 6px; padding: 4px 10px; background: #fff; border: 2px solid #000; box-shadow: 2px 2px 0 0 #000; font: inherit; font-weight: 700; font-size: 14px; color: #000; cursor: pointer; }\n'
    '    .taste-chip:focus-visible { outline: 3px solid #2563eb; outline-offset: 2px; }\n'
    '    .taste-kw.open .taste-chip { transform: translate(2px,2px); box-shadow: none; }\n'
    '    .kw-pop { display: none; position: absolute; top: calc(100% + 8px); left: 0; z-index: 30; width: 340px; max-width: calc(100vw - 32px);\n'
    '              grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 8px 6px; padding: 9px; background: #fff; border: 2px solid #000; box-shadow: 4px 4px 0 0 #000; }\n'
    '    .kw-pop::before { content: ""; position: absolute; left: 0; right: 0; top: -10px; height: 10px; }\n'
    '    @media (hover: hover) { .taste-kw:hover .kw-pop { display: grid; } }\n'
    '    .taste-kw.open .kw-pop { display: grid; }\n'
    '    .kw-pop a { display: block; min-width: 0; color: #000; text-decoration: none; font-size: 11px; font-weight: 700; line-height: 1.3; }\n'
    '    .kw-pop a:hover span { text-decoration: underline; }\n'
    '    .kw-pop img, .kw-pop .kw-nocv { display: flex; align-items: center; justify-content: center; width: 100%; aspect-ratio: 2/3; object-fit: cover; border: 1.5px solid #000; background: #f4f4f0; font-style: normal; font-size: 22px; margin-bottom: 4px; }\n'
    '    .kw-pop span { display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; word-break: keep-all; }\n'
    '    .kw-pop em { grid-column: 1 / -1; font-style: normal; font-size: 12px; color: #555; text-align: right; }\n'
    '    .taste-chip.big { background: #fde047; font-size: 15px; }\n'
    '    .taste-chip small { font-size: 12px; color: #555; font-weight: 600; }\n'
    '    .taste-tiles { display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: 10px; }\n'
    '    .taste-tile { border: 2px solid #000; background: #fff8e7; padding: 9px 12px; min-width: 0; }\n'
    '    .taste-tile b { display: block; font-size: 12px; color: #555; }\n'
    '    .taste-tile .v { font-family: "Space Grotesk", sans-serif; font-size: 24px; font-weight: 700; line-height: 1.25; font-variant-numeric: tabular-nums; }\n'
    '    .taste-tile .v small { font-size: 14px; }\n'
    '    .taste-tile .meter { height: 9px; border: 1.5px solid #000; background: #fff; margin: 6px 0 3px; }\n'
    '    .taste-tile .meter i { display: block; height: 100%; background: #000; }\n'
    '    .taste-tile p { margin: 0; font-size: 12px; color: #333; word-break: keep-all; }\n'
    '    .taste-tile .who { font-size: 14px; font-weight: 800; margin-top: 4px; word-break: keep-all; }\n'
    '    .taste-tile .who + p { margin-bottom: 2px; }\n'
    '    @media (max-width: 560px) { .taste-bar span:not(.wide) { font-size: 0; } .taste-sum { font-size: 16px; } }\n'
)


TASTE_POP_MAX = 8   # 키워드 말풍선에 보여 줄 책 수 (4권씩 두 줄)

# 키워드 말풍선 — PC는 마우스를 올리면 CSS 로 뜨고, 누르면(휴대폰) 열고 닫는다.
# 화면 오른쪽 밖으로 나가면 왼쪽으로 당긴다. 바깥을 누르거나 책을 고르면 닫는다.
TASTE_JS = (
    '  <script>\n'
    '  (function () {\n'
    '    var kws = document.querySelectorAll(".taste-kw");\n'
    '    function place(kw) {\n'
    '      var pop = kw.querySelector(".kw-pop");\n'
    '      if (!pop) return;\n'
    '      pop.style.left = "0px";\n'
    '      var r = pop.getBoundingClientRect(), over = r.right - (document.documentElement.clientWidth - 12);\n'
    '      if (over > 0) pop.style.left = (-Math.min(over, kw.getBoundingClientRect().left - 12)) + "px";\n'
    '    }\n'
    '    function closeAll(except) {\n'
    '      [].forEach.call(kws, function (k) {\n'
    '        if (k !== except) { k.classList.remove("open"); k.firstChild.setAttribute("aria-expanded", "false"); }\n'
    '      });\n'
    '    }\n'
    '    [].forEach.call(kws, function (kw) {\n'
    '      kw.addEventListener("mouseenter", function () { place(kw); });\n'
    '      kw.firstChild.addEventListener("click", function (e) {\n'
    '        e.stopPropagation();\n'
    '        var on = !kw.classList.contains("open");\n'
    '        closeAll(kw);\n'
    '        kw.classList.toggle("open", on);\n'
    '        kw.firstChild.setAttribute("aria-expanded", on ? "true" : "false");\n'
    '        if (on) place(kw);\n'
    '      });\n'
    '    });\n'
    '    document.addEventListener("click", function (e) {\n'
    '      if (!e.target.closest(".kw-pop")) closeAll(null);\n'
    '      else if (e.target.closest("a")) closeAll(null);\n'
    '    });\n'
    '    document.addEventListener("keydown", function (e) { if (e.key === "Escape") closeAll(null); });\n'
    '  })();\n'
    '  </script>\n'
)


def _taste_tile(label, value, pct, sub):
    return ('      <div class="taste-tile"><b>' + esc(label) + '</b><div class="v">' + value + '</div>'
            + (('<div class="meter" aria-hidden="true"><i style="width:%d%%"></i></div>' % pct) if pct is not None else '')
            + '<p>' + esc(sub) + '</p></div>\n')


def taste_html(name, lang='ko', who='', refs=None):
    """접힌 카드 — '○○의 독서 취향이 궁금하다면?'을 누르면 펼쳐진다. who: 본문에 쓰는 이름.
    refs: {한국어 제목: (독서 리스트 칸 id, 보여 줄 제목, 표지 URL)} — 키워드 말풍선에 쓴다."""
    t = TASTE.get(name)
    if not t:
        return ''
    ko = lang == 'ko'
    gname = (lambda g: g['ko']) if ko else (lambda g: g['en'])
    out = []

    # 한 줄 요약 — 꾸미는 말 없이 권수 그대로
    top_g = (t.get('genre_all') or [None])[0]
    kws = [k for k in (t.get('keywords') or []) if ko or k['en']]   # 영어 이름이 없는 키워드는 영문에서 뺀다
    kname = (lambda k: k['ko']) if ko else (lambda k: k['en'])
    big_kw = [k for k in kws[:2] if k['n'] >= _taste.BIG_KEYWORD_BOOKS]
    if top_g:
        if ko:
            sm = '가장 많이 읽은 분야는 <mark>%s</mark> %d권' % (esc(top_g['ko']), top_g['n'])
            if big_kw:
                sm += ', 자주 고른 키워드는 ' + ' · '.join(
                    '<mark>%s</mark> %d권' % (esc(k['ko']), k['n']) for k in big_kw)
        else:
            sm = 'Most-read genre: <mark>%s</mark> (%d books)' % (esc(top_g['en']), top_g['n'])
            if big_kw:
                sm += ', frequent keywords: ' + ' · '.join(
                    '<mark>%s</mark> (%d)' % (esc(k['en']), k['n']) for k in big_kw)
        out.append('      <p class="taste-sum">' + sm + '</p>\n')

    # 분야 막대
    if t.get('genre_all'):
        tot = t['genre_of']
        segs = ''.join(
            '<span%s style="flex:%d 0 0;background:%s" title="%s %d">%s</span>' % (
                ' class="wide"' if g['n'] / tot >= 0.3 else '',
                g['n'], TASTE_GENRE_COLOR.get(g['ko'], '#e5e5e5'), esc(gname(g)), g['n'],
                ('%s %d%%' % (esc(gname(g)), round(g['n'] / tot * 100))) if g['n'] / tot >= 0.12 else '')
            for g in t['genre_all'])
        legend = ''.join('<li><i style="background:%s"></i>%s %d%s</li>' % (
            TASTE_GENRE_COLOR.get(g['ko'], '#e5e5e5'), esc(gname(g)), g['n'], '권' if ko else '')
            for g in t['genre_all'])
        out.append('      <div>\n        <p class="taste-label">' + ('분야' if ko else 'Genres')
                   + ' <small>' + (('분야를 아는 %d권' % tot) if ko else ('%d books with a known genre' % tot))
                   + '</small></p>\n        <div class="taste-bar" role="img" aria-label="'
                   + esc(', '.join('%s %d' % (gname(g), g['n']) for g in t['genre_all'])) + '">' + segs
                   + '</div>\n        <ul class="taste-legend">' + legend + '</ul>\n      </div>\n')

    # 키워드 칩 — 마우스를 올리거나(휴대폰은 누르면) 그 키워드의 책 표지·제목이 말풍선으로 뜬다
    if kws:
        refs = refs or {}
        chips = ''
        for k in kws:
            books = [refs.get(x) for x in k['titles'] if refs.get(x)]
            pop = ''.join(
                '<a href="#%s">%s<span>%s</span></a>' % (
                    rid, ('<img src="%s" alt="" loading="lazy">' % esc(cv)) if (cv or '').startswith('http')
                    else '<i class="kw-nocv">📕</i>', esc(title))
                for rid, title, cv in books[:TASTE_POP_MAX])
            if len(books) > TASTE_POP_MAX:
                pop += '<em>' + (('+%d권 더' % (len(books) - TASTE_POP_MAX)) if ko
                                 else ('+%d more' % (len(books) - TASTE_POP_MAX))) + '</em>'
            chips += ('<span class="taste-kw"><button type="button" class="taste-chip%s" aria-expanded="false">%s <small>%d%s</small></button>'
                      '%s</span>' % (' big' if k in big_kw else '', esc(kname(k)), k['n'], '권' if ko else '',
                                     ('<span class="kw-pop">' + pop + '</span>') if pop else ''))
        out.append('      <div>\n        <p class="taste-label">'
                   + (('자주 고른 키워드 <small>예스24 카테고리 · %d권 이상 · 누르면 책이 보여요</small>' % _taste.MIN_KEYWORD_BOOKS) if ko
                      else ('Frequent keywords <small>bookstore categories · %d+ books · tap to see the books</small>' % _taste.MIN_KEYWORD_BOOKS))
                   + '</p>\n        <div class="taste-chips">' + chips + '</div>\n      </div>\n')

    # 숫자 타일
    tiles = ''
    for f in t['facts']:
        if f['key'] == 'origin':
            pct = round(f['dom'] / f['of'] * 100) if f['of'] else 0
            tiles += _taste_tile('국내 · 번역서' if ko else 'Korean · Translated',
                                 '%d<small> : </small>%d' % (f['dom'], f['intl']), pct,
                                 ('나라를 아는 문학 %d권 중 국내 작가 %d권 · 번역서 %d권' % (f['of'], f['dom'], f['intl'])) if ko
                                 else 'Of %d literary books: %d Korean, %d translated' % (f['of'], f['dom'], f['intl']))
        else:
            label = {'recent': ('최근 2년 안에 나온 책', 'Released in the last 2 years'),
                     'thick': ('500쪽 이상', '500+ pages'),
                     'thin': ('250쪽 이하', '250 pages or fewer')}[f['key']][0 if ko else 1]
            tiles += _taste_tile(label, '%d<small>%%</small>' % f['pct'], f['pct'],
                                 ('%d권 중 %d권' % (f['of'], f['n'])) if ko else '%d of %d' % (f['n'], f['of']))
    if t['authors']:
        tiles += ('      <div class="taste-tile"><b>' + ('여러 권 고른 작가' if ko else 'Authors picked more than once')
                  + '</b>' + ''.join(
                      '<div class="who">%s %d%s</div>' % (esc(a['author'] if ko else a['author_en']), a['count'], '권' if ko else '')
                      + (('<p>' + esc(' '.join('《%s》' % x for x in a['titles'][:3])) + '</p>') if ko else '')
                      for a in t['authors'])
                  + '</div>\n')
    if tiles:
        out.append('      <div class="taste-tiles">\n' + tiles + '      </div>\n')

    if not out:
        return ''
    who = who or short_name(name)
    head = (('📊 %s의 독서 취향이 궁금하다면?' % esc(who), '책 %d권 기준' % t['n']) if ko
            else ("📊 Curious about %s's reading taste?" % esc(who), 'from %d books' % t['n']))
    return ('  <details class="taste">\n'
            '    <summary class="taste-head"><h2>' + head[0] + '</h2><span>' + head[1] + '</span>'
            '<b class="taste-open" aria-hidden="true" data-show="' + ('펼쳐 보기 ▾' if ko else 'Show ▾')
            + '" data-hide="' + ('접기 ▴' if ko else 'Hide ▴') + '"></b></summary>\n'
            '    <div class="taste-body">\n' + ''.join(out) + '    </div>\n  </details>\n' + TASTE_JS)

print(f"CSV 파싱 완료: {len(celebs)}명")
if EN_TITLE_SKIPPED:
    print(f"⚠️ 영문 제목 {len(EN_TITLE_SKIPPED)}건은 AI 답변 문구·후보 나열이 섞여 영문 페이지에서 뺐습니다"
          " (편집기 '🔤 영문 제목 검수'에서 고치세요):")
    for _t, _why in list(EN_TITLE_SKIPPED.items())[:15]:
        print(f"   · {_t}: {_why}")
    if len(EN_TITLE_SKIPPED) > 15:
        print(f"   · … 외 {len(EN_TITLE_SKIPPED) - 15}건")

# ── 1.5. 짧은 공유 링크 (/s/) ────────────────────────────────────────
#
# 한글 주소는 브라우저 밖에서 퍼센트 인코딩되어 60~200자가 된다.
# 메신저에 붙여넣기 곤란하지만, 검색에는 문제가 없고 옮기면 4개월 쌓은
# 색인을 다시 평가받아야 한다(GitHub Pages라 진짜 301도 못 쓴다).
# 그래서 색인된 주소는 그대로 두고, 사람이 주고받을 짧은 주소를 따로 만들어
# 원래 페이지로 넘긴다. rel=canonical로 검색 신호는 원래 주소에 모인다.

SHORTLINK_FILE = 'data/shortlinks.json'

# 국어의 로마자 표기법(초성/중성/종성) — 영문명이 없는 이름의 대비책.
# 자음동화 같은 예외는 반영하지 않는다. 늘 같은 결과만 나오면 된다.
RR_CHO = ('g', 'kk', 'n', 'd', 'tt', 'r', 'm', 'b', 'pp', 's', 'ss', '',
          'j', 'jj', 'ch', 'k', 't', 'p', 'h')
RR_JUNG = ('a', 'ae', 'ya', 'yae', 'eo', 'e', 'yeo', 'ye', 'o', 'wa', 'wae',
           'oe', 'yo', 'u', 'wo', 'we', 'wi', 'yu', 'eu', 'ui', 'i')
RR_JONG = ('', 'k', 'k', 'k', 'n', 'n', 'n', 't', 'l', 'l', 'l', 'l', 'l',
           'l', 'l', 'l', 'm', 'p', 'p', 't', 't', 'ng', 't', 't', 'k', 't',
           'p', 't')


def romanize_ko(text):
    """한글 → 로마자. 한글이 아닌 글자는 그대로 둔다."""
    # 괄호 속 소속명은 이름과 붙어 있다 — 띄워 둬야 슬러그에서 단어가 갈린다
    text = re.sub(r"[()\[\]{}·,/]+", ' ', text or '')
    out = []
    for ch in text:
        code = ord(ch) - 0xAC00
        if 0 <= code < 11172:
            out.append(RR_CHO[code // 588] + RR_JUNG[(code % 588) // 28]
                       + RR_JONG[code % 28])
        else:
            out.append(ch)
    return re.sub(r'lr', 'll', ''.join(out))      # ㄹㄹ은 ll로 (신라 같은 예외는 생략)


def short_slug(ko, en, taken, cap=36):
    """짧은 주소 한 칸. 영문명이 있으면 그걸 쓰고, 없으면 로마자로 만든다."""
    base = safe_en_filename(en) if en else ''
    if not base or base == 'untitled':
        base = safe_en_filename(romanize_ko(ko))
    if len(base) > cap:                       # 긴 영문 제목은 단어 경계에서 자른다
        cut = base[:cap].rsplit('-', 1)[0].strip('-')
        base = (cut if len(cut) >= 4 else base[:cap]).strip('-')
    base = base or 'x'
    slug, i = base, 1
    while slug in taken:                      # 같은 이름이 겹치면 뒤에 번호
        i += 1
        slug = base + '-' + str(i)
    return slug


def load_shortlinks():
    """한번 정한 짧은 주소는 바꾸지 않는다 — 이미 퍼진 링크가 죽으면 안 된다."""
    try:
        with io.open(SHORTLINK_FILE, encoding='utf-8') as f:
            d = json.load(f)
    except Exception:
        d = {}
    # celeb_alias: 오타 등으로 바꾼 옛 짧은 주소 → 셀럽 이름. 이미 퍼진 링크라
    # 지우지 않고 원래 페이지로 계속 넘긴다 (예: martin-courtis → 마틴(코르티스)).
    return {'celeb': dict(d.get('celeb') or {}),
            'book':  dict(d.get('book') or {}),
            'celeb_alias': dict(d.get('celeb_alias') or {})}


SHORTLINKS = load_shortlinks()


def assign_shorts(kind, items, cap=36):
    """items: [(원래 이름, 영문 이름 or None)] → 새로 생긴 것만 주소를 붙인다."""
    m = SHORTLINKS[kind]
    taken = set(m.values())
    for ko, en in items:
        if ko in m:
            continue
        m[ko] = short_slug(ko, en, taken, cap)
        taken.add(m[ko])
    return m


assign_shorts('celeb', sorted(
    (n, (info.get('name_en') or '')) for n, info in celebs.items()), cap=28)


def make_celeb_short_url(name):
    s = SHORTLINKS['celeb'].get(name)
    return (BASE + 's/' + s + '.html') if s else make_celeb_url(name)


def make_book_short_url(title):
    s = SHORTLINKS['book'].get(title)
    return (BASE + 's/b/' + s + '.html') if s else make_book_url(title)


# 영문 페이지용 짧은 주소 — 한국어와 같은 이름표를 쓰되 폴더만 다르다 (s/e/, s/eb/)
def make_en_celeb_short_url(name):
    s = SHORTLINKS['celeb'].get(name)
    return (BASE + 's/e/' + s + '.html') if s else make_en_celeb_url(celebs[name]['name_en'])


def make_en_book_short_url(title):
    s = SHORTLINKS['book'].get(title)
    return (BASE + 's/eb/' + s + '.html') if s else make_en_book_url(book_title_en[title])


# ── 2. data.json 생성 ────────────────────────────────────────────────

for _info in celebs.values():
    for _b in _info['books']:
        _sp = spine_image_url(_b['title'], _b['coverUrl'])
        if _sp:
            _b['spineUrl'] = _sp
        _cc = COVER_COLORS.get((_b['coverUrl'] or '').strip())
        if _cc:
            _b['spineColor'] = _cc

# comment/source/link은 직접 검증하고 고른 핵심 자료라 data.json 한 방에
# 통째로 내려주지 않는다. 검색/추천/랭킹 등 화면 대부분에 필요한 나머지
# 필드(제목/저자/출판사/표지)만 담아 가볍게 배포하고, 위 세 필드는 셀럽별로
# 쪼개 data/detail/*.json에 따로 두어 실제로 그 사람 모달을 열 때만
# 그때그때 받아가게 한다. share/*.html(SEO용 정적 페이지)은 그대로 전체
# 내용을 담아 생성하므로 검색 노출에는 영향이 없다.
DETAIL_DIR = 'data/detail'
os.makedirs(DETAIL_DIR, exist_ok=True)

LITE_BOOK_KEYS = ('title', 'author', 'publisher', 'coverUrl', 'spineUrl', 'title_en', 'author_en')
# 있는 책에만 싣는 키 — 빈 값까지 다 적으면 data.json만 커진다
LITE_BOOK_OPT_KEYS = ('spineColor',)


def lite_book(b):
    d = {k: b.get(k, '') for k in LITE_BOOK_KEYS}
    d.update({k: b[k] for k in LITE_BOOK_OPT_KEYS if b.get(k)})
    return d

_kept_detail_files = set()
for name, info in celebs.items():
    detail = {}
    for b in info['books']:
        d = {k: b[k] for k in ('comment', 'comment_en', 'source', 'link') if b.get(k)}
        if d:
            detail[b['title']] = d
    # share/*.html과 동일하게, 디스크에는 원문 그대로 저장하고 URL만
    # encodeURIComponent로 인코딩해서 받는다(클라이언트 fetch 쪽과 대응).
    fname = safe_filename(name) + '.json'
    _kept_detail_files.add(fname)
    fpath = os.path.join(DETAIL_DIR, fname)
    if detail:
        payload = json.dumps(detail, ensure_ascii=False, separators=(',', ':'))
        if not os.path.exists(fpath) or open(fpath, encoding='utf-8').read() != payload:
            with open(fpath, 'w', encoding='utf-8') as f:
                f.write(payload)
    elif os.path.exists(fpath):
        os.remove(fpath)

# 삭제되거나 이름이 바뀐 셀럽의 남은 detail 파일 정리
for _fn in os.listdir(DETAIL_DIR):
    if _fn.endswith('.json') and _fn not in _kept_detail_files:
        os.remove(os.path.join(DETAIL_DIR, _fn))

# 검색 전용 본명(별칭) — 화면에는 안 보이고 메인 검색창에서만 쓴다.
# 성+이름(박진영)을 적어 두면 이름만(진영)으로 쳐도 찾아지게 이름 부분을 덧붙인다.
def load_real_names(path='data/real_names.json'):
    try:
        with open(path, encoding='utf-8') as f:
            raw = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError) as e:
        print('⚠️ real_names.json 로드 실패 — 본명 검색 없이 진행합니다: %s' % e)
        return {}
    out = {}
    for k, v in raw.items():
        if k.startswith('_') or not isinstance(v, list):
            continue
        names = []
        for n in v:
            n = str(n).strip()
            if not n:
                continue
            names.append(n)
            if re.fullmatch(r'[가-힣]{3}', n):
                names.append(n[1:])
        out[k] = list(dict.fromkeys(names))
    return out

REAL_NAMES = load_real_names()

NO_HEART_KEYS.update(
    book_heart_key(b['title'])
    for info in celebs.values() for b in info['books']
    if any(a in (b['author'] or '') for a in NO_HEART_AUTHORS))

data_json = {
    'generated': TODAY,
    'source': 'favorbook.co.kr',
    'notice': '본 데이터는 favorbook.co.kr 운영자가 직접 수집·선별·정리한 자료입니다. 전체 또는 상당 부분의 무단 복제·재배포를 금지하며, 인용 시 출처(favorbook.co.kr)를 표기해 주시기 바랍니다.',
    'celebs': {
        name: {
            'imageUrl': info['img'],
            'shortUrl': make_celeb_short_url(name),
            'books':    [lite_book(b) for b in info['books']],
            # 영문 공유 카드에 쓴다 (tools/make_og.py)
            **({'nameEn': plain_en(info['name_en'])} if info.get('name_en') else {}),
            # 검색 전용 본명 (index.html 검색창). 화면에는 표시하지 않는다
            **({'aka': REAL_NAMES[name]} if REAL_NAMES.get(name) else {}),
        }
        for name, info in celebs.items()
    }
}

with open('data.json', 'w', encoding='utf-8') as f:
    json.dump(data_json, f, ensure_ascii=False, separators=(',', ':'))
print(f"✅ data.json 생성: {os.path.getsize('data.json') // 1024}KB (comment/source/link는 data/detail/*.json으로 분리)")

# ── 2.9. 그룹 묶음 · 그룹 공식 색 ─────────────────────────────────────
#
# 이름 끝 괄호(예: "카리나(에스파)")가 소속이다. 같은 그룹이 한글·영문 두 가지로
# 적힌 경우(엑소 / EXO)가 있어 영문명 괄호(연예인_en)를 기준으로 합친다.
# 색은 data/group_colors.json (공식 색이 확인된 그룹만). 없으면 흰 박스.

GROUP_COLORS_PATH = os.path.join('data', 'group_colors.json')
try:
    with open(GROUP_COLORS_PATH, encoding='utf-8') as _f:
        _gc_raw = json.load(_f).get('groups', {})
except (FileNotFoundError, json.JSONDecodeError):
    _gc_raw = {}
GROUP_COLORS = {k.lower(): v for k, v in _gc_raw.items()}


def group_color(group_en):
    """그룹 영문명 → {'name', 'colors'} 또는 None"""
    return GROUP_COLORS.get((group_en or '').strip().lower())


def _hex_luma(h):
    h = h.lstrip('#')
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    return 0.299 * r + 0.587 * g + 0.114 * b


def _lum(h):
    """상대 휘도(WCAG)"""
    h = h.lstrip('#')
    lin = [(v / 255) / 12.92 if v / 255 <= 0.03928 else (((v / 255) + 0.055) / 1.055) ** 2.4
           for v in (int(h[i:i + 2], 16) for i in (0, 2, 4))]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def group_box_style(group_en):
    """박스 배경 style 속성값과 글자색. 공식 색이 없으면 ('', '')"""
    gc = group_color(group_en)
    if not gc or not gc.get('colors'):
        return '', ''
    cs = gc['colors']
    bg = cs[0] if len(cs) == 1 else 'linear-gradient(135deg, ' + ', '.join(cs) + ')'
    # 흰 글자가 어두운 글자보다 대비가 큰 쪽을 고른다. 여러 색(그라데이션)이면 가장 불리한 색 기준.
    def _cr(a, b):
        hi, lo = max(a, b), min(a, b)
        return (hi + 0.05) / (lo + 0.05)
    dark = min(_cr(1.0, _lum(c)) for c in cs) > min(_cr(_lum(c), _lum('#101010')) for c in cs)
    fg = '#fefefe' if dark else '#101010'  # 치환 규칙(#fff·#111 → 테마색)에 걸리지 않게 고정값
    return 'background:' + bg + ';color:' + fg, fg


_GROUP_SUFFIX_RE = re.compile(r'\(([^)]+)\)\s*$')
_NOT_GROUP = {'영화감독', '배우', '가수', '감독', '작가', '모델', '방송인', '셰프'}

# 괄호 안 이름이 그룹이어도 아이돌이 아닌 밴드·듀오
_NON_IDOL_ACTS = {'다이나믹 듀오', '디어클라우드', '브로콜리너마저', '새소년', '술탄오브더디스코',
                  '실리카겔', '안녕하신가영', '어반자카파', '자우림', '잔나비', '제이래빗', '크라잉넛'}


def is_idol(name):
    m = _GROUP_SUFFIX_RE.search(name)
    if not m:
        return False
    g = m.group(1).strip()
    return bool(g) and not g.isdigit() and g not in _NOT_GROUP and g not in _NON_IDOL_ACTS


# 한글 그룹명 → 영문 그룹명 (영문명이 적힌 멤버에게서 배운다)
_ko2en = {}
for _n in celebs:
    _m = _GROUP_SUFFIX_RE.search(_n)
    _me = _GROUP_SUFFIX_RE.search(celebs[_n].get('name_en') or '')
    if _m and _me:
        _ko2en.setdefault(_m.group(1).strip(), _me.group(1).strip().strip('()[]').strip())

ko_groups = {}   # key(영문 소문자 또는 한글) → {'ko', 'en', 'members': [이름]}
for _n in sorted(celebs):
    _m = _GROUP_SUFFIX_RE.search(_n)
    if not _m:
        continue
    _gko = _m.group(1).strip()
    if not _gko or _gko.isdigit() or _gko in _NOT_GROUP:
        continue
    _gen = None
    _me = _GROUP_SUFFIX_RE.search(celebs[_n].get('name_en') or '')
    if _me:
        _gen = _me.group(1).strip().strip('()[]').strip() or None
    _gen = _gen or _ko2en.get(_gko)
    _key = (_gen or _gko).lower()
    _g = ko_groups.setdefault(_key, {'ko': _gko, 'en': _gen, 'members': []})
    # 한글로 적힌 이름을 표시 이름으로 쓴다 (엑소 / EXO → 엑소)
    if re.search('[가-힣]', _gko) and not re.search('[가-힣]', _g['ko']):
        _g['ko'] = _gko
    if not _g['en'] and _gen:
        _g['en'] = _gen
    _g['members'].append(_n)
ko_groups = {k: v for k, v in ko_groups.items() if len(v['members']) >= 2}
for _g in ko_groups.values():
    _g['slug'] = safe_en_filename(_g['en']) if _g['en'] else safe_filename(_g['ko'])
    _g['n_books'] = len({b['title'] for _n in _g['members'] for b in celebs[_n]['books']})
KO_GROUP_OF = {n: g for g in ko_groups.values() for n in g['members']}


def make_group_url(g):
    return BASE + 'group/' + quote(g['slug'], safe='') + '.html'


# ── 3. index.html 정적 셀럽 목록 갱신 ───────────────────────────────

sorted_names = sorted(celebs.keys(), key=lambda x: x.lower())

new_links = '\n'.join(
    '    <a href="share/' + quote(safe_filename(n), safe='') + '.html" class="' + LINK_CLASS + '">' + n + '</a>'
    for n in sorted_names
)

with open('index.html', 'r', encoding='utf-8') as f:
    idx_html = f.read()

idx_html = re.sub(
    r'등록된 셀럽 · 아이돌 · 배우 전체 목록 \d+명',
    '등록된 셀럽 · 아이돌 · 배우 전체 목록 ' + str(len(celebs)) + '명',
    idx_html
)

idx_html = re.sub(
    r'(<div id="all-celebs-container"[^>]*>).*?(</div>\s*</section>\s*</main>)',
    lambda m: m.group(1) + '\n' + new_links + '\n    ' + m.group(2),
    idx_html,
    flags=re.DOTALL
)

# JS 에러 핸들링 패치: renderDynamicSections/setupQuiz 에러가
# "목록 파일을 찾을 수 없습니다" 메시지를 덮어쓰지 않도록 개별 try-catch 처리
patched = re.sub(
    r'renderDynamicSections\(\);\s*setupQuiz\(\);',
    'try { renderDynamicSections(); } catch(e) { console.warn("renderDynamicSections:", e); }\n        try { setupQuiz(); } catch(e) { console.warn("setupQuiz:", e); }',
    idx_html,
    count=1
)
if patched != idx_html:
    idx_html = patched
    print("✅ JS 에러 핸들링 패치 적용")
else:
    print("⚠️ JS 패치 대상을 찾지 못함 (이미 적용되었거나 구조가 다름)")

# ── 3.5. 업데이트 내역 페이지 + 배너 ────────────────────────────────

update_entries = build_updates_entries(limit=80)

# ── 최근 추가된 책 NEW 배지 ─────────────────────────────────────────
#
# 어떤 책이 새로 들어왔는지 페이지에서 알 길이 없었다. data.csv 커밋 이력에서
# (셀럽, 책) 짝이 처음 나타난 날을 꺼내, 최근 것에만 작은 스티커를 붙인다.
# 며칠까지를 '최근'으로 볼지는 아래 숫자 하나로 정한다.
# 이 기간 안에 들어온 책은 독서 리스트 위쪽 NEW 칸에 따로 모은다.
NEW_BADGE_DAYS = 10

_new_book_dates = {}
for _e in update_entries:          # 최신순이라 먼저 본 날짜가 가장 최근
    for _c, _ts in _e['celebs'].items():
        for _t in _ts:
            _k = (_c, (_t or '').strip())
            if _k and _k[1] and _k not in _new_book_dates:
                _new_book_dates[_k] = _e['date_iso']


def new_book_date(celeb, title):
    """최근 NEW_BADGE_DAYS일 안에 추가된 책이면 추가된 날짜, 아니면 ''."""
    d = _new_book_dates.get((celeb, (title or '').strip()))
    if not d:
        return ''
    try:
        added = datetime.date.fromisoformat(d)
    except ValueError:
        return ''
    return d if (datetime.date.today() - added).days <= NEW_BADGE_DAYS else ''


def title_sort_key(title):
    """가나다 순 정렬 키. 공백·대소문자 차이는 무시한다."""
    return re.sub(r'\s+', '', title or '').lower()


def new_block(items, lang='ko'):
    """최근 NEW_BADGE_DAYS일 안에 추가된 책을 본 목록 위에 따로 모아 보여 주는 칸.
    items: [(추가된 날짜, 타일 html)]. 최신순으로 늘어놓는다.
    표지와 제목만 작게 보여 주고, 누르면 본 목록의 그 책으로 내려간다.
    본 목록(가나다 순)에도 같은 책이 그대로 있다."""
    if not items:
        return ''
    items = sorted(items, key=lambda x: x[0], reverse=True)
    n = len(items)
    if lang == 'en':
        head = ('New in the last ' + str(NEW_BADGE_DAYS) + ' days (' + str(n)
                + (' book' if n == 1 else ' books') + ')')
    else:
        head = '최근 ' + str(NEW_BADGE_DAYS) + '일 새로 추가된 책 (' + str(n) + '권)'
    # 늘 펼쳐 두면 같은 책이 NEW 칸·책장·목록에 세 번씩 떠서 어지럽다.
    # 한 줄로 접어 두고, 누르면 펼쳐 보게 한다.
    return ('    <details class="new-sec">\n'
            '      <summary class="new-sec-h"><span class="rl-new-tag">NEW</span> ' + esc(head)
            + ' <span class="new-sec-more" data-show="' + ('Show' if lang == 'en' else '보기')
            + '" data-hide="' + ('Hide' if lang == 'en' else '접기') + '"></span></summary>\n'
            '      <div class="new-tiles">\n'
            + ''.join(tile for _, tile in items) +
            '      </div>\n'
            '    </details>\n')


def new_tile(num, title, cover_url, alt):
    """NEW 칸의 작은 타일 — 표지와 제목만. 본 목록의 같은 책(#b번호)으로 이어진다."""
    if cover_url and cover_url.startswith('http'):
        img = '<img src="' + esc(cover_url) + '" alt="' + esc(alt) + '" loading="lazy">'
    else:
        img = '<span class="nt-no-cover">📕</span>'
    return ('        <a class="new-tile" href="#b' + str(num) + '">'
            + '<span class="nt-cover">' + img + '</span>'
            + '<span class="nt-title">' + esc(title) + '</span></a>\n')


def cover_new_badge(added):
    """표지 왼쪽 위 모서리 스티커."""
    return ('<span class="rl-new" data-added="' + added + '">NEW</span>') if added else ''


# 배지는 빌드 시점 기준이라 다음 빌드까지 남는다. 날짜를 달고 보내서
# 기한이 지난 배지는 페이지를 열 때 스스로 사라지게 한다.
NEW_BADGE_JS = (
    '<script>\n'
    '(function () {\n'
    '  var DAYS = ' + str(NEW_BADGE_DAYS) + ';\n'
    # 빌드 때와 같은 기준으로 세야 한다 — 시각이 아니라 날짜 단위로 뺀다.
    # 시각으로 재면 '7일 전 새벽에 추가'가 7.9일이 되어 하루 일찍 사라진다.
    '  var today = new Date(); today.setHours(0, 0, 0, 0);\n'
    '  document.querySelectorAll(".rl-new[data-added]").forEach(function (el) {\n'
    '    var t = Date.parse(el.getAttribute("data-added") + "T00:00:00");\n'
    '    if (isNaN(t)) return;\n'
    '    if (Math.round((today - t) / 86400000) <= DAYS) return;\n'
    '    el.remove();\n'
    '  });\n'
    '})();\n'
    '</script>\n'
)

# 표지(목록 보기) 스티커 — 한국어·영문 페이지가 함께 쓴다
NEW_BADGE_CSS = (
    '    .rl-cover { position: relative; }\n'
    '    .rl-new { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;\n'
    '             font-weight: 800; letter-spacing: .06em; background: #fde047; color: #000;\n'
    '             pointer-events: none; }\n'
    '    .rl-new { position: absolute; top: 0; left: 0; z-index: 2; font-size: 9px; line-height: 1;\n'
    '             padding: 3px 5px; border-right: 1.5px solid #000; border-bottom: 1.5px solid #000; }\n'
)


# ── 3.9. 새 디자인: 상세 페이지 옷 갈아입히기 ─────────────────────────
# 상세 페이지(셀럽·책·그룹·작가)는 구조와 기능(책장, 이미지 저장, 하트 등)이 복잡해서
# 본문은 그대로 두고 겉모양만 바꾼다. 페이지를 다 만든 뒤 _v2_detail()을 한 번 거치면
#   · <style> 안의 옛 색·굵은 테두리·딱딱한 그림자를 새 톤(assets/v2/theme.css 변수)으로 바꾸고
#   · 상단 바(메뉴·검색·언어·밝게/어둡게)를 붙이고
#   · 공용 스타일(assets/v2/detail.css)과 스크립트를 건다.
# <head>의 검색용 정보와 본문 글·링크는 건드리지 않는다.
V2_ASSETS = BASE + 'assets/v2/'


def _v2_bar_nav(lang):
    """상단 메뉴. 모음 페이지(_v2_page)와 상세 페이지가 같은 것을 쓴다."""
    if lang == 'en':
        return ('<a href="' + BASE + 'en/category/kpop-idols.html">Idols</a>'
                '<a href="' + BASE + 'en/category/k-drama-actors.html">Actors</a>'
                '<a href="' + BASE + 'en/category/korean-musicians.html">Musicians</a>'
                '<a href="' + BASE + 'en/share/ranking.html">Ranking</a>'
                '<a href="' + BASE + 'en/match/">Book Match</a>')
    return ('<a href="' + BASE + 'recommend/idol.html">아이돌</a><a href="' + BASE + 'recommend/actor.html">배우</a>'
            '<a href="' + BASE + 'author/">작가</a><a href="' + BASE + 'share/ranking.html">랭킹</a>'
            '<a href="' + BASE + 'match/">취향 매칭</a>')


_V2_CSS_RULES = [
    # 딱딱한 그림자는 없앤다
    (re.compile(r'box-shadow:\s*-?\d+px -?\d+px 0 0 #000\b'), 'box-shadow: none'),
    # 테두리는 가는 회색 선으로
    (re.compile(r'(border(?:-(?:top|right|bottom|left))?:\s*)\d(?:\.\d)?px (solid|dashed) #(?:000|ccc|bbb)\b'),
     r'\g<1>1px \2 var(--border)'),
    # 바탕
    (re.compile(r'(background(?:-color)?:\s*)#(?:fcfaf5|fff|ffffff|fffdf7)\b', re.I), r'\1var(--bg)'),
    (re.compile(r'(background(?:-color)?:\s*)#(?:f4f4f0|f5f5f0|f5f5f5|a7f3d0|86efac|fbcfe8|fdf2f8)\b', re.I), r'\1var(--card)'),
    (re.compile(r'(background(?:-color)?:\s*)#(?:fff8e7|fffbe6|fff7c2|fef08a)\b', re.I), r'\1var(--hover)'),
    (re.compile(r'(background(?:-color)?:\s*)#(?:000|111)\b'), r'\1var(--ink)'),
    (re.compile(r'(background(?:-color)?:\s*)#(?:ff8cc6|ff6fb6)\b', re.I), r'\1var(--card)'),
    # 표지 줄을 접을 때 아래를 흐리게 덮는 바탕색
    (re.compile(r'rgba\(252,\s*250,\s*245,\s*([\d.]+)\)'), r'rgb(var(--bg-rgb) / \1)'),
    (re.compile(r'#fcfaf5\b', re.I), 'var(--bg)'),
    # 글자
    (re.compile(r'((?<![-\w])color:\s*)#(?:000|111|222|333|2563eb)\b', re.I), r'\1var(--ink)'),
    (re.compile(r'((?<![-\w])color:\s*)#(?:444|555|666)\b'), r'\1var(--soft)'),
    (re.compile(r'((?<![-\w])color:\s*)#(?:777|888|999)\b'), r'\1var(--muted)'),
    (re.compile(r'((?<![-\w])color:\s*)#(?:fff|ffffff)\b', re.I), r'\1var(--bg)'),
]
_V2_YELLOW_RULE = re.compile(r'\{[^{}]*background(?:-color)?:\s*#fde047[^{}]*\}', re.I)


def _v2_css(css):
    """옛 스타일 글의 색·테두리·그림자를 새 톤으로 바꾼다."""
    for pat, to in _V2_CSS_RULES:
        css = pat.sub(to, css)

    # 노란 바탕 위의 글자는 어두운 화면에서도 검게
    def _on_yellow(m):
        rule = m.group(0)
        if re.search(r'(?<![-\w])color:', rule):
            return re.sub(r'((?<![-\w])color:\s*)var\(--(?:ink|soft)\)', r'\1var(--on-yellow)', rule)
        return rule[:-1].rstrip().rstrip(';') + '; color: var(--on-yellow); }'
    return _V2_YELLOW_RULE.sub(_on_yellow, css)


def _v2_bar_html(lang='ko', alt_url='', search=True):
    """상단 바(메뉴 · 로고 · 검색 · 언어 · 밝게/어둡게). 밝게/어둡게 단추는 theme.js가 넣는다."""
    en = lang == 'en'
    return ('\n  <header class="bar">\n'
            '    <nav aria-label="' + ('Main menu' if en else '주요 메뉴') + '">' + _v2_bar_nav(lang) + '</nav>\n'
            '    <a class="logo" href="' + BASE + ('en/' if en else '') + '">' + '최애의 독서' + '</a>\n'
            '    <div class="right">' + ('<div class="site-search sm"></div>' if search else '')
            + (('<a class="lang" href="' + esc(alt_url) + '" hreflang="' + ('ko' if en else 'en') + '">'
                + ('한국어' if en else 'EN') + '</a>') if alt_url else '') + '</div>\n'
            '  </header>\n')


# Tailwind로 짠 단순 페이지(업데이트 내역·데이터 이용 안내)용 디자인 값. 홈(index.html)과 같은 값이다.
_V2_TW_COLORS = (
    "colors: { ink: 'rgb(var(--ink-rgb) / <alpha-value>)', black: 'rgb(var(--ink-rgb) / <alpha-value>)', "
    "paper: 'rgb(var(--bg-rgb) / <alpha-value>)', white: 'rgb(var(--bg-rgb) / <alpha-value>)', "
    "'paper-dark': 'rgb(var(--card-rgb) / <alpha-value>)', muted: 'rgb(var(--muted-rgb) / <alpha-value>)', "
    "'neo-mint': 'rgb(var(--card-rgb) / <alpha-value>)', 'neo-pink': 'rgb(var(--card-rgb) / <alpha-value>)', "
    "'neo-yellow': '#fde047' }, "
    "borderColor: { ink: 'rgb(var(--border-rgb) / <alpha-value>)' }, borderWidth: { 2: '1px', 4: '1px' }, "
    "fontWeight: { black: '700', bold: '500' }")
_V2_TW_SHADOW = "boxShadow: { neo: 'none', 'neo-lg': '0 16px 40px rgb(0 0 0 / .14)', 'neo-sm': 'none' }"


def _v2_tailwind(page, lang='ko', alt_url=''):
    """Tailwind로 짠 페이지 한 장에 새 디자인을 입힌다(색·테두리·그림자 값 교체 + 상단 바).
    이미 입힌 페이지면 그대로 돌려준다."""
    if 'assets/v2/theme.css' in page:
        return page
    page = re.sub(r'colors:\s*\{[^{}]*\}', _V2_TW_COLORS, page, count=1)
    page = re.sub(r'boxShadow:\s*\{[^{}]*\}', _V2_TW_SHADOW, page, count=1)
    page = re.sub(r'(<style>)(.*?)(</style>)', lambda m: m.group(1) + _v2_css(m.group(2)) + m.group(3), page, count=1, flags=re.S)
    page = page.replace('<style>',
                        '<link rel="stylesheet" href="' + V2_ASSETS + 'theme.css">\n'
                        '  <script src="' + V2_ASSETS + 'theme.js"></script>\n'
                        '  <style>', 1)
    page = page.replace('</head>', '  <link rel="stylesheet" href="' + V2_ASSETS + 'home.css">\n'
                        '  <link rel="stylesheet" href="' + V2_ASSETS + 'tailwind.css">\n</head>', 1)
    page = re.sub(r'(<body[^>]*>)', lambda m: m.group(1) + _v2_bar_html(lang, alt_url), page, count=1)
    return page.replace('</body>', '  <script src="' + V2_ASSETS + 'search.js" defer></script>\n</body>', 1)


def _v2_detail(page, lang='ko', alt_url=''):
    """다 만든 상세 페이지 HTML에 새 디자인을 입혀 돌려준다."""
    head, sep, body = page.partition('</head>')
    # <style> 안쪽과 본문의 style="…" 속성에 같은 규칙을 적용한다
    head = re.sub(r'(<style>)(.*?)(</style>)', lambda m: m.group(1) + _v2_css(m.group(2)) + m.group(3), head, flags=re.S)
    body = re.sub(r'style="([^"]*)"', lambda m: 'style="' + _v2_css(m.group(1)) + '"', body)
    head += ('  <link rel="stylesheet" href="' + BASE + 'assets/fonts/space-grotesk.css">\n'
             '  <link rel="stylesheet" href="' + BASE + 'assets/fonts/kopubworld.css">\n'
             '  <link rel="stylesheet" href="' + V2_ASSETS + 'theme.css">\n'
             '  <link rel="stylesheet" href="' + V2_ASSETS + 'detail.css">\n'
             '  <script src="' + V2_ASSETS + 'theme.js"></script>\n')
    bar = _v2_bar_html(lang, alt_url)
    body = re.sub(r'(<body[^>]*>)', lambda m: m.group(1) + bar, body, count=1)
    body = body.replace('</body>', '  <script src="' + V2_ASSETS + 'search.js" defer></script>\n</body>', 1)
    return head + sep + body


def _write_updates_page(entries):
    """updates.html 생성."""
    if entries:
        items_html = []
        for e in entries:
            celeb_names = sorted(e['celebs'].keys())
            tag_chips = [
                '<a href="share/' + quote(safe_filename(c), safe='') + '.html" '
                'class="inline-block px-2 py-0.5 mr-1 mb-1 border-2 border-ink bg-white '
                'hover:bg-neo-yellow shadow-neo-sm text-xs font-bold font-sans text-ink '
                'no-underline transition-all hover:-translate-y-0.5">#' + esc(c) + '</a>'
                for c in celeb_names
            ]
            tags = '\n      '.join(tag_chips)
            new_label = (' · <span class="text-neo-pink-700">새 셀럽 '
                         + str(e['new_celeb_count']) + '명</span>'
                         if e['new_celeb_count'] else '')
            items_html.append(
                '  <li class="border-2 border-ink bg-white shadow-neo p-4 sm:p-5">\n'
                '    <div class="flex flex-wrap items-baseline justify-between gap-2 mb-3">\n'
                '      <time datetime="' + e['date_iso'] + '" '
                'class="font-sans font-bold text-sm sm:text-base tracking-widest">'
                + e['date_short'] + '</time>\n'
                '      <span class="font-sans text-xs sm:text-sm text-muted">총 '
                + str(e['celeb_count']) + '명 · '
                + str(e['book_count']) + '권 추가 📕' + new_label + '</span>\n'
                '    </div>\n'
                '    <div>\n      ' + tags + '\n    </div>\n'
                '  </li>'
            )
        list_html = '\n'.join(items_html)
    else:
        list_html = ('  <li class="border-2 border-ink bg-white shadow-neo p-6 '
                     'text-center font-sans font-bold text-muted">'
                     '아직 업데이트 내역이 없습니다.</li>')

    page = (
        '<!DOCTYPE html>\n'
        '<html lang="ko">\n'
        '<head>\n' + GA_TAG +
        '  <meta charset="utf-8">\n'
        '  <meta name="viewport" content="width=device-width, initial-scale=1">\n'
        '  <title>업데이트 내역 | 최애의 독서</title>\n'
        '  <meta name="description" content="최애의 독서 데이터 업데이트 로그 — '
        '새로 추가된 연예인과 추천 도서 내역.">\n'
        '  <meta name="robots" content="index, follow">\n'
        '  <link rel="canonical" href="' + BASE + 'updates.html">\n'
        '  <link rel="icon" href="' + BASE + 'favicon.svg" type="image/svg+xml">\n'
        '  <link rel="stylesheet" href="' + BASE + 'assets/fonts/space-grotesk.css">\n'
        '  <link rel="stylesheet" href="' + BASE + 'assets/fonts/kopubworld.css">\n'
        '  <style>body{background:#fcfaf5;color:#000;-webkit-font-smoothing:antialiased;}</style>\n'
        '</head>\n'
        '<body class="font-serif">\n'
        '  <main class="max-w-3xl mx-auto px-4 sm:px-6 py-10 sm:py-16">\n'
        '    <header class="mb-10 text-center">\n'
        '      <a href="./" class="inline-block font-sans font-bold text-xs tracking-widest '
        'uppercase border-2 border-ink bg-white hover:bg-neo-yellow rounded-full px-4 py-2 '
        'no-underline text-ink transition-all mb-6">← 메인으로</a>\n'
        '      <h1 class="text-3xl sm:text-5xl font-black tracking-tight mb-3">'
        '업데이트 내역 📕</h1>\n'
        '      <p class="font-sans font-bold text-sm text-muted">'
        '최애의 독서 데이터(<code class="bg-neo-yellow px-1">data.csv</code>) 변경 로그</p>\n'
        '    </header>\n'
        '    <ul class="flex flex-col gap-4">\n'
        + list_html + '\n'
        '    </ul>\n'
        '    <footer class="mt-12 text-center font-sans text-xs text-muted">'
        '최근 ' + str(len(entries)) + '개 커밋 기준</footer>\n'
        '  </main>\n'
        '</body>\n'
        '</html>\n'
    )
    write_if_changed('updates.html', _v2_tailwind(page, 'ko', BASE + 'en/updates.html'))

_write_updates_page(update_entries)

# index.html 배너 주입
def _inject_updates_banner(html_text, entries):
    if not entries:
        return html_text
    headline = headline_for(entries[0])
    banner = (
        '<!-- updates-banner:start -->\n'
        '  <a href="updates.html" aria-label="업데이트 내역"\n'
        '     class="max-w-xl mx-auto w-full flex items-center justify-between gap-3 '
        'border-2 border-ink bg-neo-yellow shadow-neo-sm hover:shadow-neo '
        'hover:-translate-y-0.5 transition-all px-4 py-3 font-sans font-bold '
        'text-ink no-underline">\n'
        '    <span class="text-[10px] sm:text-xs tracking-widest uppercase whitespace-nowrap">'
        '📕 NEW</span>\n'
        '    <span class="flex-1 text-xs sm:text-sm truncate">' + esc(headline) + '</span>\n'
        '    <span class="text-xs sm:text-sm">→</span>\n'
        '  </a>\n'
        '  <!-- updates-banner:end -->'
    )
    if '<!-- updates-banner:start -->' in html_text:
        return re.sub(
            r'<!-- updates-banner:start -->.*?<!-- updates-banner:end -->',
            lambda _m: banner,
            html_text, flags=re.DOTALL,
        )
    return html_text.replace(
        '<section id="search"',
        banner + '\n\n  <section id="search"',
        1,
    )

# ── 3.6. 메인 고정 "요즘 핫한 사람" 한 줄 ──────────────────────────
# data/featured.json 에 적어둔 인물을 메인 상단에 고정 노출한다.
# 실제 카드(사진 포함)는 index.html의 JS가 그리지만, 크롤러가 JS 없이도
# 링크를 볼 수 있도록 여기서 정적 마크업을 함께 넣어둔다.

FEATURED_PATH = os.path.join('data', 'featured.json')


def load_featured(known_names):
    """featured.json을 읽어 (title, subtitle, picks) 반환. 없으면 picks=[]"""
    if not os.path.exists(FEATURED_PATH):
        return '', '', []
    try:
        with open(FEATURED_PATH, encoding='utf-8') as fp:
            raw = json.load(fp)
    except (json.JSONDecodeError, OSError) as e:
        print(f"⚠️ {FEATURED_PATH} 읽기 실패 — 고정 섹션을 건너뜁니다: {e}")
        return '', '', []

    picks = []
    for item in (raw.get('picks') or []):
        if isinstance(item, str):
            item = {'name': item}
        if not isinstance(item, dict):
            continue
        name = (item.get('name') or '').strip()
        if not name:
            continue
        if name not in known_names:
            print(f"⚠️ 고정 목록의 '{name}' 은(는) 데이터에 없는 이름이라 건너뜁니다")
            continue
        if any(p['name'] == name for p in picks):
            print(f"⚠️ 고정 목록에 '{name}' 이(가) 중복되어 한 번만 노출합니다")
            continue
        picks.append({
            'name':  name,
            'badge': (item.get('badge') or '').strip(),
            'note':  (item.get('note') or '').strip(),
        })

    return (raw.get('title') or '').strip(), (raw.get('subtitle') or '').strip(), picks[:12]


def _inject_featured(html_text, title, subtitle, picks):
    if picks:
        cards = []
        for p in picks:
            n = p['name']
            href = 'share/' + quote(safe_filename(n), safe='') + '.html'
            badge = (' <span class="font-sans font-bold text-[9px] tracking-widest uppercase '
                     'border border-ink bg-neo-pink px-1 py-0.5">'
                     + esc(p['badge']) + '</span>') if p['badge'] else ''
            cards.append(
                '      <a href="' + href + '" class="flex flex-col justify-center border-2 border-ink '
                'bg-white shadow-neo px-3 py-4 text-center no-underline text-ink">\n'
                '        <span class="font-black text-sm">' + esc(n) + '</span>' + badge + '\n'
                '        <span class="text-[10px] text-muted mt-1">'
                + str(len(celebs[n]['books'])) + '권</span>\n'
                '      </a>'
            )
        inner = '\n'.join(cards)
    else:
        inner = ''

    # 섹션 / 스크롤 탭 노출 여부
    sec_cls = 'w-full' if picks else 'w-full hidden'
    html_text = re.sub(
        r'<section id="featured" class="[^"]*">',
        '<section id="featured" class="' + sec_cls + '">',
        html_text,
        count=1,
    )
    tab_cls = 'spy-tab spy-tab-featured' if picks else 'spy-tab spy-tab-featured hidden'
    html_text = re.sub(
        r'(<a href="#featured" data-spy="featured" class=")[^"]*(">)',
        lambda m: m.group(1) + tab_cls + m.group(2),
        html_text,
    )

    if title:
        html_text = re.sub(
            r'(<h2 id="featured-title"[^>]*>).*?(</h2>)',
            lambda m: m.group(1) + esc(title) + m.group(2),
            html_text,
            count=1,
            flags=re.DOTALL,
        )
    html_text = re.sub(
        r'(<p id="featured-subtitle"[^>]*>).*?(</p>)',
        lambda m: m.group(1) + esc(subtitle) + m.group(2),
        html_text,
        count=1,
        flags=re.DOTALL,
    )
    return re.sub(
        r'(<div id="featured-container"[^>]*>).*?(</div>)',
        lambda m: m.group(1) + ('\n' + inner + '\n    ' if inner else '') + m.group(2),
        html_text,
        count=1,
        flags=re.DOTALL,
    )


featured_title, featured_subtitle, featured_picks = load_featured(celebs)
idx_html = _inject_featured(idx_html, featured_title, featured_subtitle, featured_picks)

# ── 3.6b. 메인 고정 "셀럽이 최근 추천한 책" ─────────────────────────
# data/pinned_books.json 에 편집기에서 직접 고른 (셀럽, 책) 짝을 메인에 노출한다.
# 카드(표지+셀럽 사진)는 index.html의 JS가 그리고, 여기서는 크롤러용 정적 링크만 넣는다.
# 고른 게 없으면 섹션과 스크롤 탭이 숨겨진 채로 둔다.

PINNED_PATH = os.path.join('data', 'pinned_books.json')


def load_pinned(celebs_by_name):
    """pinned_books.json을 읽어 (title, subtitle, items) 반환. 없으면 items=[]"""
    if not os.path.exists(PINNED_PATH):
        return '', '', []
    try:
        with open(PINNED_PATH, encoding='utf-8') as fp:
            raw = json.load(fp)
    except (json.JSONDecodeError, OSError) as e:
        print(f"⚠️ {PINNED_PATH} 읽기 실패 — 추천책 섹션을 건너뜁니다: {e}")
        return '', '', []

    items = []
    for it in (raw.get('items') or []):
        if not isinstance(it, dict):
            continue
        name = (it.get('celeb') or '').strip()
        title = (it.get('book') or '').strip()
        if not name or not title:
            continue
        c = celebs_by_name.get(name)
        if not c:
            print(f"⚠️ 추천책 고정의 '{name}' 은(는) 데이터에 없는 이름이라 건너뜁니다")
            continue
        book = next((b for b in c['books'] if b['title'] == title), None)
        if not book:
            print(f"⚠️ 추천책 고정의 '{name}' 에게 '{title}' 책이 없어 건너뜁니다")
            continue
        if any(x['celeb'] == name and x['book'] == title for x in items):
            continue
        items.append({
            'celeb': name,
            'book':  title,
            'author': book.get('author', ''),
            'badge': (it.get('badge') or '').strip(),
            'note':  (it.get('note') or '').strip(),
        })
    return (raw.get('title') or '').strip(), (raw.get('subtitle') or '').strip(), items[:6]


def _inject_pinned(html_text, title, subtitle, items):
    cards = []
    for it in items:
        href = 'share/' + quote(safe_filename(it['celeb']), safe='') + '.html'
        cards.append(
            '      <a href="' + href + '" class="pinned-card flex flex-col border-2 border-ink '
            'bg-white shadow-neo p-4 no-underline text-ink">\n'
            '        <span class="font-black text-base">' + esc(it['book']) + '</span>\n'
            '        <span class="text-xs text-muted mt-1">' + esc(it['celeb']) + '의 책'
            + ((' · ' + esc(it['author'])) if it['author'] else '') + '</span>\n'
            '      </a>'
        )
    inner = '\n'.join(cards)

    sec_cls = 'w-full' if items else 'w-full hidden'
    html_text = re.sub(r'<section id="pinned" class="[^"]*">',
                       lambda m: '<section id="pinned" class="' + sec_cls + '">', html_text, count=1)
    tab_cls = 'spy-tab spy-tab-pinned' if items else 'spy-tab spy-tab-pinned hidden'
    html_text = re.sub(r'(<a href="#pinned" data-spy="pinned" class=")[^"]*(">)',
                       lambda m: m.group(1) + tab_cls + m.group(2), html_text)
    if title:
        html_text = re.sub(r'(<h2 id="pinned-title"[^>]*>).*?(</h2>)',
                           lambda m: m.group(1) + esc(title) + m.group(2),
                           html_text, count=1, flags=re.DOTALL)
    html_text = re.sub(r'(<p id="pinned-subtitle"[^>]*>).*?(</p>)',
                       lambda m: m.group(1) + esc(subtitle) + m.group(2),
                       html_text, count=1, flags=re.DOTALL)
    return re.sub(r'(<div id="pinned-container"[^>]*>).*?(</div>\s*</section>)',
                  lambda m: m.group(1) + ('\n' + inner + '\n    ' if inner else '') + m.group(2),
                  html_text, count=1, flags=re.DOTALL)


pinned_title, pinned_subtitle, pinned_items = load_pinned(celebs)
idx_html = _inject_pinned(idx_html, pinned_title, pinned_subtitle, pinned_items)

idx_html = _inject_updates_banner(idx_html, update_entries)

# 그룹으로 찾기 — 한국어 메인. 그룹 공식 색으로 박스를 칠한다.
_ko_group_chips = '\n'.join(
    '      <a href="' + 'group/' + quote(g['slug'], safe='') + '.html" '
    'class="flex flex-col justify-between border-2 border-ink bg-white shadow-neo-sm hover:shadow-neo '
    'hover:-translate-y-0.5 transition-all px-3 py-2.5"'
    + ((' style="' + group_box_style(g['en'])[0] + '"') if group_box_style(g['en'])[0] else '') + '>\n'
    '        <span class="font-black text-sm md:text-base leading-tight word-break-keep">' + esc(g['ko']) + '</span>\n'
    '        <span class="font-sans text-[10px] md:text-xs font-bold opacity-80">' + str(len(g['members'])) + '명 · '
    + str(g['n_books']) + '권</span>\n'
    '      </a>'
    for g in sorted(ko_groups.values(), key=lambda g: (-len(g['members']), g['ko']))
)
_ko_groups_section = (
    '<!-- groups:start -->\n'
    '  <section id="groups" class="border-t-4 border-ink pt-12 md:pt-16 w-full">\n'
    '    <h2 class="text-2xl md:text-3xl font-black mb-2 word-break-keep">그룹으로 찾기</h2>\n'
    '    <p class="text-sm md:text-base font-bold text-muted mb-8 word-break-keep">'
    '멤버들이 읽은 책을 그룹별로 모아 봤어요 (' + str(len(ko_groups)) + '개 그룹). 박스 색은 그룹 공식 색이에요.</p>\n'
    '    <div class="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 gap-3 md:gap-4">\n'
    + _ko_group_chips + '\n'
    '    </div>\n'
    '  </section>\n'
    '  <!-- groups:end -->'
)
if '<!-- groups:start -->' in idx_html:
    idx_html = re.sub(r'<!-- groups:start -->.*?<!-- groups:end -->',
                      lambda m: _ko_groups_section, idx_html, flags=re.DOTALL)
elif ko_groups:
    idx_html = idx_html.replace('<section id="common-books"',
                                _ko_groups_section + '\n\n  <section id="common-books"', 1)

write_if_changed('index.html', idx_html)
if featured_picks:
    print("✅ 메인 고정 인물 " + str(len(featured_picks)) + "명: "
          + ', '.join(p['name'] for p in featured_picks))
else:
    print("ℹ️ 메인 고정 인물 없음 (data/featured.json) — 섹션 숨김")
if pinned_items:
    print("✅ 메인 고정 추천책 " + str(len(pinned_items)) + "권: "
          + ', '.join(i['celeb'] + '·' + i['book'] for i in pinned_items))
else:
    print("ℹ️ 메인 고정 추천책 없음 (data/pinned_books.json) — 섹션 숨김")
print(f"✅ index.html 정적 목록 갱신: {len(sorted_names)}명")
print(f"✅ updates.html 생성 ({len(update_entries)} 항목)")

# ── 4. share 페이지 생성 (SEO 강화) ─────────────────────────────────

os.makedirs('share', exist_ok=True)
os.makedirs('share/book', exist_ok=True)

# 책 역방향 페이지 생성 데이터 사전 계산 (share 페이지에서 책 페이지로 내부링크 걸기 위함)
book_celebs = {}
for _name, _info in celebs.items():
    _seen = set()
    for _b in _info['books']:
        _t = _b['title'].strip()
        if _t in _seen:
            continue
        _seen.add(_t)
        if _t not in book_celebs:
            book_celebs[_t] = {
                'celebs': [], 'author': _b['author'],
                'publisher': _b['publisher'],
                'coverUrl': _b.get('coverUrl', '')
            }
        book_celebs[_t]['celebs'].append(_name)

def merge_title_variants(items):
    """띄어쓰기만 다른 제목('어린왕자'/'어린 왕자')은 랭킹에서 한 권으로 합친다.
    대표 제목은 읽은 사람이 더 많은 쪽."""
    groups = {}
    for t, bi in items:
        groups.setdefault(re.sub(r'\s+', '', t), []).append((t, bi))
    merged = []
    for g in groups.values():
        g.sort(key=lambda x: -len(x[1]['celebs']))
        t, bi = g[0]
        if len(g) > 1:
            celebs_u = list(dict.fromkeys(c for _, b in g for c in b['celebs']))
            bi = dict(bi, celebs=celebs_u)
        merged.append((t, bi))
    return merged

# 2명 이상이 읽은 책만 책 페이지가 생성됨 → 그 책 제목 set
books_with_pages = {t for t, bi in book_celebs.items() if len(bi['celebs']) >= 2}

# 책 제목 → 영문 제목 매핑 (검수 완료된 첫 비어있지 않은 값)
book_title_en = {}
# 책 제목 → 영문 작가 매핑
book_author_en = {}
for _name, _info in celebs.items():
    for _b in _info['books']:
        _t = _b['title'].strip()
        if _b.get('title_en') and _t not in book_title_en:
            book_title_en[_t] = _b['title_en']
        if _b.get('author_en') and _t not in book_author_en:
            book_author_en[_t] = _b['author_en']

# 짧은 공유 주소는 페이지 안의 '링크 복사' 버튼에서도 쓰므로 여기서 미리 배정한다
assign_shorts('book', sorted(
    (t, book_title_en.get(t) or '') for t in books_with_pages), cap=36)

# ── 공유 미리보기 카드 (data/og.json) ─────────────────────────────────
# tools/make_og.py 가 그린 1200×630 카드. 없으면(새 셀럽이 아직 안 그려졌으면)
# 예전처럼 셀럽 사진을 쓴다. 카드가 바뀌면 메신저가 옛 그림을 계속 보여 주지 않게 ?v= 를 붙인다.
try:
    with open('data/og.json', encoding='utf-8') as f:
        OG_CARDS = json.load(f)
except (FileNotFoundError, json.JSONDecodeError):
    OG_CARDS = {}


def og_card(name, lang='ko'):
    """(이미지 주소, 너비, 높이) 또는 None. lang='en' 이면 영문 카드."""
    c = OG_CARDS.get(name) or {}
    file, fp = (c.get('file_en'), c.get('fp_en')) if lang == 'en' else (c.get('file'), c.get('fp'))
    if file and os.path.exists(file):
        return BASE + file + '?v=' + (fp or ''), 1200, 630
    return None


# ── 작가 페이지 대상 (/author/*.html) ────────────────────────────────
# "한강 책 읽은 연예인", "하루키 좋아하는 아이돌"처럼 작가 이름으로 찾는 검색어를 받는다.
# 언급이 적은 작가까지 만들면 책 페이지 때처럼 얇은 템플릿 페이지가 쌓이므로,
# (셀럽, 책) 언급이 이 수 이상인 작가만 만든다.
AUTHOR_MIN_MENTIONS = 10

author_mentions = {}   # 작가 → {(셀럽, 책 제목)}
for _name, _info in celebs.items():
    for _b in _info['books']:
        _a = (_b['author'] or '').strip()
        if _a:
            author_mentions.setdefault(_a, set()).add((_name, _b['title'].strip()))
author_pages = {a for a, m in author_mentions.items() if len(m) >= AUTHOR_MIN_MENTIONS}
AUTHOR_HUB_URL = BASE + 'author/'


def make_author_url(author):
    return BASE + 'author/' + quote(safe_filename(author), safe='') + '.html'


def author_html(author):
    """작가 이름 — 작가 페이지가 있으면 링크로"""
    a = (author or '').strip()
    if a in author_pages:
        return '<a href="' + esc(make_author_url(a)) + '">' + esc(a) + '</a>'
    return esc(a)


def author_ld(author):
    a = (author or '').strip()
    if not a:
        return None
    return {'@type': 'Person', 'name': a,
            **({'url': make_author_url(a)} if a in author_pages else {})}


# ── 한국어 조사 ──────────────────────────────────────────────────────
# 받침 유무로 을/를, 이/가, 은/는 을 고른다 ('한강을', '무라카미 하루키를').
# 끝 글자가 한글이 아니면 고를 수 없어 '(을)를'처럼 둘 다 적는다.
def josa(word, pair):
    a, b = pair.split('/')
    w = (word or '').strip()
    if not w or not ('가' <= w[-1] <= '힣'):
        return '(' + a + ')' + b
    return a if (ord(w[-1]) - 0xAC00) % 28 else b


# ── 출처 종류 ────────────────────────────────────────────────────────
# 첫 문단에 "출처는 유튜브 2건, SNS 1건"처럼 적는다. 검색·AI 답변이 근거를 확인할 수 있게.
_SNS_HOSTS = ('instagram.com', 'x.com', 'twitter.com', 'weverse.io', 'threads.net',
              'threads.com', 'tiktok.com', 'facebook.com', 'bubble', 'fromm',
              'blog.naver.com', 'm.blog.naver.com', 'tistory.com', 'vlive.tv')


def source_kind(url):
    host = urlparse(url or '').netloc.lower()
    if not host:
        return ''
    if 'youtube.com' in host or 'youtu.be' in host:
        return '유튜브'
    if any(h in host for h in _SNS_HOSTS):
        return 'SNS'
    return '기사·방송 등'


def source_summary(urls):
    kinds = {}
    for u in urls:
        k = source_kind(u)
        if k:
            kinds[k] = kinds.get(k, 0) + 1
    order = ['유튜브', 'SNS', '기사·방송 등']
    parts = [k + ' ' + str(kinds[k]) + '건' for k in order if k in kinds]
    return ('출처는 ' + ', '.join(parts) + '이에요.') if parts else ''


# ── 도움 주신 곳 ─────────────────────────────────────────────────────
# 한 셀럽의 책 여러 권이 같은 출처에서 나오면(같은 글·영상, 같은 유튜브 채널, 또는 X 한 계정의
# 여러 타래) 책마다 같은 링크를 되풀이하지 않고 페이지 맨 아래에 접어서 모아 고마움을 표시한다.
# 서점 책 소개 페이지는 출처로 치지 않는다(『읽는 사람』 인터뷰집만 예외).
THANKS_MIN_BOOKS = 2
_THANKS_NAMES = {
    'instagram.com': 'Instagram', 'theqoo.net': '더쿠', 'dcinside.com': '디시인사이드',
    'naver.com': 'Naver Blog', 'tistory.com': 'Tistory', 'tiktok.com': 'TikTok',
    'daum.net': 'Daum Cafe', 'hankyung.com': '한국경제', 'sedaily.com': '서울경제',
    'chosun.com': '조선일보', 'joongang.co.kr': '중앙일보', 'seoul.co.kr': '서울신문',
    'notion.site': 'Notion', 'marieclairekorea.com': '마리끌레르',
    'harpersbazaar.co.kr': '하퍼스 바자', 'allurekorea.com': '얼루어 코리아',
    'singleskorea.com': '싱글즈', 'millie.co.kr': '밀리의 서재', 'postype.com': 'Postype',
    'hatenadiary.com': 'Hatena', 'fastpapermag.com': 'FASTPAPER', 'yes24.com': 'YES24',
    'kyobobook.co.kr': '교보문고', 'aladin.co.kr': '알라딘', 'youtube.com': 'YouTube',
    'cine21.com': '씨네21', 'gqkorea.co.kr': 'GQ Korea', 'wkorea.com': 'W Korea', 'elle.co.kr': 'ELLE Korea',
    'imbc.com': 'MBC', 'namu.wiki': '나무위키', 'vogue.co.kr': 'VOGUE Korea', 'bazaar.co.kr': '하퍼스 바자',
}
_READING_PEOPLE = '118286898'   # 허윤선 인터뷰집 『읽는 사람』(민음사)
_YT_CHANNELS = {}
try:
    with open('data/youtube_channels.json', encoding='utf-8') as _f:
        _YT_CHANNELS = json.load(_f)
except (OSError, ValueError):
    pass


def _thanks_key(url):
    """(묶는 열쇠, 표시 이름, 링크). 서점 책 페이지처럼 출처가 아닌 것은 None."""
    p = urlparse(url or '')
    host = p.netloc.lower()
    for pre in ('www.', 'm.', 'mobile.'):
        if host.startswith(pre):
            host = host[len(pre):]
    if not host:
        return None
    parts = [x for x in p.path.split('/') if x]
    if parts and parts[0].lower().lstrip('@') in _SOURCE_HIDE:
        return None
    if host in ('x.com', 'twitter.com'):
        if parts and parts[0].lower() not in ('i', 'intent', 'share', 'search', 'home'):
            return 'x:' + parts[0].lower(), '@' + parts[0], 'https://x.com/' + parts[0]
        return None
    if host in ('youtube.com', 'youtu.be'):
        vid = parts[0] if host == 'youtu.be' and parts else (parse_qs(p.query).get('v') or [''])[0]
        ch = _YT_CHANNELS.get(vid) or {}
        if ch.get('name'):
            return 'yt:' + ch['name'], ch['name'], ch.get('url') or url
        return url, 'YouTube', url
    if host == 'yes24.com' and parts[:2] == ['product', 'goods']:
        if parts[2:3] == [_READING_PEOPLE]:
            return url, '읽는 사람', url
        return None
    if host.endswith('kyobobook.co.kr') and host.startswith('product.'):
        return None
    if host == 'blog.naver.com' and parts:
        return 'nb:' + parts[0].lower(), parts[0] + ' (Naver Blog)', 'https://blog.naver.com/' + parts[0]
    if host == 'tiktok.com' and parts and parts[0].startswith('@'):
        return 'tt:' + parts[0].lower(), parts[0], 'https://www.tiktok.com/' + parts[0]
    if host == 'instagram.com' and len(parts) == 1 and parts[0] not in ('p', 'reel', 'reels', 'stories'):
        return 'ig:' + parts[0].lower(), '@' + parts[0], 'https://www.instagram.com/' + parts[0] + '/'
    label = next((n for h, n in _THANKS_NAMES.items() if host == h or host.endswith('.' + h)), host)
    return url, label, url


def thanks_items(books, min_books=THANKS_MIN_BOOKS):
    """[(열쇠, 표시 이름, 링크, 권수)] — 같은 출처가 책 min_books권 이상인 것만, 권수 많은 순."""
    groups = {}
    for b in books:
        src = (b.get('source') or '').strip()
        if not src.startswith('http'):
            continue
        k = _thanks_key(src)
        if not k:
            continue
        g = groups.setdefault(k[0], [set(), k[1], k[2]])
        g[0].add(b['title'])
    # 같은 매체가 유튜브·웹으로 나뉘어도 한 곳으로 센다 (이름이 같으면 합침, 링크는 책이 더 많은 쪽)
    merged = {}
    for key, g in sorted(groups.items(), key=lambda kv: -len(kv[1][0])):
        m = merged.setdefault(g[1].lower(), [key, g[1], g[2], set()])
        m[3] |= g[0]
    out = [(m[0], m[1], m[2], len(m[3])) for m in merged.values() if len(m[3]) >= min_books]
    out.sort(key=lambda x: (-x[3], x[1].lstrip('@').lower()))
    return out


def special_thanks_html(books, who, lang='ko'):
    """한 사람의 책 정보에 책 2권 이상 기여한 출처를 소개 문단 아래 'Special Thanks to' 카드로 보여준다."""
    items = thanks_items(books)[:8]
    if not items:
        return ''
    ko = (lang == 'ko')
    chips = ''
    for key, name, url, n in items:
        person = key.split(':', 1)[0] in ('x', 'ig', 'nb', 'tt')
        platform = {'x': 'X', 'ig': 'Instagram', 'nb': 'Naver Blog', 'tt': 'TikTok', 'yt': 'YouTube'}.get(
            key.split(':', 1)[0] if ':' in key else '', '')
        name = name.replace(' (Naver Blog)', '')
        cnt = (str(n) + '권') if ko else (str(n) + ' books')
        chips += ('<li><a class="st-chip" href="' + esc(url)
                  + '" rel="nofollow noopener noreferrer" target="_blank">'
                  + '<span class="st-name">' + (esc(('팬 계정(' + name + '님)') if ko else ('Fan account (' + name + ')'))
                                                  if person else esc(name)) + '</span>'
                  + '<span class="st-meta">' + (platform + ' · ' if platform else '') + cnt + '</span></a></li>')
    if ko:
        sub = esc(who) + '의 책 정보를 2권 이상 채워 주신 분들이에요. 고맙습니다!'
        note = '표기 변경·삭제를 원하시면 <a href="https://forms.gle/Sd3ZQTahZNbUjbdz7">제보 링크</a>로 알려 주세요.'
    else:
        sub = 'These sources filled in 2 or more of the book entries for ' + esc(who) + '. Thank you!'
        note = 'To change or remove a credit, let us know through <a href="https://forms.gle/ioosSU2D2V3CHg2h8">this form</a>.'
    return ('  <details class="special-thanks">\n'
            '    <summary class="st-h"><span>💛 Special Thanks to</span>'
            '<span class="st-n">' + str(len(items)) + '</span>'
            '<span class="st-more" data-show="' + ('보기' if ko else 'Show') + '" data-hide="'
            + ('접기' if ko else 'Hide') + '"></span></summary>\n'
            '    <p class="st-sub">' + sub + '</p>\n'
            '    <ul class="st-list">' + chips + '</ul>\n'
            '    <p class="st-note">' + note + '</p>\n'
            '  </details>\n')


def date_ko(iso):
    try:
        d = datetime.date.fromisoformat(iso)
    except (TypeError, ValueError):
        return ''
    return f'{d.year}년 {d.month}월 {d.day}일'


def book_cite(b):
    """『제목』(저자)"""
    a = (b['author'] or '').strip()
    return '『' + esc(b['title'].strip()) + '』' + (('(' + esc(a) + ')') if a else '')


def celeb_answer_html(name, books, updated):
    """셀럽 페이지 첫 문단. "OO이 읽은 책"을 물으면 이 문단이 곧 답이 되게 쓴다."""
    n = len(books)
    # 대표 도서: 여러 셀럽이 함께 고른 책(알려진 책)부터
    picks = sorted(books, key=lambda b: (-len(book_celebs.get(b['title'].strip(), {}).get('celebs', [])),
                                         title_sort_key(b['title'])))
    # 이름 끝이 'RM(BTS)'처럼 한글이 아니면 이/가를 고를 수 없어 '의'로 잇는다
    who = esc(name) + '의 읽은 책은'
    if n == 1:
        out = who + ' 지금까지 ' + book_cite(books[0]) + ' 한 권이 확인됐어요.'
    else:
        out = who + ' 지금까지 <strong>' + str(n) + '권</strong>이 확인됐어요. '
        if n <= 3:
            out += ', '.join(book_cite(b) for b in picks) + ' 이렇게 ' + str(n) + '권이에요.'
        else:
            out += '대표적으로 ' + ', '.join(book_cite(b) for b in picks[:3]) + ' 등이 있어요.'
    src = source_summary(b.get('source') for b in books)
    if src:
        out += ' ' + src
    if updated and date_ko(updated):
        out += (' <span class="updated">마지막 업데이트 <time datetime="' + updated + '">'
                + date_ko(updated) + '</time></span>')
    return out


# ── 페이지 내용이 바뀐 날 ─────────────────────────────────────────────
# sitemap lastmod와 페이지 본문의 '마지막 업데이트'가 같은 날짜를 쓰도록 여기서 정의한다.
# 처음 적을 때의 날짜: data.csv 전체 이력에서 그 페이지 책이 마지막으로
# 들어온 날. 이력을 다 훑는 건 느리므로 처음 보는 페이지가 있을 때만 한 번 한다.
_all_book_dates = None

def _seed_date(pairs):
    global _all_book_dates
    if _all_book_dates is None:
        _all_book_dates = {}
        for _e in build_updates_entries(limit=5000):   # 최신순
            for _c, _ts in _e['celebs'].items():
                for _t in _ts:
                    _all_book_dates.setdefault((_c, (_t or '').strip()), _e['date_iso'])
    ds = [_all_book_dates.get((c, (t or '').strip())) for c, t in pairs]
    ds = [d for d in ds if d]
    return max(ds) if ds else ''

def celeb_page_data(name):
    info = celebs[name]
    return {
        'name': name, 'img': info['img'], 'name_en': info.get('name_en'),
        'bio': [get_bio(name, 'ko'), get_bio(name, 'en')],
        # 함께 추천한 셀럽도 페이지에 보이므로 넣는다
        'books': sorted(([b, sorted(book_celebs.get(b['title'].strip(), {}).get('celebs', []))]
                         for b in info['books']),
                        key=lambda x: json.dumps(x, ensure_ascii=False, sort_keys=True)),
    }

def ld_datetime(d):
    """구조화 데이터용 날짜: 'YYYY-MM-DD' → 'YYYY-MM-DDT00:00:00+09:00' (Google은 시간·시간대 포함 ISO 8601 요구)."""
    if not d:
        return None
    return d + 'T00:00:00+09:00' if len(d) == 10 else d


def celeb_page_lastmod(path, name):
    return content_lastmod(path, celeb_page_data(name),
                           lambda: _seed_date((name, b['title']) for b in celebs[name]['books']))

def book_page_lastmod(path, title):
    rows = []
    for c in sorted(book_celebs.get(title, {}).get('celebs', [])):
        rows += [[c, b] for b in celebs[c]['books'] if b['title'].strip() == title]
    return content_lastmod(path, {'title': title, 'rows': rows,
                                  'title_en': book_title_en.get(title, '')},
                           lambda: _seed_date((c, title) for c, _b in rows))

# ── 책 페이지 색인 기준 ──────────────────────────────────────────────
#
# 책 페이지는 제목·저자·셀럽 이름 몇 개뿐이라 본문이 100~300자에 그쳤다.
# 이런 템플릿 페이지가 수백 개 한꺼번에 생기자 서치콘솔에서 "발견됨 - 현재
# 색인이 생성되지 않음"이 265개까지 늘었고, 내용이 충분한 셀럽 페이지까지
# 크롤링 대기열에 밀렸다. 그래서
#   1) 셀럽별 추천 코멘트·출처와 관련 책 링크를 책 페이지에 싣고
#   2) 코멘트가 한 건도 없는 책 페이지는 noindex로 두고 sitemap에서 뺀다.
# 페이지 자체는 남겨 두므로 셀럽 페이지의 내부 링크와 공유 주소는 그대로 산다.

def book_notes(title):
    """[(셀럽, 코멘트, 영문 코멘트, 출처 URL)] — 셀럽 가나다순."""
    out = []
    for c in sorted(book_celebs[title]['celebs']):
        for b in celebs[c]['books']:
            if b['title'].strip() == title:
                src = b.get('source') or ''
                out.append((c, (b.get('comment') or '').strip(),
                            (b.get('comment_en') or '').strip(),
                            src if src.startswith('http') else ''))
                break
    return out


def book_indexable(title, lang='ko'):
    key = 1 if lang == 'ko' else 2
    return title in books_with_pages and any(n[key] for n in book_notes(title))


def related_books(title, pool, limit=6):
    """같은 분야에서 많이 읽힌 다른 책 — (분야, [책]). 읽은 셀럽 수 많은 순, 같은 저자 책은 뺀다.
    분야를 모르거나 같은 분야 책이 2권 미만이면 (None, [])."""
    g = _taste._genre_of(_subjects_db, title)
    if not g:
        return None, []
    author = (book_celebs[title]['author'] or '').strip()
    scored = []
    for t in pool:
        if t == title:
            continue
        if author and (book_celebs[t]['author'] or '').strip() == author:
            continue
        gt = _taste._genre_of(_subjects_db, t)
        if gt and gt[0] == g[0]:
            scored.append((-len(book_celebs[t]['celebs']), t))
    out = [t for _, t in sorted(scored)[:limit]]
    return (g, out) if len(out) >= 2 else (None, [])


def same_author_books(title, pool, limit=6):
    a = (book_celebs[title]['author'] or '').strip()
    if not a:
        return []
    return sorted(t for t in pool
                  if t != title and (book_celebs[t]['author'] or '').strip() == a)[:limit]

# sitemap 이미지 정보 수집용
sitemap_images = {}  # { url: [image_url, ...] }

# 가나다 순 정렬된 셀럽 이름 (이전/다음 페이지네이션용)
sorted_celeb_names = sorted(celebs.keys())
celeb_index = {n: i for i, n in enumerate(sorted_celeb_names)}

for name, info in celebs.items():
    img   = info['img']
    books = info['books']
    safe  = quote(name, safe='')
    fn    = safe_filename(name)
    page_url    = make_celeb_url(name)
    redirect_url = BASE + '?celeb=' + safe

    # 이미지 수집
    page_images = []
    if img and img.startswith('http'):
        page_images.append(img)
    for b in books:
        if b['coverUrl'] and b['coverUrl'].startswith('http'):
            page_images.append(b['coverUrl'])
    sitemap_images[page_url] = page_images

    n_books = len(books)
    # description: "RM(BTS) 독서 기록 한눈에! RM(BTS)의 인생책과 추천 도서 9권 공개 — 공감의 배신, 데미안 등 RM(BTS) 책 추천·독서 리스트 전체."
    top3 = ', '.join(esc(b['title']) for b in books[:3])
    desc_text = (
        esc(name) + ' 독서 기록 한눈에! '
        + esc(name) + '의 인생책과 추천 도서 ' + str(n_books) + '권 공개 — '
        + top3 + (' 등 ' if n_books > 3 else ' ')
        + esc(name) + ' 책 추천·독서 리스트 전체.'
    )

    # meta keywords는 구글이 쓰지 않고, 수십 개를 반복하면 스팸처럼 보일 수 있다.
    # 서치콘솔에 실제로 들어오는 검색어 몇 개만 남긴다.
    _alt = ja_zh_names(name)
    keyword_variants = ', '.join([
        esc(name) + ' 추천 책', esc(name) + ' 읽은 책', esc(name) + ' 책 추천',
        esc(name) + ' 인생책', esc(name) + ' 독서',
        '연예인 추천책', '최애의 독서',
    ] + [esc(a) for a in _alt])

    # 서치콘솔(12개월): '이름 책 (추천)'·'추천 책'이 대부분이고 '독서 기록'은 검색어에 없다.
    # 제목은 '추천 책 · 읽은 책 · 독서 기록'. 권수는 검색어에 안 쓰이고 책이 늘 때마다
    # 제목이 바뀌므로 넣지 않는다.
    page_title = esc(name) + ' 추천 책 · 읽은 책 · 독서 기록 | 최애의 독서'
    h1_text    = esc(name) + ' 추천 책 · 읽은 책 · 독서 기록'

    page_updated = celeb_page_lastmod('share/' + fn + '.html', name)
    og_img, og_w, og_h = og_card(name) or (img, 600, 600)
    _group = KO_GROUP_OF.get(name)
    json_ld = {
        '@context': 'https://schema.org',
        '@type': 'ProfilePage',
        'name': page_title,
        'url': page_url,
        'description': name + '의 인생책과 추천 도서 ' + str(n_books) + '권',
        'dateModified': ld_datetime(page_updated),
        'mainEntity': {
            '@type': 'Person',
            'name': name,
            'image': img,
            'description': name + '의 인생책과 추천 도서 ' + str(n_books) + '권 전체 목록',
            'alternateName': _alt or None,
            'memberOf': ({'@type': 'MusicGroup' if is_idol(name) else 'Organization',
                          'name': _group['ko'], 'url': make_group_url(_group)}
                         if _group else None),
        },
        'isPartOf': {
            '@type': 'WebSite',
            'name': '최애의 독서',
            'url': BASE
        }
    }

    # ItemList는 별도 JSON-LD 블록으로 분리 (GSC가 mainEntityOfPage 안의 ItemList를 인식 못함)
    itemlist_ld = {
        '@context': 'https://schema.org',
        '@type': 'ItemList',
        'name': name + '이 읽은 책 ' + str(n_books) + '권',
        'numberOfItems': n_books,
        'itemListElement': [
            {
                '@type': 'ListItem',
                'position': i + 1,
                'item': {
                    '@type': 'Book',
                    'name': b['title'],
                    'url': make_book_url(b['title'].strip()) if book_indexable(b['title'].strip()) else None,
                    'image': b['coverUrl'] if (b['coverUrl'] or '').startswith('http') else None,
                    'author': author_ld(b['author']),
                    'publisher': {'@type': 'Organization', 'name': b['publisher']} if b['publisher'] else None,
                }
            }
            for i, b in enumerate(books)
        ]
    }

    json_ld = clean_none(json_ld)
    itemlist_ld = clean_none(itemlist_ld)

    breadcrumb_ld = {
        '@context': 'https://schema.org',
        '@type': 'BreadcrumbList',
        'itemListElement': [
            {
                '@type': 'ListItem',
                'position': 1,
                'name': '홈',
                'item': BASE
            },
            {
                '@type': 'ListItem',
                'position': 2,
                'name': name + '의 독서 리스트',
                'item': page_url
            }
        ]
    }

    # 책 테이블 행 (표지·도서명은 알라딘 외부 링크, 출처는 별도 외부링크)
    book_cards_html = ''   # 카드 그리드 (표 대체)
    spine_html = ''        # 책등 보기
    cover_tiles = []       # 표지 보기
    taste_refs = {}        # 독서 취향 키워드 말풍선 — 제목 → (리스트 칸 id, 제목, 표지)
    shared_count = 0       # 다른 셀럽과 공유된 책 권수 (섹션 헤더용)
    # 책장·목록은 가나다 순. 최근 추가된 책은 위쪽 NEW 칸에 따로 모은다.
    list_books = sorted(books, key=lambda x: title_sort_key(x['title']))
    new_items = []
    for i, b in enumerate(list_books):
        has_book_page = b['title'] in books_with_pages

        # 알라딘 상품 URL (CSV의 '&amp;'는 디코드 후 esc로 재이스케이프)
        # 일부 행은 '도서 정보' 칸에 이미지 URL이 들어있으니 그런 경우는 링크로 쓰지 않음
        aladin_url = ''
        raw_link = b.get('link') or ''
        if raw_link.startswith('http') and not raw_link.lower().rstrip().endswith(
            ('.jpg', '.jpeg', '.png', '.gif', '.webp', '.bmp')
        ):
            aladin_url = esc(html.unescape(raw_link))

        # 최근에 들어온 책이면 표지·책등에 붙일 날짜
        _added = new_book_date(name, b['title'])

        # 표지
        if b['coverUrl'] and b['coverUrl'].startswith('http'):
            cover_inner = ('<img src="' + esc(b['coverUrl']) + '" alt="' + esc(b['title'])
                           + ' 표지" loading="lazy">')
        else:
            cover_inner = '<div class="rl-no-cover">📕</div>'
        _cover_badge = cover_new_badge(_added)
        if aladin_url:
            cover_html = ('<a class="rl-cover" href="' + aladin_url
                          + '" rel="nofollow noopener noreferrer" target="_blank" '
                          'aria-label="' + esc(b['title']) + ' 알라딘에서 보기">'
                          + _cover_badge + cover_inner + '</a>')
        else:
            cover_html = '<div class="rl-cover">' + _cover_badge + cover_inner + '</div>'

        # 제목
        if aladin_url:
            title_html = ('<a href="' + aladin_url
                          + '" rel="nofollow noopener noreferrer" target="_blank">'
                          + esc(b['title']) + '</a>')
        else:
            title_html = esc(b['title'])

        # 저자 · 출판사
        byline_parts = []
        if b['author']:    byline_parts.append(author_html(b['author']))
        if b['publisher']: byline_parts.append(esc(b['publisher']))
        byline_html = ' · '.join(byline_parts)

        # 책 정보(예스24) · 출처 — 표지·제목 링크를 모르는 사람도 바로 찾게 버튼으로 둔다
        # 출처는 URL이면 링크 버튼, URL이 아닌 글이면 '출처: 글' 로 그대로 보여준다.
        source_html = ('<a class="rl-source" href="' + esc(yes24_book_url(b['title'], raw_link, b['coverUrl']))
                       + '" rel="nofollow noopener noreferrer" target="_blank" title="예스24에서 보기">📖 책 정보</a>')
        _src = (b['source'] or '').strip()
        if _src.startswith('http'):
            source_html += ' ' + source_button(_src, '🔗 출처', 'ko')
        elif _src:
            source_html += ' <span class="rl-source-text">출처: ' + esc(_src) + '</span>'

        # 함께 추천한 다른 셀럽 (카드 안에 임베드)
        shared_html = ''
        if has_book_page:
            shared_count += 1
            other_celebs = [c for c in book_celebs[b['title']]['celebs'] if c != name]
            if other_celebs:
                chips = ''.join(
                    '<a class="rl-celeb-chip" href="' + esc(
                        BASE + 'share/' + quote(safe_filename(_oc), safe='') + '.html'
                    ) + '">' + esc(_oc) + '</a>'
                    for _oc in other_celebs
                )
                shared_html = (
                    '\n      <div class="rl-shared">'
                    '<span class="rl-shared-label">👥 이 책을 읽은 다른 셀럽 '
                    + str(len(other_celebs)) + '명:</span> '
                    + chips
                    + ' <a class="rl-book-link" href="' + esc(make_book_url(b['title'])) + '">All Readers →</a>'
                    + '</div>'
                )

        # 책등 한 칸 — 예스24 책등이 있으면 그 이미지를, 없으면 색 책등을 쓴다.
        # 이미지를 색 책등 위에 덮어두고 못 불러오면 스스로 사라지게 해서,
        # 자바스크립트 없이도 자연스럽게 색 책등으로 떨어진다.
        # 색 책등은 표지에서 가장 많이 쓰인 색으로 칠한다(spine_color).
        _spine_url = spine_image_url(b['title'], b['coverUrl'])
        _sp_color, _sp_light = spine_color(b['title'], b['coverUrl'])
        _spine_inner = (
            '<span class="sp-t"><i>' + esc(spine_title(b['title'])) + '</i></span>'
            + ('<img class="sp-i" src="' + esc(_spine_url) + '" alt="" loading="lazy" '
               'referrerpolicy="no-referrer"' + SPINE_IMG_GUARD + '>'
               if _spine_url else '')
        )
        _spine_style = ('--c:' + _sp_color
                        + ';--w:' + str(spine_width(b['title'])) + 'px'
                        + ';--fs:' + str(spine_font_size(spine_title(b['title']))) + 'px')
        _sp_cls = ('sp' if _spine_url else 'sp no-img') + (' sp-light' if _sp_light else '')
        # 표지 보기와 마찬가지로 누르면 본 목록의 같은 책으로 내려간다
        spine_html += ('    <a class="' + _sp_cls + '" style="' + _spine_style + '" href="#b' + str(i+1)
                       + '" title="' + esc(b['title']) + '">' + _spine_inner + '</a>\n')
        cover_tiles.append(cover_tile(b['title'], b['coverUrl'], 'b' + str(i+1), _added, b['title'] + ' 표지'))
        taste_refs[b['title']] = ('b' + str(i+1), b['title'], b['coverUrl'])

        _card = (
            '    <li class="rl-item" id="b' + str(i+1) + '">\n'
            '      <span class="rl-num">' + str(i+1) + '</span>\n'
            '      ' + cover_html + '\n'
            '      <div class="rl-meta">\n'
            '        <div class="rl-title">' + title_html + '</div>\n'
            + (('        <div class="rl-byline">' + byline_html + '</div>\n') if byline_html else '')
            + (('        <p class="rl-blurb">' + esc(get_blurb(b['title'], 'ko')) + '</p>\n')
               if get_blurb(b['title'], 'ko') else '')
            + (('        <p class="rl-comment">' + esc(b['comment']) + '</p>\n') if b.get('comment') else '')
            + (('        ' + source_html + '\n') if source_html else '')
            + '        ' + heart_btn_html(book_heart_key(b['title']), '이 책에 하트', small=True) + '\n'
            + '      </div>'
            + shared_html
            + '\n    </li>\n'
        )
        book_cards_html += _card
        if _added:
            new_items.append((_added, new_tile(i + 1, b['title'], b['coverUrl'], b['title'] + ' 표지')))

    sname = short_name(name)  # 본문 반복용 짧은 이름

    # 인트로 단락 — 검색 결과·AI 답변이 그대로 가져다 쓸 수 있는 '답' 문장.
    # 권수·대표 책·출처 종류·업데이트 날짜가 셀럽마다 달라서 페이지마다 다른 문단이 된다.
    intro_p = celeb_answer_html(name, books, page_updated)
    if name in KO_GROUP_OF:
        _kg = KO_GROUP_OF[name]
        intro_p += (' <a href="' + esc(make_group_url(_kg)) + '">📚 ' + esc(_kg['ko'])
                    + ' 멤버들이 읽은 책 모아 보기 →</a>')

    # 작가 빈도 요약 (간단한 unique 콘텐츠)
    author_counts = {}
    for b in books:
        a = b['author'].strip()
        if a:
            author_counts[a] = author_counts.get(a, 0) + 1
    # 한 권뿐인 작가는 '자주 등장'이 아니다. 📊 취향 상자가 이미 작가를 꼽았으면 겹치니 생략
    top_authors = sorted(((a, c) for a, c in author_counts.items() if c >= 2),
                         key=lambda x: (-x[1], x[0]))[:3]
    if top_authors and not (TASTE.get(name) or {}).get('authors'):
        author_summary = (
            '읽은 책에 가장 자주 등장한 작가는 '
            + ', '.join(esc(a) + ' (' + str(c) + '권)' for a, c in top_authors)
            + ' 등이에요.'
        )
    else:
        author_summary = ''

    # 같은 책을 추천한 다른 셀럽 (자동 cross-link)
    related_celebs = {}  # other_name → [shared_book_titles]
    for b in books:
        t = b['title']
        for other in book_celebs.get(t, {}).get('celebs', []):
            if other == name:
                continue
            related_celebs.setdefault(other, []).append(t)
    # 공통 도서 수 내림차순, 동률이면 가나다순 — 최대 12명
    related_sorted = sorted(
        related_celebs.items(),
        key=lambda x: (-len(x[1]), x[0])
    )[:12]

    related_section = ''
    if related_sorted:
        chips = ''
        for other_name, shared_titles in related_sorted:
            other_url = BASE + 'share/' + quote(safe_filename(other_name), safe='') + '.html'
            shared_label = shared_titles[0] if len(shared_titles) == 1 \
                else f'{shared_titles[0]} 외 {len(shared_titles)-1}권'
            chips += (
                '      <a class="related-celeb" href="' + esc(other_url) + '" '
                'title="공통 도서: ' + esc(shared_label) + '">'
                + esc(other_name)
                + ' <span class="rc-count">' + str(len(shared_titles)) + '</span>'
                '</a>\n'
            )
        related_section = (
            '  <section class="related-celebs">\n'
            '    <h2>🤝 책 취향이 겹치는 셀럽</h2>\n'
            '    <p class="muted">같은 책을 읽은 다른 셀럽이에요. 숫자는 공통 도서 권수.</p>\n'
            '    <div class="related-celeb-list">\n'
            + chips +
            '    </div>\n'
            '  </section>\n'
            '\n'
        )

    # 이전/다음 셀럽 페이지네이션 (가나다순)
    idx = celeb_index[name]
    prev_name = sorted_celeb_names[idx - 1] if idx > 0 else None
    next_name = sorted_celeb_names[idx + 1] if idx < len(sorted_celeb_names) - 1 else None
    pager_links = []
    if prev_name:
        prev_url = BASE + 'share/' + quote(safe_filename(prev_name), safe='') + '.html'
        pager_links.append(
            '      <a class="pager-link pager-prev" href="' + esc(prev_url) + '" rel="prev">'
            '<span class="pager-arrow">←</span> '
            '<span class="pager-label">' + esc(prev_name) + '의 독서 기록</span></a>'
        )
    if next_name:
        next_url = BASE + 'share/' + quote(safe_filename(next_name), safe='') + '.html'
        pager_links.append(
            '      <a class="pager-link pager-next" href="' + esc(next_url) + '" rel="next">'
            '<span class="pager-label">' + esc(next_name) + '의 독서 기록</span> '
            '<span class="pager-arrow">→</span></a>'
        )
    pager_section = ''
    if pager_links:
        pager_section = (
            '  <nav class="celeb-pager" aria-label="셀럽 페이지 이동">\n'
            + '\n'.join(pager_links) + '\n'
            '  </nav>\n'
            '\n'
        )

    # 영문 페이지가 있으면 hreflang 링크 추가
    name_en = info.get('name_en')
    hreflang_block = ''
    if name_en:
        en_url = make_en_celeb_url(name_en)
        hreflang_block = (
            '  <link rel="alternate" hreflang="ko" href="' + esc(page_url) + '">\n'
            '  <link rel="alternate" hreflang="en" href="' + esc(en_url) + '">\n'
            '  <link rel="alternate" hreflang="x-default" href="' + esc(page_url) + '">\n'
        )

    page = (
        '<!DOCTYPE html>\n'
        '<html lang="ko">\n'
        '<head>\n' + GA_TAG +
        '  <meta charset="utf-8">\n'
        '  <meta name="viewport" content="width=device-width, initial-scale=1">\n'
        '  <title>' + page_title + '</title>\n'
        '  <meta name="description" content="' + desc_text + '">\n'
        '  <meta name="keywords" content="' + keyword_variants + '">\n'
        '  <meta name="robots" content="index, follow, max-image-preview:large, max-snippet:-1">\n'
        '  <meta name="theme-color" content="#ffffff">\n'
        '\n'
        '  <!-- Open Graph -->\n'
        '  <meta property="og:title" content="' + page_title + '">\n'
        '  <meta property="og:description" content="' + desc_text + '">\n'
        '  <meta property="og:image" content="' + esc(og_img) + '">\n'
        '  <meta property="og:image:width" content="' + str(og_w) + '">\n'
        '  <meta property="og:image:height" content="' + str(og_h) + '">\n'
        '  <meta property="og:image:alt" content="' + esc(name) + ' 읽은 책 추천 책 리스트">\n'
        '  <meta property="og:url" content="' + esc(page_url) + '">\n'
        '  <meta property="og:type" content="profile">\n'
        '  <meta property="og:site_name" content="최애의 독서">\n'
        '  <meta property="og:locale" content="ko_KR">\n'
        '\n'
        '  <!-- Twitter Card -->\n'
        '  <meta name="twitter:card" content="summary_large_image">\n'
        '  <meta name="twitter:title" content="' + page_title + '">\n'
        '  <meta name="twitter:description" content="' + desc_text + '">\n'
        '  <meta name="twitter:image" content="' + esc(og_img) + '">\n'
        '  <meta name="twitter:image:alt" content="' + esc(name) + ' 읽은 책 추천 책 리스트">\n'
        '\n'
        '  <link rel="canonical" href="' + esc(page_url) + '">\n'
        + hreflang_block +
        '  <link rel="icon" href="' + BASE + 'favicon.svg" type="image/svg+xml">\n'
        '  <link rel="icon" href="' + BASE + 'favicon.png" type="image/png" sizes="192x192">\n'
        '  <link rel="apple-touch-icon" href="' + BASE + 'favicon.png">\n'
        '  <link rel="alternate" type="application/rss+xml" title="최애의 독서 RSS" href="' + BASE + 'feed.xml">\n'
        '\n'
        + image_preconnect(book_cards_html, spine_html, img) +
        '\n'
        '  <script type="application/ld+json">\n'
        '  ' + json.dumps(json_ld, ensure_ascii=False, indent=2) + '\n'
        '  </script>\n'
        '  <script type="application/ld+json">\n'
        '  ' + json.dumps(breadcrumb_ld, ensure_ascii=False, indent=2) + '\n'
        '  </script>\n'
        '  <script type="application/ld+json">\n'
        '  ' + json.dumps(itemlist_ld, ensure_ascii=False, indent=2) + '\n'
        '  </script>\n'
        '\n'
        # 책등 제목에 쓰는 바탕체. font-display:swap이라 글자는 바로 보이고
        # 실제로 쓰는 굵기 한 벌만 받는다.
        '  <link rel="stylesheet" href="' + BASE + 'assets/fonts/kopubworld.css">\n'
        '  <style>\n'
        '    body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; max-width: 860px; margin: 0 auto; padding: 20px; color: #222; line-height: 1.6; background: #fcfaf5; }\n'
        + LANG_TOGGLE_CSS
        + COPY_BTN_CSS +
        '    .lang-btn { padding: 6px 12px; border: 2px solid #000; background: #fff; box-shadow: 2px 2px 0 0 #000; font-size: 12px; font-weight: 700; text-decoration: none; color: #000; transition: transform .1s, box-shadow .1s; }\n'
        '    .lang-btn:hover { transform: translate(-1px,-1px); box-shadow: 3px 3px 0 0 #000; background: #fde047; text-decoration: none; }\n'
        '    .lang-btn.active { background: #000; color: #fff; }\n'
        '    nav { margin: 50px 0 16px; font-size: 13px; }\n'
        '    .celeb-header { display: flex; align-items: center; gap: 20px; margin-bottom: 16px; flex-wrap: wrap; }\n'
        '    .celeb-photo-wrap { position: relative; flex-shrink: 0; }\n'
        '    .celeb-img { width: 120px; height: 150px; border-radius: 12px; object-fit: cover; object-position: 50% 20%; display: block; border: 2px solid #000; box-shadow: 3px 3px 0 0 #000; background: #f4f4f0; }\n'
        '    @media (min-width: 641px) { .celeb-img { width: 176px; height: 220px; } }\n'
        '    .img-credit { position: absolute; bottom: 0; right: 0; font-size: 10px; line-height: 1; padding: 2px 4px; background: rgba(255,255,255,0.85); border: 1px solid #ccc; border-radius: 999px; text-decoration: none; color: #555; opacity: 0.55; transition: opacity .15s; }\n'
        '    .img-credit:hover { opacity: 1; }\n'
        '    h1 { font-size: 26px; margin: 0 0 8px; font-weight: 900; }\n'
        '    h2 { font-size: 19px; margin: 32px 0 12px; padding-bottom: 4px; border-bottom: 2px solid #000; font-weight: 800; }\n'
        '    .intro { background: #fff; border: 2px solid #000; box-shadow: 4px 4px 0 0 #000; padding: 14px 16px; margin: 16px 0 24px; font-size: 15px; }\n'
        '    .intro .updated { display: block; margin-top: 6px; font-size: 12px; color: #666; }\n'
        '    table { width: 100%; border-collapse: collapse; font-size: 14px; background: #fff; border: 2px solid #000; }\n'
        '    th, td { border: 1px solid #000; padding: 8px 10px; text-align: left; vertical-align: middle; }\n'
        '    th { background: #fde047; font-size: 13px; font-weight: 800; }\n'
        '    td.src a { font-size: 12px; }\n'
        '    a { color: #2563eb; text-decoration: none; }\n'
        '    a:hover { text-decoration: underline; }\n'
        '    .related { margin-top: 24px; padding: 14px 16px; background: #fff8e7; border: 2px solid #000; box-shadow: 4px 4px 0 0 #000; font-size: 14px; }\n'
        '    .muted { color: #666; font-size: 13px; margin: 4px 0 12px; }\n'
        '    .book-cards { list-style: none; padding: 0; margin: 0; display: grid; grid-template-columns: repeat(auto-fill, minmax(200px, 1fr)); gap: 10px; }\n'
        '    .book-card-link { display: flex; gap: 10px; padding: 8px; background: #fff; border: 2px solid #000; box-shadow: 2px 2px 0 0 #000; text-decoration: none; color: #000; transition: transform .1s, box-shadow .1s; }\n'
        '    .book-card-link:hover { transform: translate(-1px,-1px); box-shadow: 4px 4px 0 0 #000; background: #fde047; text-decoration: none; }\n'
        '    .no-cover { width: 80px; height: 115px; background: #f4f4f0; border: 1px solid #ccc; display: flex; align-items: center; justify-content: center; font-size: 32px; flex-shrink: 0; }\n'
        '    .bc-meta { min-width: 0; flex: 1; }\n'
        '    .bc-title { font-weight: 700; font-size: 13px; line-height: 1.3; margin-bottom: 4px; }\n'
        '    .bc-author { font-size: 12px; color: #555; margin-bottom: 6px; }\n'
        '    .bc-badge { display: inline-block; font-size: 11px; background: #fde047; border: 1px solid #000; padding: 1px 6px; font-weight: 700; }\n'
        '    .celeb-bio { margin: 4px 0 8px; padding: 6px 10px; background: #fff8e7; border-left: 4px solid #000; font-size: 14px; line-height: 1.45; color: #222; }\n'
        + TASTE_CSS
        + SHELF_CSS +
        '    .reading-list { list-style: none; padding: 0; margin: 0; display: flex; flex-direction: column; gap: 14px; counter-reset: rl; }\n'
        '    .rl-item { position: relative; background: #fff; border: 2px solid #000; box-shadow: 4px 4px 0 0 #000; padding: 14px 14px 14px 52px; transition: transform .12s, box-shadow .12s; }\n'
        '    .rl-item:hover { transform: translate(-1px,-1px); box-shadow: 6px 6px 0 0 #000; }\n'
        '    .rl-num { position: absolute; left: -2px; top: -2px; width: 38px; height: 30px; display: flex; align-items: center; justify-content: center; background: #fde047; border: 2px solid #000; font-weight: 900; font-size: 14px; font-family: "Space Grotesk", sans-serif; }\n'
        '    .rl-item .rl-cover, .rl-item > .rl-cover { float: left; margin-right: 14px; width: 74px; height: 105px; display: block; flex-shrink: 0; border: 1.5px solid #000; box-shadow: 2px 2px 0 0 #000; background: #f4f4f0; overflow: hidden; }\n'
        '    .rl-cover img { width: 100%; height: 100%; object-fit: cover; display: block; }\n'
        + NEW_BADGE_CSS +
        '    .rl-no-cover { width: 100%; height: 100%; display: flex; align-items: center; justify-content: center; font-size: 32px; }\n'
        '    .rl-meta { overflow: hidden; min-height: 105px; }\n'
        '    .rl-title { font-weight: 800; font-size: 16px; line-height: 1.3; margin-bottom: 4px; }\n'
        '    .rl-title a { color: #000; }\n'
        '    .rl-title a:hover { color: #2563eb; }\n'
        '    .rl-byline { font-size: 13px; color: #555; margin-bottom: 8px; line-height: 1.4; }\n'
        '    .rl-blurb { font-size: 13px; color: #444; margin: 0 0 8px; line-height: 1.55; }\n'
        '    .rl-bookpage { background: #fff8e7; font-weight: 700; }\n'
        '    .rl-comment { font-size: 13px; line-height: 1.55; color: #222; background: #FFF7C2; border: 1.5px solid #000; padding: 6px 9px; margin: 0 0 8px; word-break: keep-all; }\n'
        '    .rl-source { display: inline-block; font-size: 12px; padding: 3px 8px; background: #fff; border: 1.5px solid #000; box-shadow: 1px 1px 0 0 #000; text-decoration: none; color: #000; transition: transform .1s, box-shadow .1s, background .1s; }\n'
        '    .rl-source-text { display: inline-block; font-size: 12px; color: #555; margin-left: 4px; }\n'
        '    .special-thanks { margin: 16px 0 24px; padding: 12px 18px; background: #fff7c2; border: 2px solid #000; box-shadow: 4px 4px 0 0 #000; }\n'
        '    .special-thanks > summary { list-style: none; }\n'
        '    .st-h { display: flex; align-items: center; gap: 8px; margin: 0; font-size: 20px; font-weight: 700; cursor: pointer; }\n'
        '    .st-h::-webkit-details-marker { display: none; }\n'
        '    .special-thanks[open] .st-h { margin-bottom: 4px; }\n'
        '    .st-n { font-size: 13px; font-weight: 700; padding: 1px 8px; background: #fff; border: 1.5px solid #000; }\n'
        '    .st-more { margin-left: auto; font-size: 13px; font-weight: 400; text-decoration: underline; }\n'
        '    .st-more::after { content: attr(data-show) " ▾"; }\n'
        '    .special-thanks[open] .st-more::after { content: attr(data-hide) " ▴"; }\n'
        '    .st-sub { margin: 0 0 12px; font-size: 14px; color: #555; }\n'
        '    .st-list { list-style: none; margin: 0; padding: 0; display: flex; flex-wrap: wrap; gap: 8px; }\n'
        '    .st-chip { display: flex; flex-direction: column; gap: 2px; padding: 8px 14px; background: #fff; border: 1.5px solid #000; text-decoration: none; color: #000; }\n'
        '    .st-chip:hover { background: #a7f3d0; text-decoration: none; }\n'
        '    .st-name { font-size: 16px; font-weight: 700; }\n'
        '    .st-meta { font-size: 12px; color: #555; }\n'
        '    .st-note { margin: 10px 0 0; font-size: 12px; color: #666; }\n'
        '    .rl-book-link { font-size: 12px; font-weight: 700; }\n'
        '    .rl-source:hover { transform: translate(-1px,-1px); box-shadow: 2px 2px 0 0 #000; background: #a7f3d0; text-decoration: none; }\n'
        '    .rl-shared { clear: both; margin-top: 12px; padding-top: 10px; border-top: 1.5px dashed #ccc; display: flex; flex-wrap: wrap; gap: 6px; align-items: center; }\n'
        '    .rl-shared-label { font-size: 12px; color: #666; font-weight: 700; }\n'
        '    .rl-celeb-chip { display: inline-block; padding: 3px 9px; background: #fff8e7; border: 1.5px solid #000; box-shadow: 1px 1px 0 0 #000; font-size: 12px; font-weight: 700; text-decoration: none; color: #000; transition: transform .1s, box-shadow .1s, background .1s; }\n'
        '    .rl-celeb-chip:hover { transform: translate(-1px,-1px); box-shadow: 2px 2px 0 0 #000; background: #fde047; text-decoration: none; }\n'
        '    @media (max-width: 480px) { .rl-item { padding: 14px 12px 14px 46px; } .rl-num { width: 32px; height: 26px; font-size: 12px; } .rl-item .rl-cover, .rl-item > .rl-cover { width: 60px; height: 88px; margin-right: 10px; } .rl-meta { min-height: 88px; } .rl-title { font-size: 15px; } }\n'
        '    .related-celebs { margin: 24px 0; }\n'
        '    .related-celeb-list { display: flex; flex-wrap: wrap; gap: 8px; }\n'
        '    .related-celeb { display: inline-flex; align-items: center; gap: 6px; padding: 6px 12px; background: #fff; border: 2px solid #000; box-shadow: 2px 2px 0 0 #000; font-size: 13px; font-weight: 700; text-decoration: none; color: #000; transition: transform .1s, box-shadow .1s; }\n'
        '    .related-celeb:hover { transform: translate(-1px,-1px); box-shadow: 3px 3px 0 0 #000; background: #a7f3d0; text-decoration: none; }\n'
        '    .rc-count { display: inline-block; min-width: 18px; padding: 0 5px; background: #fde047; border: 1px solid #000; border-radius: 10px; font-size: 11px; text-align: center; line-height: 16px; }\n'
        '    .celeb-pager { margin: 32px 0 16px; display: flex; justify-content: space-between; gap: 12px; flex-wrap: wrap; }\n'
        '    .pager-link { flex: 1 1 220px; padding: 10px 14px; background: #fff; border: 2px solid #000; box-shadow: 3px 3px 0 0 #000; font-size: 13px; font-weight: 700; color: #000; text-decoration: none; display: inline-flex; align-items: center; gap: 8px; transition: transform .1s, box-shadow .1s; }\n'
        '    .pager-link:hover { transform: translate(-1px,-1px); box-shadow: 5px 5px 0 0 #000; background: #fde047; text-decoration: none; }\n'
        '    .pager-next { justify-content: flex-end; }\n'
        '    .pager-arrow { font-size: 18px; font-weight: 900; }\n'
        '    .together-cta { margin: 28px 0; padding: 18px 16px; background: #fbcfe8; border: 3px solid #000; box-shadow: 4px 4px 0 0 #000; }\n'
        '    .together-cta strong { display: block; font-size: 16px; margin-bottom: 6px; }\n'
        '    .together-cta p { margin: 0 0 12px; font-size: 13px; color: #333; }\n'
        '    .together-btn { display: inline-block; padding: 9px 16px; background: #fde047; border: 2px solid #000; box-shadow: 3px 3px 0 0 #000; font-size: 13px; font-weight: 700; color: #000; text-decoration: none; transition: transform .1s, box-shadow .1s; }\n'
        '    .together-btn:hover { transform: translate(-1px,-1px); box-shadow: 5px 5px 0 0 #000; background: #fff; text-decoration: none; }\n'
        '    footer { margin-top: 48px; padding-top: 16px; border-top: 2px solid #000; font-size: 13px; color: #666; }\n'
        '  </style>\n'
        '</head>\n'
        '<body>\n'
        '\n'
        '  <header class="celeb-header">\n'
        '    <div class="celeb-photo-wrap">\n'
        '      <img class="celeb-img" src="' + esc(img) + '" alt="' + esc(name) + ' 프로필 사진" width="176" height="220">\n'
        + (('      <a class="img-credit" href="' + esc(img) + '" target="_blank" rel="nofollow noopener noreferrer" title="이미지 출처">📷</a>\n')
           if img and img.startswith('http') else '')
        + '    </div>\n'
        '    <div>\n'
        '      <h1>' + h1_text + '</h1>\n'
        + (('      <p class="celeb-bio">' + esc(get_bio(name, 'ko')) + '</p>\n')
           if get_bio(name, 'ko') else '')
        + '      <p style="margin:0;color:#666;font-size:14px">총 <strong>' + str(n_books) + '권</strong>의 도서</p>\n'
        '      <p class="heart-row">' + heart_btn_html(celeb_heart_key(name), sname + '에게 하트')
        + copy_btn_html(make_celeb_short_url(name))
        + bookstore_link_html(name, '📚 ' + sname + '의 책장 보기 →') + '</p>\n'
        '    </div>\n'
        '  </header>\n'
        '\n'
        '  <section class="intro">\n'
        '    <p style="margin:0">' + intro_p + '</p>\n'
        '  </section>\n'
        + special_thanks_html(books, sname, 'ko') +
        '\n'
        '  <section id="shelf-sec">\n'
        '    <div class="shelf-head">\n'
        '      <h2>📚 ' + esc(sname) + '의 독서 리스트 (' + str(n_books) + '권)</h2>\n'
        '      <div class="shelf-tabs">\n'
        + shelf_view_tabs('📚 책등', '🖼 표지') +
        '        <button type="button" class="sh-cap" id="shelf-cap" title="표지(또는 책등)를 전부 그림으로 내려받아요">⤓ 표지 저장</button>\n'
        '        <button type="button" class="sh-cap" id="shelf-cap-clear" title="배경 없이 투명한 PNG로 내려받아요">⤓ 투명 배경</button>\n'
        '        <button type="button" class="sh-cap" id="shelf-cap-list" title="독서 리스트를 그림으로 내려받아요">⤓ 리스트 저장</button>\n'
        '      </div>\n'
        '    </div>\n'
        + new_block(new_items)
        + (('    <p class="muted">' + str(shared_count) + '권은 다른 셀럽도 읽은 책이에요. 아래 목록에서 이 책을 읽은 셀럽 이름을 볼 수 있어요.</p>\n')
           if shared_count else '')
        + '    <div id="shelf-area" class="show-covers' + covers_collapsed_class(len(cover_tiles)) + '">\n'
        '    <div class="shelf" id="shelf">\n'
        + spine_html +
        '    </div>\n'
        '    <div class="covers" id="covers">\n'
        + cover_shelf_html(cover_tiles) +
        '    </div>\n'
        + covers_more_html(len(cover_tiles), 'ko')
        + taste_html(name, 'ko', refs=taste_refs) +
        '    <ol class="reading-list" id="rlist">\n'
        + book_cards_html +
        '    </ol>\n'
        '    </div>\n'
        '  </section>\n'
        + SHELF_VIEW_JS
        + shelf_capture_js('저장 중…', '책장_' + safe_filename(sname) + '.png',
                           '이미지를 만들지 못했어요. 잠시 뒤 다시 눌러 주세요.',
                           sname + '의 독서 리스트 ' + str(n_books) + '권')
        +
        '\n'
        + (('  <section>\n'
            '    <h2>📝 ' + esc(sname) + '의 책 취향</h2>\n'
            '    <p>' + author_summary + '</p>\n'
            '  </section>\n'
            '\n') if author_summary else '')
        + related_section
        + '  <aside class="together-cta">\n'
        '    <strong>📸 ' + esc(sname) + '(이)가 읽은 책으로 카드 만들기</strong>\n'
        '    <p>' + esc(sname) + ' 사진을 배경으로, 읽은 책 표지를 붙여 인스타그램용 '
        '‘함께 읽기’ 카드를 만들 수 있어요.</p>\n'
        '    <a class="together-btn" href="' + BASE + 'together/?celeb='
        + quote(name, safe='') + '">함께 읽기 카드 만들기 →</a>\n'
        '  </aside>\n'
        '\n'
        + '  <aside class="related">\n'
        '    <strong>다른 셀럽들의 인생책</strong>이 궁금하다면? '
        '<a href="' + BASE + '">최애의 독서 홈</a>에서 ' + str(len(celebs))
        + '명의 셀럽·아이돌·배우가 읽은 책을 확인해 보세요.\n'
        '  </aside>\n'
        '\n'
        + pager_section
        + '  <footer>\n'
        '    <p>이 페이지의 독서 기록은 유튜브·인터뷰·SNS 등 공개된 출처를 기반으로 정리됐어요.</p>\n'
        '  </footer>\n'
        '\n'
        + NEW_BADGE_JS
        + COPY_BTN_JS + HEART_JS +
        '</body>\n'
        '</html>'
    )

    write_if_changed('share/' + fn + '.html',
                     _v2_detail(page, 'ko', make_en_celeb_url(name_en) if name_en else ''))

print(f"✅ share 페이지 생성: {len(celebs)}개")

# ── 5. 책 역방향 페이지 (share/book/*.html) ──────────────────────────
# book_celebs는 섹션 4 시작 부분에서 사전 계산됨 (share 페이지 내부링크 위해)

book_pages = []
ko_book_indexed = set()   # 색인 대상(코멘트 있음) — sitemap에만 싣는다

# 책 페이지 공용 스타일 — 셀럽별 코멘트 인용과 출처
BOOK_NOTE_CSS = (
    '    .intro { margin: 8px 0 0; }\n'
    '    .blurb { margin: 0 0 14px; padding: 10px 14px; background: #fff; border: 2px solid #000; box-shadow: 3px 3px 0 0 #000; font-size: 15px; line-height: 1.7; font-weight: 600; }\n'
    '    ul.notes { line-height: 1.7; }\n'
    '    ul.notes li { margin: 0 0 12px; }\n'
    '    ul.notes blockquote { margin: 4px 0 0; padding: 6px 12px; border-left: 3px solid #000; background: #fff; color: #333; font-size: 14px; }\n'
    '    .src { font-size: 12px; color: #666; }\n'
    '    .by { color: #888; font-size: 13px; }\n'
)

for title, binfo in book_celebs.items():
    if len(binfo['celebs']) < 2:
        continue

    fn       = safe_book_filename(title)
    page_url = make_book_url(title)
    celeb_count = len(binfo['celebs'])

    celeb_names_str = ', '.join(esc(c) for c in sorted(binfo['celebs']))

    indexable = book_indexable(title, 'ko')
    title_ja = original_title_ja(title, binfo['author'])
    title_disp = esc(title) + ((' (' + esc(title_ja) + ')') if title_ja else '')
    notes = book_notes(title)
    celeb_rows = '\n'.join(
        '    <li><a href="../' + quote(safe_filename(c), safe='') + '.html">' + esc(c) + '</a>'
        + (' <a class="src" href="' + esc(src) + '" rel="nofollow noopener noreferrer" target="_blank">출처</a>'
           if src else '')
        + (('\n      <blockquote>' + esc(cm) + '</blockquote>') if cm else '')
        + '</li>'
        for c, cm, _cm_en, src in notes
    )
    n_comments = sum(1 for n in notes if n[1])
    intro_html = (
        '  <p class="intro">' + esc(title)
        + ((' (' + esc(binfo['author'].strip()) + ')') if binfo['author'].strip() else '')
        + '은(는) ' + celeb_names_str + ' 등 ' + str(celeb_count) + '명의 셀럽이 읽거나 추천한 책이에요.'
        + ((' 아래에 셀럽별로 이 책을 언급한 맥락과 출처 ' + str(n_comments) + '건을 모았어요.')
           if n_comments else ' 셀럽 이름을 누르면 그 사람의 전체 독서 목록을 볼 수 있어요.')
        + '</p>\n'
    )

    def _book_links(ts):
        return '\n'.join(
            '    <li><a href="' + quote(safe_book_filename(t), safe='') + '.html">' + esc(t) + '</a>'
            + ((' <span class="by">' + esc(book_celebs[t]['author'].strip()) + '</span>')
               if book_celebs[t]['author'].strip() else '')
            + ' <span class="by">· ' + str(len(book_celebs[t]['celebs'])) + '명</span></li>'
            for t in ts)
    _same = same_author_books(title, books_with_pages)
    _rel_g, _rel = related_books(title, books_with_pages)
    more_html = ''
    if _same:
        more_html += ('  <h2>같은 저자의 다른 책</h2>\n  <ul>\n' + _book_links(_same) + '\n  </ul>\n')
    if _rel:
        more_html += ('  <h2>' + esc(_rel_g[0]) + ' 분야에서 많이 읽힌 책</h2>\n  <ul>\n' + _book_links(_rel) + '\n  </ul>\n')

    cover_html = ''
    if binfo['coverUrl'] and binfo['coverUrl'].startswith('http'):
        cover_html = (
            '  <img src="' + esc(binfo['coverUrl']) + '" alt="' + esc(title) + ' 표지"'
            ' width="200" height="280" loading="lazy" style="object-fit:cover; margin:16px 0">\n'
        )

    desc_text = esc(title) + '을(를) ' + str(celeb_count) + '명의 셀럽이 읽었습니다: ' + celeb_names_str

    book_breadcrumb_ld = {
        '@context': 'https://schema.org',
        '@type': 'BreadcrumbList',
        'itemListElement': [
            {
                '@type': 'ListItem',
                'position': 1,
                'name': '홈',
                'item': BASE
            },
            {
                '@type': 'ListItem',
                'position': 2,
                'name': title,
                'item': page_url
            }
        ]
    }

    json_ld = {
        '@context': 'https://schema.org',
        '@type': 'Book',
        'name': title,
        'url': page_url,
        'description': ((get_blurb(title, 'ko') + ' ') if get_blurb(title, 'ko') else '') + str(celeb_count) + '명의 셀럽이 읽은 책',
    }
    if title_ja:
        json_ld['alternateName'] = title_ja
    if binfo['author'] and binfo['author'].strip():
        json_ld['author'] = author_ld(binfo['author'])
    if binfo['publisher'] and binfo['publisher'].strip():
        json_ld['publisher'] = {'@type': 'Organization', 'name': binfo['publisher'].strip()}
    if binfo['coverUrl'] and binfo['coverUrl'].startswith('http'):
        json_ld['image'] = binfo['coverUrl']

    # 영문 책 페이지가 있으면 hreflang 추가 (양쪽 다 색인 대상일 때만)
    title_en = book_title_en.get(title)
    book_hreflang = ''
    if title_en and indexable and book_indexable(title, 'en'):
        en_book_url = make_en_book_url(title_en)
        book_hreflang = (
            '  <link rel="alternate" hreflang="ko" href="' + esc(page_url) + '">\n'
            '  <link rel="alternate" hreflang="en" href="' + esc(en_book_url) + '">\n'
            '  <link rel="alternate" hreflang="x-default" href="' + esc(page_url) + '">\n'
        )

    page = (
        '<!DOCTYPE html>\n'
        '<html lang="ko">\n'
        '<head>\n' + GA_TAG +
        '  <meta charset="utf-8">\n'
        '  <meta name="viewport" content="width=device-width, initial-scale=1">\n'
        '  <title>' + title_disp + ' - ' + str(celeb_count) + '명의 셀럽이 읽은 책 | 최애의 독서</title>\n'
        '  <meta name="description" content="' + desc_text + '">\n'
        '  <meta name="keywords" content="' + esc(title) + ((', ' + esc(title_ja)) if title_ja else '') + ', ' + esc(binfo['author']) + ', 셀럽독서, 책추천, 최애의 독서">\n'
        + ('  <meta name="robots" content="index, follow, max-image-preview:large, max-snippet:-1">\n'
           if indexable else '  <meta name="robots" content="noindex, follow">\n') +
        '  <meta name="theme-color" content="#ffffff">\n'
        '\n'
        '  <meta property="og:title" content="' + esc(title) + ' | ' + str(celeb_count) + '명의 셀럽이 읽은 책">\n'
        '  <meta property="og:description" content="' + celeb_names_str + ' 등 ' + str(celeb_count) + '명이 읽은 책">\n'
        '  <meta property="og:url" content="' + esc(page_url) + '">\n'
        '  <meta property="og:type" content="book">\n'
        '  <meta property="og:site_name" content="최애의 독서">\n'
        '  <meta property="og:locale" content="ko_KR">\n'
        + ('  <meta property="og:image" content="' + esc(binfo['coverUrl']) + '">\n'
           '  <meta property="og:image:alt" content="' + esc(title) + ' 표지">\n'
           if binfo['coverUrl'] and binfo['coverUrl'].startswith('http')
           else '  <meta property="og:image" content="' + OG_SITE + '">\n')
        + '  <meta name="twitter:card" content="summary">\n'
        '  <meta name="twitter:title" content="' + esc(title) + ' | ' + str(celeb_count) + '명의 셀럽이 읽은 책">\n'
        '  <meta name="twitter:description" content="' + celeb_names_str + ' 등 ' + str(celeb_count) + '명이 읽은 책">\n'
        + ('  <meta name="twitter:image" content="' + esc(binfo['coverUrl']) + '">\n'
           if binfo['coverUrl'] and binfo['coverUrl'].startswith('http')
           else '  <meta name="twitter:image" content="' + OG_SITE + '">\n')
        + '  <link rel="canonical" href="' + esc(page_url) + '">\n'
        + book_hreflang +
        '  <link rel="icon" href="' + BASE + 'favicon.svg" type="image/svg+xml">\n'
        '  <link rel="icon" href="' + BASE + 'favicon.png" type="image/png" sizes="192x192">\n'
        '  <link rel="apple-touch-icon" href="' + BASE + 'favicon.png">\n'
        '  <link rel="alternate" type="application/rss+xml" title="최애의 독서 RSS" href="' + BASE + 'feed.xml">\n'
        '\n'
        + image_preconnect(cover_html) +
        '\n'
        '  <script type="application/ld+json">\n'
        '  ' + json.dumps(json_ld, ensure_ascii=False, indent=2) + '\n'
        '  </script>\n'
        '  <script type="application/ld+json">\n'
        '  ' + json.dumps(book_breadcrumb_ld, ensure_ascii=False, indent=2) + '\n'
        '  </script>\n'
        '\n'
        '  <style>\n'
        '    body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; max-width: 800px; margin: 0 auto; padding: 20px; color: #222; background: #fcfaf5; line-height: 1.6; }\n'
        + LANG_TOGGLE_CSS
        + COPY_BTN_CSS +
        '    .lang-btn { padding: 6px 12px; border: 2px solid #000; background: #fff; box-shadow: 2px 2px 0 0 #000; font-size: 12px; font-weight: 700; text-decoration: none; color: #000; transition: transform .1s, box-shadow .1s; }\n'
        '    .lang-btn:hover { transform: translate(-1px,-1px); box-shadow: 3px 3px 0 0 #000; background: #fde047; text-decoration: none; }\n'
        '    .lang-btn.active { background: #000; color: #fff; }\n'
        '    nav { margin: 50px 0 16px; font-size: 13px; }\n'
        '    h1 { font-size: 28px; margin: 0 0 6px; font-weight: 900; }\n'
        '    h2 { font-size: 19px; margin: 32px 0 12px; padding-bottom: 4px; border-bottom: 2px solid #000; font-weight: 800; }\n'
        '    ul { line-height: 2; padding-left: 22px; }\n'
        + BOOK_NOTE_CSS +
        '    a { color: #2563eb; text-decoration: none; }\n'
        '    a:hover { text-decoration: underline; }\n'
        '  </style>\n'
        '</head>\n'
        '<body>\n'
        '  <h1>' + esc(title) + ((' <span lang="ja" style="font-size:.6em; font-weight:700; color:#666">(' + esc(title_ja) + ')</span>') if title_ja else '') + '</h1>\n'
        '  <p>' + author_html(binfo['author']) + ((' · ' + esc(binfo['publisher'])) if binfo['publisher'] else '') + '</p>\n'
        '  <p class="heart-row">' + heart_btn_html(book_heart_key(title), '이 책에 하트')
        + copy_btn_html(make_book_short_url(title)) + '</p>\n'
        + cover_html
        + (('  <p class="blurb">' + esc(get_blurb(title, 'ko')) + '</p>\n') if get_blurb(title, 'ko') else '')
        + intro_html +
        '  <h2>이 책을 읽은 셀럽 (' + str(celeb_count) + '명)</h2>\n'
        '  <ul class="notes">\n' + celeb_rows + '\n  </ul>\n'
        + more_html +
        '\n'
        '  <p><a href="' + BASE + '">최애의 독서 홈으로 →</a></p>\n'
        '\n'
        + COPY_BTN_JS + HEART_JS +
        '</body>\n'
        '</html>'
    )

    write_if_changed('share/book/' + fn + '.html',
                     _v2_detail(page, 'ko', make_en_book_url(title_en) if title_en else ''))
    book_pages.append((fn, title))
    if indexable:
        ko_book_indexed.add(title)

print(f"✅ 책 역방향 페이지 생성: {len(book_pages)}개 (색인 대상 {len(ko_book_indexed)}개, 나머지 noindex)")

# ── 4.5. /group/*.html — 그룹별 모아보기 (한국어) ─────────────────────
# "세븐틴 멤버 책", "에스파가 읽은 책"처럼 그룹 이름으로 찾는 사람을 위한 페이지.

os.makedirs('group', exist_ok=True)
ko_group_pages = []   # [(slug, 그룹명)]
for _g in sorted(ko_groups.values(), key=lambda g: g['ko']):
    members = sorted(_g['members'], key=lambda n: n.lower())
    gurl = make_group_url(_g)
    style, fg = group_box_style(_g['en'])
    gc = group_color(_g['en'])

    gbooks = {}
    for _n in members:
        for b in celebs[_n]['books']:
            t = b['title'].strip()
            hit = gbooks.setdefault(t, {'readers': [], 'author': b['author'], 'cover': b.get('coverUrl', ''), 'link': b.get('link', '')})
            if _n not in hit['readers']:
                hit['readers'].append(_n)
            if not hit['cover'] and b.get('coverUrl'):
                hit['cover'] = b['coverUrl']
            if 'yes24.com/product' not in hit['link'] and 'yes24.com/product' in (b.get('link') or ''):
                hit['link'] = b['link']
    ranked = sorted(gbooks.items(), key=lambda kv: (-len(kv[1]['readers']), title_sort_key(kv[0])))
    shared = [x for x in ranked if len(x[1]['readers']) >= 2]

    def _short(n):
        return _GROUP_SUFFIX_RE.sub('', n).strip() or n

    # 멤버 선택 칩 (전체 + 멤버별). 눌러서 그 멤버가 읽은 책만 걸러 본다.
    member_cards = (
        '    <li><button type="button" class="gm on" data-m="" aria-pressed="true">\n'
        '      <span class="gm-all">전체</span>\n'
        '      <span class="gm-n">전체 보기</span>\n'
        '      <span class="gm-c">' + str(len(gbooks)) + '권</span>\n'
        '    </button></li>\n'
    )
    for _i, _n in enumerate(members):
        img = celebs[_n]['img']
        member_cards += (
            '    <li><button type="button" class="gm" data-m="' + str(_i) + '" data-name="' + esc(_short(_n))
            + '" data-url="' + esc(make_celeb_url(_n)) + '" aria-pressed="false">\n'
            + (('      <img src="' + esc(img) + '" alt="' + esc(_n) + ' 사진" loading="lazy" referrerpolicy="no-referrer">\n')
               if img.startswith('http') else '      <span class="gm-all">' + esc(_short(_n)[:1]) + '</span>\n')
            + '      <span class="gm-n">' + esc(_short(_n)) + '</span>\n'
            '      <span class="gm-c">' + str(len(celebs[_n]['books'])) + '권</span>\n'
            '    </button></li>\n'
        )

    # 책 표지 격자. 표지 위주로 보여주고, 읽은 멤버는 data-r(멤버 번호)로 달아 둔다.
    member_idx = {n: i for i, n in enumerate(members)}
    book_rows = ''
    for t, info in ranked:
        who = ''.join('<a href="' + esc(make_celeb_url(r)) + '">' + esc(_short(r)) + '</a>'
                      for r in info['readers'])
        cover = info['cover'] if (info['cover'] or '').startswith('http') else ''
        book_href = yes24_book_url(t, info['link'], info['cover'])
        # 표지·제목은 예스24 책 정보로 보낸다
        cover_html = (('<img src="' + esc(cover) + '" alt="' + esc(t) + ' 표지" loading="lazy" referrerpolicy="no-referrer">')
                      if cover else '<span class="gb-no">' + esc(t) + '</span>')
        more = (('      <a class="gb-l" href="' + esc(make_book_url(t)) + '">읽은 사람 모두 보기</a>\n')
                if t in books_with_pages else '')
        book_rows += (
            '    <li class="gb" data-r=" ' + ' '.join(str(member_idx[r]) for r in info['readers']) + ' ">\n'
            '      <a class="gb-c" href="' + esc(book_href) + '" rel="nofollow noopener noreferrer" target="_blank" title="'
            + esc(t) + '">' + cover_html + '</a>\n'
            '      <a class="gb-t" href="' + esc(book_href) + '" rel="nofollow noopener noreferrer" target="_blank">' + esc(t) + '</a>\n'
            + (('      <span class="gb-a">' + esc(info['author']) + '</span>\n') if info['author'] else '')
            + (('      <span class="gb-b">' + esc(get_blurb(t, 'ko')) + '</span>\n') if get_blurb(t, 'ko') else '')
            + '      <span class="gb-w">' + who + '</span>\n'
            + more +
            '    </li>\n'
        )

    name = _g['ko']
    n_members, n_books = len(members), len(gbooks)
    picks = [t for t, _ in ranked[:3]]
    # 서치콘솔에서 '코르티스 책', '에스파 책 추천'처럼 그룹명 + 책 검색이 실제로 들어와
    # 제목 앞에 같은 표현을 둔다.
    g_title = name + ' 책 추천 · 멤버들이 읽은 책 ' + str(n_books) + '권'
    g_desc = (name + ' 책 추천 한눈에 — 멤버 ' + str(n_members) + '명이 읽고 추천한 책 ' + str(n_books) + '권'
              + ((': ' + ', '.join(picks)) if picks else '')
              + '. 멤버별 독서 기록과 출처를 한곳에 모았어요.')
    g_ld = clean_none({
        '@context': 'https://schema.org',
        '@type': 'CollectionPage',
        'name': g_title,
        'url': gurl,
        'inLanguage': 'ko',
        'description': g_desc,
        'about': {'@type': 'MusicGroup', 'name': name, 'alternateName': _g['en'] or None},
        'isPartOf': {'@type': 'WebSite', 'name': '최애의 독서', 'url': BASE},
        'hasPart': {
            '@type': 'ItemList',
            'name': name + ' 멤버',
            'numberOfItems': n_members,
            'itemListElement': [
                {'@type': 'ListItem', 'position': i + 1,
                 'item': {'@type': 'Person', 'name': m, 'url': make_celeb_url(m)}}
                for i, m in enumerate(members)
            ],
        },
    })
    GM_ON = (style + ';') if style else 'background: #ffe58a; color: #101010;'
    color_note = (('<p class="gc">공식 색 · ' + esc(gc['name']) + '</p>\n') if gc else '')
    page = (
        '<!DOCTYPE html>\n'
        '<html lang="ko">\n'
        '<head>\n' + GA_TAG +
        '  <meta charset="utf-8">\n'
        '  <meta name="viewport" content="width=device-width, initial-scale=1">\n'
        '  <title>' + esc(g_title) + ' | 최애의 독서</title>\n'
        '  <meta name="description" content="' + esc(g_desc) + '">\n'
        '  <meta name="robots" content="index, follow, max-image-preview:large">\n'
        '  <meta property="og:title" content="' + esc(g_title) + '">\n'
        '  <meta property="og:description" content="' + esc(g_desc) + '">\n'
        '  <meta property="og:url" content="' + esc(gurl) + '">\n'
        '  <meta property="og:type" content="website">\n'
        '  <meta property="og:locale" content="ko_KR">\n'
        '  <meta property="og:site_name" content="최애의 독서">\n'
        '  <meta property="og:image" content="' + OG_SITE + '">\n'
        '  <meta name="twitter:card" content="summary_large_image">\n'
        '  <link rel="canonical" href="' + esc(gurl) + '">\n'
        '  <link rel="icon" href="' + BASE + 'favicon.svg" type="image/svg+xml">\n'
        '  <script type="application/ld+json">\n  '
        + json.dumps(g_ld, ensure_ascii=False, indent=2) + '\n  </script>\n'
        '  <style>\n'
        '    body { font-family: -apple-system, BlinkMacSystemFont, "Apple SD Gothic Neo", "Segoe UI", sans-serif; max-width: 860px; margin: 0 auto; padding: 20px; color: #222; line-height: 1.6; background: #fcfaf5; word-break: keep-all; }\n'
        '    a { color: #2563eb; text-decoration: none; }\n'
        '    a:hover { text-decoration: underline; }\n'
        '    nav { margin: 8px 0 16px; font-size: 13px; }\n'
        '    .hero { border: 3px solid #000; box-shadow: 5px 5px 0 0 #000; padding: 18px 18px 14px; background: #fff; }\n'
        '    .hero h1 { font-size: 26px; margin: 0 0 8px; font-weight: 900; line-height: 1.3; }\n'
        '    .hero p { margin: 0; font-size: 15px; }\n'
        '    .hero .gc { margin-top: 8px; font-size: 12px; font-weight: 700; opacity: .85; }\n'
        '    h2 { font-size: 19px; margin: 32px 0 12px; padding-bottom: 4px; border-bottom: 2px solid #000; font-weight: 800; }\n'
        '    .members { list-style: none; padding: 0; margin: 0; display: grid; grid-template-columns: repeat(auto-fill, minmax(92px, 1fr)); gap: 10px; }\n'
        '    .gm { width: 100%; font: inherit; color: #000; text-align: center; cursor: pointer; background: #fff; border: 2px solid #000; box-shadow: 2px 2px 0 0 #000; padding: 6px 4px 8px; }\n'
        '    .gm:hover { transform: translate(-1px,-1px); box-shadow: 3px 3px 0 0 #000; }\n'
        '    .gm.on { box-shadow: 2px 2px 0 0 #000; ' + GM_ON + ' }\n'
        '    .gm img, .gm-all { width: 100%; aspect-ratio: 1/1; object-fit: cover; border: 2px solid #000; display: block; background: #f4f4f0; }\n'
        '    .gm-all { color: #000; display: flex; align-items: center; justify-content: center; font-weight: 900; font-size: 20px; }\n'
        '    .gm-n { display: block; font-weight: 800; font-size: 13px; margin-top: 6px; line-height: 1.25; }\n'
        '    .gm-c { display: block; font-size: 11px; opacity: .7; }\n'
        '    .pick { display: none; margin: 14px 0 0; font-size: 14px; font-weight: 700; }\n'
        '    .pick.show { display: block; }\n'
        '    .books { list-style: none; padding: 0; margin: 14px 0 0; display: grid; grid-template-columns: repeat(auto-fill, minmax(128px, 1fr)); gap: 18px 14px; }\n'
        '    .gb { list-style: none; min-width: 0; }\n'
        '    .gb[hidden] { display: none; }\n'
        '    .gb-c { display: block; aspect-ratio: 2/3; border: 2px solid #000; box-shadow: 3px 3px 0 0 #000; background: #f4f4f0; overflow: hidden; }\n'
        '    .gb-c:hover { transform: translate(-1px,-1px); box-shadow: 4px 4px 0 0 #000; }\n'
        '    .gb-c img { width: 100%; height: 100%; object-fit: cover; display: block; }\n'
        '    .gb-no { display: flex; height: 100%; align-items: center; justify-content: center; padding: 8px; text-align: center; font-weight: 800; font-size: 13px; color: #333; }\n'
        '    .gb-t { display: block; margin-top: 8px; font-weight: 800; font-size: 13px; line-height: 1.3; color: #111; }\n'
        '    .gb-a { display: block; font-size: 11px; color: #666; }\n'
        '    .gb-b { display: -webkit-box; -webkit-line-clamp: 3; -webkit-box-orient: vertical; overflow: hidden; margin-top: 4px; font-size: 11px; line-height: 1.45; color: #444; }\n'
        '    .gb-w { display: flex; flex-wrap: wrap; gap: 4px; margin-top: 4px; }\n'
        '    .gb-w a { font-size: 11px; font-weight: 700; color: var(--on-yellow, #111); background: #ffe58a; border: 1.5px solid #000; padding: 0 6px; border-radius: 99px; line-height: 1.6; }\n'
        '    .gb-l { display: inline-block; margin-top: 4px; font-size: 11px; font-weight: 600; }\n'
        '    footer { margin-top: 40px; padding-top: 16px; border-top: 2px solid #000; font-size: 12px; color: #666; }\n'
        + COPY_BTN_CSS +
        '    .group-actions { margin: 14px 0 0; }\n'
        '  </style>\n'
        '</head>\n'
        '<body>\n'
        '  <nav><a href="' + BASE + '">← 최애의 독서</a> · <a href="' + BASE + '#groups">그룹 전체 보기</a>'
        ' · <a href="' + BASE + 'recommend/idol.html">아이돌 읽은 책 모음</a></nav>\n'
        '  <div class="hero"' + ((' style="' + style + '"') if style else '') + '>\n'
        '    <h1>' + esc(name) + ' 멤버들이 읽은 책</h1>\n'
        '    <p>' + esc(name) + ' 멤버 ' + str(n_members) + '명이 읽거나 추천한 책 <strong>'
        + str(n_books) + '권</strong>'
        + ((', 그중 ' + str(len(shared)) + '권은 여러 멤버가 함께 읽었어요') if shared else '')
        + '. 책마다 인터뷰·유튜브·SNS 출처를 확인할 수 있어요.</p>\n'
        '    ' + color_note +
        '  </div>\n'
        '  <p class="heart-row group-actions">' + heart_btn_html(group_heart_key(name), name + '에게 하트')
        + copy_btn_html(make_group_url(_g)) + '</p>\n'
        '  <h2>멤버별로 보기</h2>\n'
        '  <ul class="members" id="members">\n' + member_cards + '  </ul>\n'
        '  <p class="pick" id="pick"></p>\n'
        '  <h2 id="books-h">멤버들이 읽은 책</h2>\n'
        '  <ul class="books" id="books">\n' + book_rows + '  </ul>\n'
        + '  <footer>\n'
        '    <p>공개된 인터뷰·방송·SNS를 바탕으로 정리했어요. '
        '<a href="' + BASE + '">다른 셀럽·아이돌이 읽은 책 보기 →</a></p>\n'
        '  </footer>\n'
        + COPY_BTN_JS + HEART_JS +
        '  <script>\n'
        '  (function () {\n'
        '    var chips = document.querySelectorAll(".gm"), cards = document.querySelectorAll(".gb"),\n'
        '        pick = document.getElementById("pick"), head = document.getElementById("books-h");\n'
        '    function show(m, name, url) {\n'
        '      var n = 0;\n'
        '      cards.forEach(function (c) {\n'
        '        var ok = m === "" || c.getAttribute("data-r").indexOf(" " + m + " ") > -1;\n'
        '        c.hidden = !ok; if (ok) n++;\n'
        '      });\n'
        '      chips.forEach(function (b) {\n'
        '        var on = b.getAttribute("data-m") === m;\n'
        '        b.classList.toggle("on", on); b.setAttribute("aria-pressed", on);\n'
        '      });\n'
        '      head.textContent = m === "" ? "멤버들이 읽은 책" : name + " · 읽은 책 " + n + "권";\n'
        '      if (m === "") { pick.className = "pick"; pick.textContent = ""; return; }\n'
        '      pick.className = "pick show";\n'
        '      pick.innerHTML = "";\n'
        '      var a = document.createElement("a"); a.href = url; a.textContent = name + " 페이지에서 출처와 코멘트 보기 →";\n'
        '      pick.appendChild(a);\n'
        '    }\n'
        '    chips.forEach(function (b) {\n'
        '      b.addEventListener("click", function () {\n'
        '        var m = b.getAttribute("data-m");\n'
        '        show(m, b.getAttribute("data-name"), b.getAttribute("data-url"));\n'
        '        try { history.replaceState(null, "", m === "" ? location.pathname : "#" + encodeURIComponent(b.getAttribute("data-name"))); } catch (e) {}\n'
        '      });\n'
        '    });\n'
        '    var h = decodeURIComponent(location.hash.slice(1));\n'
        '    if (h) chips.forEach(function (b) { if (b.getAttribute("data-name") === h) b.click(); });\n'
        '  })();\n'
        '  </script>\n'
        '</body>\n'
        '</html>'
    )
    write_if_changed('group/' + _g['slug'] + '.html', _v2_detail(page, 'ko'))
    ko_group_pages.append((_g['slug'], name))

# 그룹에서 빠진 옛 파일 정리
_ko_group_files = {slug + '.html' for slug, _ in ko_group_pages}
for _old, _new in GROUP_SLUG_MOVED.items():
    if _new + '.html' in _ko_group_files and _old + '.html' not in _ko_group_files:
        write_moved_page('group/' + _old + '.html', BASE + 'group/' + _new + '.html', 'ko')
        _ko_group_files.add(_old + '.html')
for _f in os.listdir('group'):
    if _f.endswith('.html') and _f not in _ko_group_files:
        os.remove(os.path.join('group', _f))
print(f"✅ /group/ 그룹 페이지: {len(ko_group_pages)}개")

# ── 5.39. 새 디자인 공통 틀 ──────────────────────────────────────────
# 모음 페이지(추천책·작가 목록·랭킹, 영문 직업별·랭킹)가 함께 쓰는 틀.
# 명조 제목 · 노란 알약 · 표지와 인물 사진 · 밝은/어두운 화면 전환.
# 스타일과 스크립트는 assets/v2/ 에 있다(theme.css 색 변수, site.css 구성 요소,
# theme.js 화면 전환, search.js 검색, shuffle.js 들어올 때마다 다른 표지).
# 지금 만들고 있는 페이지의 언어. 영문 페이지를 만드는 동안만 'en'으로 바꾼다.
# 아래 도우미들이 이 값을 보고 이름·제목·주소를 고른다.
_v2_lang = 'ko'


def _v2_cname(n):
    """사람 이름. 영문판에서는 영문 페이지가 있는 사람만 영문 이름으로."""
    if _v2_lang == 'en' and n in en_celeb_pos:
        return plain_en(celebs[n]['name_en'])
    return n


def _v2_curl(n):
    if _v2_lang == 'en' and n in en_celeb_pos:
        return make_en_celeb_url(celebs[n]['name_en'])
    return make_celeb_url(n)


def _v2_bname(t):
    if _v2_lang == 'en' and book_title_en.get(t):
        return plain_en(book_title_en[t])
    return t


def _v2_burl(t):
    """책 페이지 주소. 없으면 ''. 영문판에서 영문 책 페이지가 없으면 한국어 책 페이지로 보낸다."""
    if _v2_lang == 'en' and t in en_books_with_pages:
        return make_en_book_url(book_title_en[t])
    return make_book_url(t) if t in books_with_pages else ''


def _v2_aname(t, author):
    if _v2_lang == 'en':
        return plain_en(book_author_en.get(t) or author or '')
    return author or ''


def _v2_face(n, cls='av'):
    img = celebs[n].get('img') or ''
    pic = ('<img src="' + esc(img) + '" alt="" loading="lazy" referrerpolicy="no-referrer" '
           'onerror="this.remove()">') if img.startswith('http') else ''
    nm = _v2_cname(n)
    return '<span class="' + cls + '" title="' + esc(nm) + '"><i>' + esc(nm[:1]) + '</i>' + pic + '</span>'


def _v2_cover(t):
    cv = (book_celebs.get(t) or {}).get('coverUrl') or ''
    return cv if cv.startswith('http') else ''


def _v2_cover_img(t):
    cv = _v2_cover(t)
    nm = _v2_bname(t)
    if not cv:
        return '<span class="nocv">' + esc(nm) + '</span>'
    alt = ('Cover of ' + nm) if _v2_lang == 'en' else (nm + ' 표지')
    return ('<img src="' + esc(cv) + '" alt="' + esc(alt) + '" loading="lazy" '
            'referrerpolicy="no-referrer" onerror="this.remove()">')


def _v2_book_link(t, inner, cls=''):
    c = (' class="' + cls + '"') if cls else ''
    u = _v2_burl(t)
    if u:
        return '<a' + c + ' href="' + esc(u) + '">' + inner + '</a>'
    return '<span' + c + '>' + inner + '</span>'


def _v2_who(readers):
    return ', '.join('<a href="' + esc(_v2_curl(r)) + '">' + esc(_v2_cname(r)) + '</a>' for r in readers)


def _v2_strip(titles, n=5, pool=0):
    """작은 표지 줄. pool을 주면 그만큼을 후보로 싣고 n권만 보인다 —
    assets/v2/shuffle.js가 들어올 때마다 후보를 섞어 다른 n권을 보여 준다.
    후보는 제목 해시 순으로 골라 빌드할 때마다 파일이 바뀌지 않게 한다."""
    if not titles:
        return ''
    if pool:
        titles = sorted(titles, key=lambda t: hashlib.md5(t.encode('utf-8')).hexdigest())[:pool]
        return ('<div class="strip" data-pick="' + str(n) + '">' + ''.join(
            _v2_book_link(t, _v2_cover_img(t), 'cv' + (' hid' if i >= n else '')) for i, t in enumerate(titles))
            + '</div>')
    return '<div class="strip">' + ''.join(_v2_book_link(t, _v2_cover_img(t), 'cv') for t in titles[:n]) + '</div>'


def _v2_book_rows(rows, who_label):
    """rows: [(제목, 저자, [읽은 사람])]. 1~3위는 큰 카드, 나머지는 2단 목록."""
    top3 = ''
    for i, (t, author, rd) in enumerate(rows[:3]):
        top3 += (
            '      <li>\n'
            '        ' + _v2_book_link(t, _v2_cover_img(t), 'cv') + '\n'
            '        <div class="tx">\n'
            '          <span class="rk">' + str(i + 1) + '</span>\n'
            '          <h3>' + _v2_book_link(t, esc(_v2_bname(t))) + '</h3>\n'
            + (('          <p class="au">' + esc(_v2_aname(t, author)) + '</p>\n') if author else '')
            + '          <p class="n">' + (('Read by ' + str(len(rd)) + ' ' + who_label) if _v2_lang == 'en'
                                    else (who_label + ' ' + str(len(rd)) + '명이 읽었어요')) + '</p>\n'
            '          <div class="faces">' + ''.join(_v2_face(r) for r in rd[:12])
            + (('<span class="av more">+' + str(len(rd) - 12) + '</span>') if len(rd) > 12 else '') + '</div>\n'
            '          <p class="who">' + _v2_who(rd) + '</p>\n'
            '        </div>\n'
            '      </li>\n')
    rest = ''
    for i, (t, author, rd) in enumerate(rows[3:], start=4):
        more = ('<span class="av more">+' + str(len(rd) - 5) + '</span>') if len(rd) > 5 else ''
        rest += (
            '      <li>\n'
            '        <span class="rk">' + str(i) + '</span>\n'
            '        ' + _v2_book_link(t, _v2_cover_img(t), 'cv') + '\n'
            '        <div class="tx">\n'
            '          <h3>' + _v2_book_link(t, esc(_v2_bname(t))) + '</h3>\n'
            + (('          <p class="au">' + esc(_v2_aname(t, author)) + '</p>\n') if author else '')
            + '          <div class="faces"><span class="cnt">' + str(len(rd)) + ('' if _v2_lang == 'en' else '명') + '</span>'
            + ''.join(_v2_face(r) for r in rd[:5]) + more + '</div>\n'
            '          <p class="who">' + _v2_who(rd) + '</p>\n'
            '        </div>\n'
            '      </li>\n')
    return ('      <ol class="top3">\n' + top3 + '      </ol>\n'
            + (('      <ol class="list" start="4">\n' + rest + '      </ol>\n') if rest else ''))


def _v2_en_count(n):
    """영문 제목이 있는 책 수 — 영문 페이지에서 보여 주는 권수"""
    return sum(1 for b in celebs[n]['books'] if b.get('title_en'))


def _v2_people(names):
    """사람 목록: 동그란 사진 · 이름 · 권수"""
    en = _v2_lang == 'en'
    return '      <div class="people">\n' + ''.join(
        '      <a class="person" href="' + esc(_v2_curl(n)) + '">' + _v2_face(n, 'av lg') + '<span><b>'
        + esc(_v2_cname(n)) + '</b><small>'
        + ((esc(n) + ' · ' + str(_v2_en_count(n)) + ' book' + ('s' if _v2_en_count(n) != 1 else '')) if en
           else (str(len(celebs[n]['books'])) + '권'))
        + '</small></span></a>\n' for n in names) + '      </div>\n'


def _v2_readers_rank(names):
    """다독 순위 목록: 순위 · 사진 · 이름 · 권수 · 들어올 때마다 다른 표지 5권"""
    en = _v2_lang == 'en'
    return '      <ol class="list">\n' + ''.join(
        '      <li><span class="rk">' + str(i + 1) + '</span>' + _v2_face(n, 'av xl')
        + '<div class="tx"><h3><a href="' + esc(_v2_curl(n)) + '">' + esc(_v2_cname(n)) + '</a></h3>'
        '<p class="meta"><span class="cnt" style="margin:0">'
        + ((str(_v2_en_count(n)) + ' books') if en else (str(len(celebs[n]['books'])) + '권')) + '</span></p>'
        + _v2_strip([b['title'].strip() for b in celebs[n]['books'] if (b.get('title_en') or not en)], 5, 15)
        + '</div></li>\n' for i, n in enumerate(names)) + '      </ol>\n'


def _v2_nav():
    return _v2_bar_nav(_v2_lang)


def _v2_page(head, eyebrow, h1, lead, hero_extra, sections, alt_url=''):
    """새 디자인 페이지 한 장을 HTML 문자열로 돌려준다.

    head     '<!DOCTYPE html>'부터 </head> 직전까지. 제목·설명·canonical·구조화 데이터 등
             검색용 정보는 부르는 쪽이 예전 그대로 만든다. 여기서는 스타일만 붙인다.
    h1       HTML 그대로 들어간다(줄바꿈 <br> 가능).
    sections [(id, 제목, 한 줄 설명, 본문 HTML)]
    alt_url  다른 언어판 주소."""
    en = _v2_lang == 'en'
    alt = (('<a class="lang" href="' + alt_url + '" hreflang="' + ('ko' if en else 'en') + '">'
            + ('한국어' if en else 'EN') + '</a>') if alt_url else '')
    return (
        head
        + '  <link rel="preconnect" href="https://image.yes24.com">\n'
        '  <link rel="stylesheet" href="' + BASE + 'assets/fonts/space-grotesk.css">\n'
        '  <link rel="stylesheet" href="' + BASE + 'assets/fonts/kopubworld.css">\n'
        '  <link rel="stylesheet" href="' + V2_ASSETS + 'theme.css">\n'
        '  <link rel="stylesheet" href="' + V2_ASSETS + 'site.css">\n'
        '  <script src="' + V2_ASSETS + 'theme.js"></script>\n'
        '</head>\n<body>\n'
        '  <header class="bar">\n'
        '    <nav aria-label="' + ('Main menu' if en else '주요 메뉴') + '">' + _v2_nav() + '</nav>\n'
        '    <a class="logo" href="' + (EN_BASE if en else BASE) + '">'
        + '최애의 독서' + '</a>\n'
        '    <div class="right"><div class="site-search sm"></div>' + alt + '</div>\n'
        '  </header>\n'
        '  <main>\n'
        '    <div class="hero">\n'
        + (('      <p class="eyebrow">' + esc(eyebrow) + '</p>\n') if eyebrow else '')
        + '      <h1>' + h1 + '</h1>\n'
        + ''.join('      <p class="lead">' + p + '</p>\n' for p in lead)
        + hero_extra +
        '    </div>\n'
        + ''.join(
            '    <section' + ((' id="' + sid + '"') if sid else '') + '>\n      <h2>' + esc(h2) + '</h2>\n'
            + (('      <p class="sub">' + esc(sub) + '</p>\n') if sub else '') + body + '    </section>\n'
            for sid, h2, sub, body in sections)
        + '  </main>\n'
        + ('  <footer>Curated from public Korean-language sources. '
           '<a href="https://forms.gle/Sd3ZQTahZNbUjbdz7">Tell us about a missing book</a> · '
           '<a href="' + EN_BASE + '">Browse every Korean celebrity in the archive →</a></footer>\n' if en else
           '  <footer>공개된 인터뷰·방송·SNS를 바탕으로 정리했어요. 빠진 책이 있다면 '
           '<a href="https://forms.gle/Sd3ZQTahZNbUjbdz7">제보해 주세요</a>. '
           '<a href="' + BASE + '">최애의 독서 홈 →</a></footer>\n')
        + '  <script src="' + V2_ASSETS + 'search.js" defer></script>\n'
        '  <script src="' + V2_ASSETS + 'shuffle.js" defer></script>\n'
        '</body>\n</html>'
    )


def _v2_head_only(page_head):
    """예전 방식으로 만든 <head> 문자열에서 옛 <style> 블록만 뗀다."""
    return re.sub(r'[ \t]*<style>.*?</style>\n', '', page_head, flags=re.S)


# ── 5.4. /recommend/ 아이돌·연예인 추천책 모음 ──────────────────────
# "아이돌 추천책", "연예인 추천책"처럼 인물 이름 없이 찾는 검색어는 셀럽·그룹
# 페이지로는 잡히지 않는다. 홈은 제목·본문이 브랜드 위주라 약하다.
# 그래서 이 검색어를 제목·h1에 그대로 담은 모음 페이지를 따로 둔다.

idol_names = sorted((n for n in celebs if is_idol(n)), key=lambda x: x.lower())
celeb_names = sorted((n for n in celebs if not is_idol(n)), key=lambda x: x.lower())
IDOL_HUB_URL = BASE + 'recommend/idol.html'
CELEB_HUB_URL = BASE + 'recommend/celeb.html'
ACTOR_HUB_URL = BASE + 'recommend/actor.html'
MUSICIAN_HUB_URL = BASE + 'recommend/musician.html'
os.makedirs('recommend', exist_ok=True)


def _hub_books(names):
    """names가 읽은 책을 읽은 사람 수 순으로"""
    hub = {}
    for _n in names:
        for b in celebs[_n]['books']:
            t = b['title'].strip()
            hit = hub.setdefault(t, {'readers': [], 'author': b['author']})
            if _n not in hit['readers']:
                hit['readers'].append(_n)
    return sorted(hub.items(), key=lambda kv: (-len(kv[1]['readers']), title_sort_key(kv[0])))


def _hub_page(url, path, title, desc, h1, intro, ranked, list_title, people, people_title,
              groups, faq):
    """추천책 모음 한 장. groups는 그룹 박스로 보여 줄 그룹 목록(아이돌 모음만)."""
    LIMIT = 80
    ld = [
        {
            '@context': 'https://schema.org',
            '@type': 'CollectionPage',
            'name': title,
            'url': url,
            'inLanguage': 'ko',
            'description': desc,
            'isPartOf': {'@type': 'WebSite', 'name': '최애의 독서', 'url': BASE},
            'mainEntity': {
                '@type': 'ItemList',
                'name': list_title,
                'numberOfItems': min(len(ranked), LIMIT),
                'itemListElement': [
                    {'@type': 'ListItem', 'position': i + 1, 'name': t,
                     **({'url': make_book_url(t)} if t in books_with_pages else {})}
                    for i, (t, _) in enumerate(ranked[:LIMIT])
                ],
            },
        },
        {
            '@context': 'https://schema.org',
            '@type': 'BreadcrumbList',
            'itemListElement': [
                {'@type': 'ListItem', 'position': 1, 'name': '홈', 'item': BASE},
                {'@type': 'ListItem', 'position': 2, 'name': h1, 'item': url},
            ],
        },
    ]
    head = (
        '<!DOCTYPE html>\n'
        '<html lang="ko">\n'
        '<head>\n' + GA_TAG +
        '  <meta charset="utf-8">\n'
        '  <meta name="viewport" content="width=device-width, initial-scale=1">\n'
        '  <title>' + esc(title) + ' | 최애의 독서</title>\n'
        '  <meta name="description" content="' + esc(desc) + '">\n'
        '  <meta name="robots" content="index, follow, max-image-preview:large, max-snippet:-1">\n'
        '  <meta property="og:title" content="' + esc(title) + '">\n'
        '  <meta property="og:description" content="' + esc(desc) + '">\n'
        '  <meta property="og:url" content="' + esc(url) + '">\n'
        '  <meta property="og:type" content="website">\n'
        '  <meta property="og:locale" content="ko_KR">\n'
        '  <meta property="og:site_name" content="최애의 독서">\n'
        '  <meta property="og:image" content="' + OG_SITE + '">\n'
        '  <meta name="twitter:card" content="summary_large_image">\n'
        '  <link rel="canonical" href="' + esc(url) + '">\n'
        '  <link rel="icon" href="' + BASE + 'favicon.svg" type="image/svg+xml">\n'
        '  <script type="application/ld+json">\n  '
        + json.dumps(ld, ensure_ascii=False, indent=2) + '\n  </script>\n'
    )
    tab = os.path.splitext(os.path.basename(path))[0]
    who = {'idol': '아이돌', 'actor': '배우', 'musician': '가수'}.get(tab, '연예인')
    tabs = ('      <div class="tabs">' + ''.join(
        '<a href="' + u + '"' + (' class="on" aria-current="page"' if k == tab else '') + '>' + lbl + '</a>'
        for k, lbl, u in (('idol', '아이돌', IDOL_HUB_URL), ('actor', '배우', ACTOR_HUB_URL),
                          ('musician', '가수', MUSICIAN_HUB_URL), ('celeb', '전체', CELEB_HUB_URL))) + '</div>\n')
    rows = [(t, info['author'], info['readers']) for t, info in ranked[:LIMIT]]
    sections = [('', list_title, '여러 명이 함께 읽은 책부터 ' + str(len(rows)) + '권을 순서대로 보여드려요.',
                 _v2_book_rows(rows, who))]
    if groups:
        groups_html = ''
        for g in groups:
            style, _fg = group_box_style(g['en'])
            groups_html += ('      <a class="grp" href="' + esc(make_group_url(g)) + '"'
                            + ((' style="' + style + '"') if style else '') + '><b>' + esc(g['ko']) + '</b>'
                            '<small>' + str(len(g['members'])) + '명 · ' + str(g['n_books']) + '권</small></a>\n')
        sections.append(('', '그룹별 아이돌 읽은 책', '박스 색은 그룹 공식 색이에요.',
                         '      <div class="grps">\n' + groups_html + '      </div>\n'))
    sections.append(('', people_title, '이름을 누르면 그 사람이 읽은 책을 모두 볼 수 있어요.', _v2_people(people)))
    sections.append(('', '자주 묻는 질문', '', ''.join(
        '      <div class="qa"><h3>' + esc(q) + '</h3><p>' + esc(a) + '</p></div>\n' for q, a in faq)))
    alt = {'idol': 'kpop-idols', 'actor': 'k-drama-actors', 'musician': 'korean-musicians'}.get(tab)
    write_if_changed(path, _v2_page(
        head, {'idol': 'RECOMMENDED BY IDOLS', 'actor': 'RECOMMENDED BY ACTORS',
               'musician': 'RECOMMENDED BY MUSICIANS'}.get(tab, 'RECOMMENDED BY STARS'),
        esc(h1), intro, tabs, sections,
        (BASE + 'en/category/' + alt + '.html') if alt else (BASE + 'en/')))


# 아이돌 추천책
_idol_ranked = _hub_books(idol_names)
_idol_picks = [t for t, _ in _idol_ranked[:3]]
_idol_groups = [g for g in sorted(ko_groups.values(), key=lambda g: (-g['n_books'], g['ko']))
                if g['members'][0] in idol_names]
_hub_page(
    IDOL_HUB_URL, 'recommend/idol.html',
    '아이돌 추천책 모음 · 아이돌이 읽은 책 ' + str(len(_idol_ranked)) + '권',
    '아이돌 추천책 한눈에 보기. K-POP 아이돌 ' + str(len(idol_names)) + '명이 읽고 추천한 책 '
    + str(len(_idol_ranked)) + '권' + ((' — ' + ', '.join(_idol_picks)) if _idol_picks else '')
    + '. 여러 아이돌이 함께 추천한 책부터 그룹별 추천 도서까지 출처와 함께 정리했어요.',
    '아이돌 읽은 책 모음',
    ['K-POP 아이돌 <strong>' + str(len(idol_names)) + '명</strong>이 인터뷰·유튜브·SNS에서 읽었다고 밝히거나 '
     '언급한 책 <strong>' + str(len(_idol_ranked)) + '권</strong>을 모았어요.',
     '여러 아이돌이 함께 읽은 책부터 순서대로 보여드려요. 그룹별 읽은 책과 멤버별 인생책도 바로 찾아볼 수 있어요.'],
    _idol_ranked, '아이돌이 가장 많이 읽은 책',
    idol_names, '책을 읽은 아이돌 ' + str(len(idol_names)) + '명',
    _idol_groups,
    [('아이돌이 읽은 책은 어떤 기준으로 모았나요?',
      '아이돌이 직접 추천한 책은 물론, 방송·인터뷰·유튜브·위버스·인스타그램 등에서 읽었다고 말하거나 언급한 책, 화보나 일상 사진에 포착된 책까지 출처와 함께 모았어요. 본인이 쓴 책이나 출연작의 원작 도서는 넣지 않았어요. 책마다 인물 페이지에서 출처를 확인할 수 있어요.'),
     ('아이돌이 가장 많이 읽은 책은 무엇인가요?',
      ('지금 기준으로 ' + ', '.join(_idol_picks) + ' 순으로 많이 언급됐어요.') if _idol_picks else '아직 집계 중이에요.'),
     ('배우나 다른 연예인이 읽은 책도 볼 수 있나요?',
      '배우 읽은 책 모음, 가수 읽은 책 모음 페이지에서 배우·가수가 읽은 책을 따로 볼 수 있어요.')],
)

# 연예인 추천책 (아이돌 포함 전체)
_all_ranked = _hub_books(list(celebs))
_all_picks = [t for t, _ in _all_ranked[:3]]
_hub_page(
    CELEB_HUB_URL, 'recommend/celeb.html',
    '연예인 추천책 모음 · 배우·가수·셀럽이 읽은 책 ' + str(len(_all_ranked)) + '권',
    '연예인 추천책 한눈에 보기. 배우·가수·아이돌·방송인 ' + str(len(celebs)) + '명이 읽고 추천한 책 '
    + str(len(_all_ranked)) + '권' + ((' — ' + ', '.join(_all_picks)) if _all_picks else '')
    + '. 연예인 인생책과 추천 도서를 출처와 함께 정리했어요.',
    '연예인 읽은 책 모음',
    ['배우·가수·아이돌·방송인 등 연예인 <strong>' + str(len(celebs)) + '명</strong>이 읽었다고 밝히거나 '
     '언급한 책 <strong>' + str(len(_all_ranked)) + '권</strong>을 모았어요.',
     '여러 연예인이 함께 읽은 책부터 순서대로 보여드려요. 아이돌 읽은 책만 따로 보고 싶다면 '
     '<a href="' + IDOL_HUB_URL + '">아이돌 읽은 책 모음</a>으로 가 보세요.'],
    _all_ranked, '연예인이 가장 많이 읽은 책',
    celeb_names, '책을 읽은 배우·가수·방송인 ' + str(len(celeb_names)) + '명',
    [],
    [('연예인이 읽은 책은 어떤 기준으로 모았나요?',
      '연예인이 직접 추천한 책은 물론, 방송·인터뷰·유튜브·SNS 등에서 읽었다고 말하거나 언급한 책, 화보나 일상 사진에 포착된 책까지 출처와 함께 모았어요. 본인이 쓴 책이나 출연작의 원작 도서는 넣지 않았어요. 책마다 인물 페이지에서 출처를 확인할 수 있어요.'),
     ('연예인이 가장 많이 읽은 책은 무엇인가요?',
      ('지금 기준으로 ' + ', '.join(_all_picks) + ' 순으로 많이 언급됐어요.') if _all_picks else '아직 집계 중이에요.'),
     ('내가 아는 연예인의 책이 없어요.',
      '출처 링크와 함께 제보해 주시면 확인 후 추가해 둘게요.')],
)
print(f"✅ /recommend/ 추천책 모음: 아이돌 {len(idol_names)}명, 연예인 {len(celebs)}명")

# ── 5.45. /author/ 작가별 셀럽 추천책 ────────────────────────────────
# "한강 책 읽은 연예인"처럼 작가 이름으로 찾는 사람을 위한 페이지.
# 대상은 맨 위 AUTHOR_MIN_MENTIONS 참고. 책마다 그 책을 읽은 셀럽과 추천 코멘트·출처를 싣는다.

os.makedirs('author', exist_ok=True)

AUTHOR_CSS = (
    '    body { font-family: -apple-system, BlinkMacSystemFont, "Apple SD Gothic Neo", "Segoe UI", sans-serif; max-width: 860px; margin: 0 auto; padding: 20px; color: #222; line-height: 1.6; background: #fcfaf5; word-break: keep-all; }\n'
    '    a { color: #2563eb; text-decoration: none; }\n'
    '    a:hover { text-decoration: underline; }\n'
    '    nav { margin: 8px 0 16px; font-size: 13px; }\n'
    '    .hero { border: 3px solid #000; box-shadow: 5px 5px 0 0 #000; padding: 18px 18px 14px; background: #fff; }\n'
    '    .hero h1 { font-size: 26px; margin: 0 0 8px; font-weight: 900; line-height: 1.3; }\n'
    '    .hero p { margin: 0 0 6px; font-size: 15px; }\n'
    '    .updated { font-size: 12px; color: #666; }\n'
    '    h2 { font-size: 19px; margin: 32px 0 12px; padding-bottom: 4px; border-bottom: 2px solid #000; font-weight: 800; }\n'
    '    .ab { list-style: none; padding: 0; margin: 0; }\n'
    '    .ab > li { background: #fff; border: 2px solid #000; box-shadow: 3px 3px 0 0 #000; padding: 12px; margin-bottom: 12px; }\n'
    '    .ab > li.has-cover { display: grid; grid-template-columns: 64px minmax(0, 1fr); gap: 12px; }\n'
    '    .ab-cover { width: 64px; height: 92px; object-fit: cover; border: 1.5px solid #000; background: #f4f4f0; }\n'
    '    .ab-t { font-weight: 800; font-size: 16px; line-height: 1.3; }\n'
    '    .ab-m { font-size: 12px; color: #555; margin: 2px 0 6px; }\n'
    '    .ab-who { margin: 0 0 6px; font-size: 14px; line-height: 1.9; }\n'
    '    .ab-q { margin: 6px 0 0; padding: 5px 10px; border-left: 3px solid #000; background: #fff8e7; font-size: 13px; color: #333; }\n'
    '    .ab-q b { margin-right: 4px; }\n'
    '    .src { font-size: 11px; color: #888; }\n'
    '    .others { font-size: 14px; line-height: 2; }\n'
    '    .cnt { font-size: 11px; color: #777; }\n'
    '    footer { margin-top: 40px; padding-top: 16px; border-top: 2px solid #000; font-size: 12px; color: #666; }\n'
)


def _author_head(title, desc, url, ld, og_image):
    return (
        '<!DOCTYPE html>\n'
        '<html lang="ko">\n'
        '<head>\n' + GA_TAG +
        '  <meta charset="utf-8">\n'
        '  <meta name="viewport" content="width=device-width, initial-scale=1">\n'
        '  <title>' + esc(title) + ' | 최애의 독서</title>\n'
        '  <meta name="description" content="' + esc(desc) + '">\n'
        '  <meta name="robots" content="index, follow, max-image-preview:large, max-snippet:-1">\n'
        '  <meta property="og:title" content="' + esc(title) + '">\n'
        '  <meta property="og:description" content="' + esc(desc) + '">\n'
        '  <meta property="og:url" content="' + esc(url) + '">\n'
        '  <meta property="og:type" content="website">\n'
        '  <meta property="og:locale" content="ko_KR">\n'
        '  <meta property="og:site_name" content="최애의 독서">\n'
        '  <meta property="og:image" content="' + esc(og_image) + '">\n'
        '  <meta name="twitter:card" content="summary">\n'
        '  <link rel="canonical" href="' + esc(url) + '">\n'
        '  <link rel="icon" href="' + BASE + 'favicon.svg" type="image/svg+xml">\n'
        '  <link rel="alternate" type="application/rss+xml" title="최애의 독서 RSS" href="' + BASE + 'feed.xml">\n'
        '  <script type="application/ld+json">\n  '
        + json.dumps(ld, ensure_ascii=False, indent=2) + '\n  </script>\n'
        '  <style>\n' + AUTHOR_CSS + '  </style>\n'
        '</head>\n'
        '<body>\n'
        '  <nav><a href="' + BASE + '">← 최애의 독서</a> · <a href="' + AUTHOR_HUB_URL + '">작가별 읽은 책</a>'
        ' · <a href="' + IDOL_HUB_URL + '">아이돌 읽은 책</a>'
        ' · <a href="' + BASE + 'share/ranking.html">셀럽 독서 랭킹</a></nav>\n'
    )


AUTHOR_FOOT = (
    '  <footer>\n'
    '    <p>공개된 인터뷰·방송·SNS를 바탕으로 정리했어요. 빠진 책이 있다면 '
    '<a href="https://forms.gle/Sd3ZQTahZNbUjbdz7">제보해 주세요</a>. '
    '<a href="' + BASE + '">최애의 독서 홈 →</a></p>\n'
    '  </footer>\n'
)


def _author_info(a):
    """작가 a → (책 목록 [(제목, [셀럽])] 많이 읽힌 순, 셀럽 수, 언급 수)"""
    by_book = {}
    for c, t in author_mentions[a]:
        by_book.setdefault(t, []).append(c)
    ranked = sorted(((t, sorted(cs)) for t, cs in by_book.items()),
                    key=lambda x: (-len(x[1]), title_sort_key(x[0])))
    return ranked, len({c for c, _ in author_mentions[a]}), len(author_mentions[a])


def _celeb_book(c, t):
    for b in celebs[c]['books']:
        if b['title'].strip() == t:
            return b
    return {}


author_index = []   # [(작가, 셀럽 수, 언급 수, 책 수, 대표 책, lastmod)]
for a in sorted(author_pages, key=lambda x: (-len(author_mentions[x]), x)):
    ranked, n_celebs, n_mentions = _author_info(a)
    url = make_author_url(a)
    path = 'author/' + safe_filename(a) + '.html'
    updated = content_lastmod(path, {
        'author': a,
        'rows': [[c, _celeb_book(c, t)] for c, t in sorted(author_mentions[a])],
    }, lambda: _seed_date(author_mentions[a]))

    # 첫 문단 — "한강 책 읽은 연예인"에 대한 답
    lead = (esc(a) + '의 책을 읽었거나 추천한 그들은 지금까지 <strong>' + str(n_celebs) + '명</strong>이에요. ')
    if len(ranked) == 1:
        lead += '언급된 책은 『' + esc(ranked[0][0]) + '』 한 권이에요.'
    else:
        lead += ('가장 많이 언급된 책은 '
                 + ', '.join('『' + esc(t) + '』(' + str(len(cs)) + '명)' for t, cs in ranked[:3])
                 + ' 순이에요.')
    per_celeb = {}
    for c, _t in author_mentions[a]:
        per_celeb[c] = per_celeb.get(c, 0) + 1
    multi = sorted(((c, k) for c, k in per_celeb.items() if k >= 2), key=lambda x: (-x[1], x[0]))
    if multi:
        lead += (' 그중 ' + esc(a) + josa(a, '을/를') + ' 여러 권 읽은 사람은 '
                 + ', '.join(esc(c) + '(' + str(k) + '권)' for c, k in multi[:5])
                 + (' 등' if len(multi) > 5 else '') + '이에요.')
    src = source_summary(_celeb_book(c, t).get('source') for c, t in author_mentions[a])

    rows = ''
    for t, cs in ranked:
        bi = book_celebs.get(t, {})
        cover = bi.get('coverUrl') or ''
        t_html = (('<a href="' + esc(make_book_url(t)) + '">' + esc(t) + '</a>')
                  if t in books_with_pages else esc(t))
        who, quotes = [], ''
        for c in cs:
            b = _celeb_book(c, t)
            s_url = b.get('source') or ''
            cm = (b.get('comment') or '').strip()
            src_a = ((' <a class="src" href="' + esc(s_url) + '" rel="nofollow noopener noreferrer" target="_blank">출처</a>')
                     if s_url.startswith('http') else '')
            who.append('<a href="' + esc(make_celeb_url(c)) + '">' + esc(c) + '</a>' + src_a)
            if cm:
                quotes += ('        <blockquote class="ab-q"><b>' + esc(c) + '</b>' + esc(cm) + '</blockquote>\n')
        rows += (
            '    <li' + (' class="has-cover"' if cover.startswith('http') else '') + '>\n'
            + (('      <img class="ab-cover" src="' + esc(cover) + '" alt="' + esc(t) + ' 표지" loading="lazy" width="64" height="92">\n')
               if cover.startswith('http') else '')
            + '      <div>\n'
            '        <div class="ab-t">' + t_html + '</div>\n'
            '        <div class="ab-m">' + esc(bi.get('publisher') or '') + (' · ' if bi.get('publisher') else '')
            + str(len(cs)) + '명이 읽음</div>\n'
            '        <p class="ab-who">' + ' · '.join(who) + '</p>\n'
            + quotes +
            '      </div>\n'
            '    </li>\n'
        )

    others = [x for x in sorted(author_pages, key=lambda x: (-len(author_mentions[x]), x)) if x != a][:15]
    others_html = ' · '.join('<a href="' + esc(make_author_url(o)) + '">' + esc(o) + '</a>' for o in others)

    title = a + ' 책 읽은 연예인 · 그들이 고른 ' + a + '의 책'
    top_titles = [t for t, _ in ranked[:3]]
    desc = (a + ' 책을 읽은 연예인·아이돌 ' + str(n_celebs) + '명. '
            + ', '.join('『' + t + '』' for t in top_titles)
            + (' 등 ' if len(ranked) > 3 else ' ') + '그들이 고른 ' + a + '의 책 '
            + str(len(ranked)) + '권과 추천 이유·출처를 모았어요.')
    ld = [
        {
            '@context': 'https://schema.org',
            '@type': 'CollectionPage',
            'name': title,
            'url': url,
            'inLanguage': 'ko',
            'description': desc,
            'dateModified': ld_datetime(updated),
            'about': {'@type': 'Person', 'name': a},
            'isPartOf': {'@type': 'WebSite', 'name': '최애의 독서', 'url': BASE},
            'mainEntity': {
                '@type': 'ItemList',
                'name': '연예인이 읽은 ' + a + '의 책',
                'numberOfItems': len(ranked),
                'itemListElement': [
                    {'@type': 'ListItem', 'position': i + 1,
                     'item': clean_none({
                         '@type': 'Book', 'name': t,
                         'author': {'@type': 'Person', 'name': a},
                         'url': make_book_url(t) if book_indexable(t) else None,
                         'image': (book_celebs.get(t, {}).get('coverUrl') or None)
                                  if (book_celebs.get(t, {}).get('coverUrl') or '').startswith('http') else None,
                     })}
                    for i, (t, _cs) in enumerate(ranked)
                ],
            },
        },
        {
            '@context': 'https://schema.org',
            '@type': 'BreadcrumbList',
            'itemListElement': [
                {'@type': 'ListItem', 'position': 1, 'name': '홈', 'item': BASE},
                {'@type': 'ListItem', 'position': 2, 'name': '작가별 추천책', 'item': AUTHOR_HUB_URL},
                {'@type': 'ListItem', 'position': 3, 'name': a, 'item': url},
            ],
        },
    ]
    ld = clean_none(ld)
    first_cover = next((book_celebs.get(t, {}).get('coverUrl') for t, _ in ranked
                        if (book_celebs.get(t, {}).get('coverUrl') or '').startswith('http')),
                       OG_SITE)
    page = (
        _author_head(title, desc, url, ld, first_cover)
        + '  <div class="hero">\n'
        '    <h1>그들이 읽은 ' + esc(a) + '의 책</h1>\n'
        '    <p>' + lead + '</p>\n'
        + (('    <p>' + src + '</p>\n') if src else '')
        + (('    <p class="updated">마지막 업데이트 <time datetime="' + updated + '">'
            + date_ko(updated) + '</time></p>\n') if date_ko(updated) else '')
        + '  </div>\n'
        '  <h2>' + esc(a) + '의 책 ' + str(len(ranked)) + '권</h2>\n'
        '  <ol class="ab">\n' + rows + '  </ol>\n'
        '  <h2>그들이 많이 읽은 다른 작가</h2>\n'
        '  <p class="others">' + others_html + ' · <a href="' + AUTHOR_HUB_URL + '">전체 보기 →</a></p>\n'
        + AUTHOR_FOOT +
        '</body>\n'
        '</html>'
    )
    write_if_changed(path, _v2_detail(page, 'ko'))
    author_index.append((a, n_celebs, n_mentions, len(ranked), ranked[0][0], updated))

# 작가·출판사별로 책을 묶는다 (책마다 읽은 사람 수 순) — 작가 목록 카드와 랭킹의 표지 줄에 쓴다.
_v2_by_author, _v2_by_pub = {}, {}
for _t, _bi in book_celebs.items():
    if (_bi.get('author') or '').strip():
        _v2_by_author.setdefault(_bi['author'].strip(), []).append(_t)
    if (_bi.get('publisher') or '').strip():
        _v2_by_pub.setdefault(_bi['publisher'].strip(), []).append(_t)
for _m in (_v2_by_author, _v2_by_pub):
    for _k in _m:
        _m[_k].sort(key=lambda t: (-len(book_celebs[t]['celebs']), title_sort_key(t)))

# 작가 목록 (/author/) — 작가마다 대표작 표지 3권을 세운 카드
_ai_cards = ''.join(
    '      <a class="card" href="' + esc(make_author_url(a)) + '">'
    '<div class="fan">' + ''.join('<span class="cv">' + _v2_cover_img(t) + '</span>'
                                  for t in _v2_by_author.get(a, [])[:3]) + '</div>'
    '<span class="rk">' + str(i + 1) + '</span><h3>' + esc(a) + '</h3>'
    '<p class="meta">' + str(nc) + '명이 읽음 · 책 ' + str(nb) + '권</p>'
    '<p class="au">가장 많이 읽힌 책 『' + esc(top) + '』</p></a>\n'
    for i, (a, nc, _nm, nb, top, _u) in enumerate(author_index)
)
_ai_top = [a for a, *_ in author_index[:3]]
_ai_desc = ('연예인·아이돌이 가장 많이 읽은 작가 ' + str(len(author_index)) + '명. '
            + ', '.join(_ai_top) + ' 등 작가별로 그들이 읽은 책과 추천 이유를 모았어요.')
_ai_ld = clean_none([
    {
        '@context': 'https://schema.org',
        '@type': 'CollectionPage',
        'name': '작가별 연예인 추천책',
        'url': AUTHOR_HUB_URL,
        'inLanguage': 'ko',
        'description': _ai_desc,
        'isPartOf': {'@type': 'WebSite', 'name': '최애의 독서', 'url': BASE},
        'mainEntity': {
            '@type': 'ItemList',
            'name': '연예인이 많이 읽은 작가',
            'numberOfItems': len(author_index),
            'itemListElement': [
                {'@type': 'ListItem', 'position': i + 1, 'name': a, 'url': make_author_url(a)}
                for i, (a, *_r) in enumerate(author_index)
            ],
        },
    },
    {
        '@context': 'https://schema.org',
        '@type': 'BreadcrumbList',
        'itemListElement': [
            {'@type': 'ListItem', 'position': 1, 'name': '홈', 'item': BASE},
            {'@type': 'ListItem', 'position': 2, 'name': '작가별 추천책', 'item': AUTHOR_HUB_URL},
        ],
    },
])
write_if_changed('author/index.html', _v2_page(
    _v2_head_only(_author_head('작가별 연예인 추천책 · 그들이 많이 읽은 작가 ' + str(len(author_index)) + '명',
                               _ai_desc, AUTHOR_HUB_URL, _ai_ld, OG_SITE).split('</head>')[0]),
    'MOST-READ AUTHORS', '그들이 많이 읽은 작가',
    ['그들이 읽었거나 추천한 책을 작가별로 모았어요. 언급이 ' + str(AUTHOR_MIN_MENTIONS)
     + '번 이상인 작가 <strong>' + str(len(author_index)) + '명</strong>이고, 가장 많이 언급된 작가는 '
     + ', '.join(esc(a) for a in _ai_top) + ' 순이에요.'],
    '',
    [('', '작가 목록', '작가를 누르면 그 작가의 책과 읽은 사람을 볼 수 있어요.',
      '      <div class="cards">\n' + _ai_cards + '      </div>\n')],
    BASE + 'en/'))
print(f"✅ /author/ 작가 페이지: {len(author_index)}명 (언급 {AUTHOR_MIN_MENTIONS}번 이상)")

# ── 5.5. /en/ 영문 페이지 생성 ──────────────────────────────────────
# 영문 메타데이터(검수 완료된 `연예인_en`, `도서명_en`)가 있는 행만 노출.
# 자동 제안값(`?` 접두사)은 clean_en()에서 None으로 처리되어 노출되지 않음.

os.makedirs('en', exist_ok=True)
os.makedirs('en/share', exist_ok=True)
os.makedirs('en/share/book', exist_ok=True)

EN_BASE = BASE + 'en/'

EN_GROUP_ROLES = {
    'director', 'actor', 'actress', 'comedian', 'singer', 'producer',
    'writer', 'model', 'mc', 'rapper', 'dj', 'author', 'host',
}
EN_GROUP_RE = re.compile(r'\(([^)]+)\)\s*$')


def en_group_of(name_en):
    """영문명 끝 괄호에서 소속을 꺼낸다. 소속이 아니면 None."""
    m = EN_GROUP_RE.search(name_en or '')
    if not m:
        return None
    # 'Myeong JAEHYUN((BOYNEXTDOOR)' 처럼 괄호가 더 붙은 오타를 흡수한다
    g = m.group(1).strip().strip('()[]').strip()
    if not g or g.lower() in EN_GROUP_ROLES:
        return None
    return g


# 어떤 그룹이 '2명 이상 영문 페이지'를 갖게 되는지 미리 센다 —
# 멤버 페이지에서 그룹 페이지로 이어 주려면 페이지를 만들기 전에 알아야 한다.
_en_group_count = {}
for _n, _i in celebs.items():
    _ne = _i.get('name_en')
    if not _ne or not any(b.get('title_en') for b in _i['books']):
        continue
    _g = en_group_of(_ne)
    if _g:
        _en_group_count[_g] = _en_group_count.get(_g, 0) + 1
EN_GROUPS_WITH_PAGE = {g for g, c in _en_group_count.items() if c >= 2}


# ── 직업(역할) 분류 ─────────────────────────────────────────────────
#
# 영문 페이지가 전부 'kpop idol books' 한 덩어리로 묶여 있었다. 그래서 배우
# 이름으로 검색하면 K-pop 문맥만 남고 K-drama·K-movie 쪽 검색어와는 어디에서도
# 닿지 않았다. 사람마다 직업을 붙여 제목·설명·본문·키워드가 그 직업의 말을 쓰게
# 한다. 직업은 data/roles.json(수기) → 영문명 끝 괄호 표기 → 소속 그룹 →
# bio 문장 순으로 찾고, 끝내 못 찾으면 중립 문구로 돌아간다.

def load_roles():
    path = 'data/roles.json'
    if not os.path.exists(path):
        return {}
    try:
        with open(path, encoding='utf-8') as f:
            d = json.load(f)
        out = {}
        for k, v in (d.get('roles') or {}).items():
            if isinstance(v, str):
                v = [v]
            v = [str(r).strip().lower() for r in (v or []) if str(r).strip()]
            if v:
                out[k] = v
        return out
    except Exception as e:
        print(f"⚠️ roles.json 로드 실패: {e}")
        return {}


ROLES_MANUAL = load_roles()

# 역할별 표기와 검색어. hub가 있는 역할은 /en/category/ 모아보기를 만든다.
EN_ROLE_INFO = {
    'actor': {
        'label': 'Korean actor',
        'line': 'Korean actor — K-drama and K-movie',
        'hub': 'k-drama-actors',
        'hub_name': 'K-Drama & K-Movie Actors',
        'hub_lower': 'K-drama and K-movie actors',
        'kw': ['korean actor books', 'k-drama actor books', 'k-drama star reading list',
               'k-movie actor books', 'korean drama books', 'what korean actors read'],
    },
    'idol': {
        'label': 'K-pop idol',
        'line': 'K-pop idol — Korean music',
        'hub': 'kpop-idols',
        'hub_name': 'K-Pop Idols',
        'hub_lower': 'K-pop idols',
        'kw': ['kpop idol books', 'what kpop idols read', 'korean idol reading list',
               'kpop star books', 'kpop idol book recommendations'],
    },
    'musician': {
        'label': 'Korean musician',
        'line': 'Korean musician',
        'hub': 'korean-musicians',
        'hub_name': 'Korean Musicians',
        'hub_lower': 'Korean musicians',
        'kw': ['korean musician books', 'korean singer books', 'k-music reading list',
               'korean singer songwriter books'],
    },
    'rapper': {
        'label': 'Korean rapper',
        'line': 'Korean rapper — K-hip-hop',
        'hub': 'korean-rappers',
        'hub_name': 'Korean Rappers',
        'hub_lower': 'Korean rappers',
        'kw': ['korean rapper books', 'k-hip-hop reading list', 'korean hip hop books'],
    },
    'director': {
        'label': 'Korean film director',
        'line': 'Korean film director — K-movie',
        'hub': 'korean-directors',
        'hub_name': 'Korean Film Directors',
        'hub_lower': 'Korean film directors',
        'kw': ['korean director books', 'k-movie director reading list',
               'korean film director book recommendations', 'korean cinema books'],
    },
    'comedian': {
        'label': 'Korean comedian',
        'line': 'Korean comedian — variety and stand-up',
        'hub': '',
        'hub_name': 'Korean Comedians',
        'kw': ['korean comedian books', 'korean variety star books'],
    },
    'host': {
        'label': 'Korean TV host',
        'line': 'Korean TV host and announcer',
        'hub': '',
        'hub_name': 'Korean TV Hosts',
        'kw': ['korean tv host books', 'korean announcer books', 'korean broadcaster reading list'],
    },
    'model': {
        'label': 'Korean model',
        'line': 'Korean model',
        'hub': '',
        'hub_name': 'Korean Models',
        'kw': ['korean model books', 'korean fashion model reading list'],
    },
    'dancer': {
        'label': 'Korean dancer',
        'line': 'Korean dancer and choreographer',
        'hub': '',
        'hub_name': 'Korean Dancers',
        'kw': ['korean dancer books', 'k-pop choreographer reading list'],
    },
    'athlete': {
        'label': 'Korean athlete',
        'line': 'Korean athlete',
        'hub': '',
        'hub_name': 'Korean Athletes',
        'kw': ['korean athlete books', 'korean sports star reading list'],
    },
    'gamer': {
        'label': 'Korean pro gamer',
        'line': 'Korean pro gamer — esports',
        'hub': '',
        'hub_name': 'Korean Pro Gamers',
        'kw': ['korean pro gamer books', 'esports player reading list'],
    },
    'writer': {
        'label': 'Korean writer',
        'line': 'Korean writer',
        'hub': '',
        'hub_name': 'Korean Writers',
        'kw': ['korean writer books', 'korean lyricist reading list'],
    },
    'creator': {
        'label': 'Korean creator',
        'line': 'Korean YouTuber and creator',
        'hub': '',
        'hub_name': 'Korean Creators',
        'kw': ['korean youtuber books', 'korean creator reading list'],
    },
    'chef': {
        'label': 'Korean chef',
        'line': 'Korean chef',
        'hub': '',
        'hub_name': 'Korean Chefs',
        'kw': ['korean chef books', 'korean cook reading list'],
    },
}

# 영문명 끝 괄호가 소속이 아니라 직업일 때 ("Hong Sang-soo (director)")
EN_ROLE_ALIAS = {
    'actor': 'actor', 'actress': 'actor', 'director': 'director',
    'comedian': 'comedian', 'singer': 'musician', 'producer': 'musician',
    'dj': 'musician', 'rapper': 'rapper', 'writer': 'writer', 'author': 'writer',
    'model': 'model', 'mc': 'host', 'host': 'host',
}

# bio 문장에서 직업을 읽는다. 위에 있는 말이 먼저다 (배우 겸 가수면 배우).
EN_BIO_ROLE_HINTS = [
    ('배우', 'actor'), ('영화감독', 'director'), ('감독', 'director'),
    ('프로게이머', 'gamer'), ('코미디언', 'comedian'), ('개그맨', 'comedian'),
    ('개그우먼', 'comedian'), ('아나운서', 'host'), ('방송인', 'host'),
    ('모델', 'model'), ('무용가', 'dancer'), ('안무가', 'dancer'),
    ('소설가', 'writer'), ('작사가', 'writer'), ('작가', 'writer'),
    ('셰프', 'chef'), ('요리연구가', 'chef'),
    ('래퍼', 'rapper'), ('아이돌', 'idol'), ('그룹', 'idol'),
    ('싱어송라이터', 'musician'), ('가수', 'musician'), ('피아니스트', 'musician'),
    ('actress', 'actor'), ('actor', 'actor'), ('film director', 'director'),
    ('comedian', 'comedian'), ('announcer', 'host'), ('television host', 'host'),
    ('model', 'model'), ('novelist', 'writer'), ('lyricist', 'writer'),
    ('rapper', 'rapper'), ('idol group', 'idol'), ('girl group', 'idol'),
    ('boy group', 'idol'), ('singer', 'musician'), ('pianist', 'musician'),
]


def en_roles_of(name_ko, name_en):
    """['actor', 'idol'] 처럼 역할 목록을 돌려준다. 맨 앞이 대표 역할."""
    roles = []

    def add(r):
        if r and r in EN_ROLE_INFO and r not in roles:
            roles.append(r)

    for r in ROLES_MANUAL.get(name_ko, []):
        add(r)

    _ne = plain_en(name_en)
    m = EN_GROUP_RE.search(_ne)
    if m:
        add(EN_ROLE_ALIAS.get(m.group(1).strip().strip('()[]').strip().lower()))
    if en_group_of(_ne):
        add('idol')

    bio = (get_bio(name_ko, 'ko') + ' ' + get_bio(name_ko, 'en')).lower()
    if bio.strip():
        for kw, r in EN_BIO_ROLE_HINTS:
            if kw in bio:
                add(r)
    return roles


def en_role_label(roles):
    """대표 역할의 영문 표기. 못 찾으면 중립 문구."""
    return EN_ROLE_INFO[roles[0]]['label'] if roles else 'Korean celebrity'


# 이름 표기 흔들림 — 검색창에는 하이픈 없이 치는 사람이 더 많다.
# "Moon Chae-won" → "Moon Chae Won", "Moon Chaewon"

def en_name_variants(name_en):
    base = EN_GROUP_RE.sub('', plain_en(name_en)).strip()
    if '-' not in base:
        return []
    spaced = re.sub(r'-([A-Za-z])', lambda m: ' ' + m.group(1).upper(), base)
    joined = re.sub(r'-([A-Za-z])', lambda m: m.group(1).lower(), base)
    out = []
    for v in (spaced, joined):
        v = v.strip()
        if v and v != base and v not in out:
            out.append(v)
    return out


# 사람 페이지를 만들기 전에 모아 둔다 — 모아보기 페이지가 생길 역할을
# 미리 알아야 사람 페이지에서 그리로 이어 줄 수 있다.
EN_ROLES_BY_NAME = {}
_en_role_count = {}
for _n, _i in celebs.items():
    _ne = _i.get('name_en')
    if not _ne or not any(b.get('title_en') for b in _i['books']):
        continue
    _rs = en_roles_of(_n, _ne)
    EN_ROLES_BY_NAME[_n] = _rs
    if _rs:
        _en_role_count[_rs[0]] = _en_role_count.get(_rs[0], 0) + 1

# 5명은 모여야 모아보기 한 장이 된다
EN_ROLE_HUBS = {r for r, c in _en_role_count.items()
                if c >= 5 and EN_ROLE_INFO[r]['hub']}
print('✅ 직업 분류:', ', '.join(f'{r} {c}' for r, c in
                              sorted(_en_role_count.items(), key=lambda kv: -kv[1])),
      f"| 미분류 {sum(1 for v in EN_ROLES_BY_NAME.values() if not v)}명")

# ── 5.46. /recommend/actor.html · musician.html — 직업별 추천책 모음 (한국어) ──
# "배우 추천책", "가수 추천책"처럼 직업으로 찾는 검색어용. 직업은 영문 페이지와 같은
# 분류(data/roles.json → 소속 그룹 → 소개글)를 쓴다. 아이돌은 아이돌 모음이 따로 있으므로
# 가수 모음에서는 뺀다.
KO_ROLES_BY_NAME = {n: en_roles_of(n, i.get('name_en') or '') for n, i in celebs.items()}
# 배우: 대표 직업이 배우이거나, 아이돌이면서 배우로도 활동하는 사람 (셰프·방송인의 단역 출연은 뺀다)
actor_names = sorted((n for n, r in KO_ROLES_BY_NAME.items()
                      if r and (r[0] == 'actor' or (r[0] == 'idol' and 'actor' in r))),
                     key=lambda x: x.lower())
musician_names = sorted((n for n, r in KO_ROLES_BY_NAME.items()
                         if r and r[0] in ('musician', 'rapper') and not is_idol(n)),
                        key=lambda x: x.lower())

# ── 다독 순위 탭 (전체·아이돌·가수·배우) ────────────────────────────
# 첫 화면과 랭킹 페이지의 '책을 많이 읽은 사람' 순위를 직업별로도 보여 준다.
# 겸업이면 해당하는 탭 모두에 나온다. 가수는 아이돌이 아닌 가수·래퍼.
# 예외는 data/roles.json의 rank_tabs에 적는다.
RANK_TABS = [('all', '전체', 'All'), ('idol', '아이돌', 'Idols'),
             ('singer', '가수', 'Singers'), ('actor', '배우', 'Actors')]


def load_rank_overrides():
    try:
        with open('data/roles.json', encoding='utf-8') as f:
            return json.load(f).get('rank_tabs') or {}
    except Exception as e:
        print(f"⚠️ rank_tabs 로드 실패: {e}")
        return {}


RANK_OVERRIDES = load_rank_overrides()


def rank_tabs_of(name):
    if name in RANK_OVERRIDES:
        return RANK_OVERRIDES[name]
    roles = KO_ROLES_BY_NAME.get(name) or []
    tabs = []
    if 'idol' in roles:
        tabs.append('idol')
    elif 'musician' in roles or 'rapper' in roles:
        tabs.append('singer')
    if 'actor' in roles:
        tabs.append('actor')
    return tabs


def rank_top(ordered, tab, limit):
    """이미 순서대로 놓인 이름에서 해당 탭의 앞 limit명."""
    return [n for n in ordered if tab == 'all' or tab in rank_tabs_of(n)][:limit]


def rank_tab_buttons(en=False):
    return ('<div class="rank-tabs tabs" role="group" aria-label="' + ('Category' if en else '분류') + '">'
            + ''.join('<button type="button" data-rank-tab="' + key + '" aria-pressed="' + ('true' if key == 'all' else 'false')
                      + '"' + (' class="on"' if key == 'all' else '') + '>' + (label_en if en else label) + '</button>'
                      for key, label, label_en in RANK_TABS)
            + '</div>\n')


# 정적 목록(랭킹·영문 첫 화면)의 탭 전환
RANK_TAB_SCRIPT = (
    '<script>document.querySelectorAll("[data-rank-tab]").forEach(function (b) {\n'
    '  b.addEventListener("click", function () {\n'
    '    var box = b.closest("section");\n'
    '    box.querySelectorAll("[data-rank-tab]").forEach(function (x) {\n'
    '      x.classList.toggle("on", x === b); x.setAttribute("aria-pressed", x === b); });\n'
    '    box.querySelectorAll("[data-rank-panel]").forEach(function (p) {\n'
    '      p.hidden = p.dataset.rankPanel !== b.dataset.rankTab; });\n'
    '  });\n'
    '});</script>\n')


def rank_panels(render, ordered, limit, en=False):
    return rank_tab_buttons(en) + ''.join(
        '<div data-rank-panel="' + key + '"' + ('' if key == 'all' else ' hidden') + '>\n'
        + render(rank_top(ordered, key, limit)) + '</div>\n'
        for key, _label, _label_en in RANK_TABS) + RANK_TAB_SCRIPT


# 한국어 첫 화면은 브라우저가 data.json으로 순위를 그리므로 분류만 심어 준다
with open('index.html', 'r', encoding='utf-8') as f:
    _idx = f.read()
_tab_map = {n: rank_tabs_of(n) for n in sorted(celebs)}
_idx = re.sub(r'/\* rank-tabs:start \*/.*?/\* rank-tabs:end \*/',
              lambda m: '/* rank-tabs:start */' + json.dumps(
                  {n: t for n, t in _tab_map.items() if t}, ensure_ascii=False,
                  separators=(',', ':')).replace('</', '<\\/') + '/* rank-tabs:end */',
              _idx, flags=re.S)
write_if_changed('index.html', _idx)

for _url, _path, _label, _names, _who, _example in (
    (ACTOR_HUB_URL, 'recommend/actor.html', '배우', actor_names,
     '드라마·영화 배우', '촬영장에서 읽은 책, 배역을 준비하며 읽은 책'),
    (MUSICIAN_HUB_URL, 'recommend/musician.html', '가수', musician_names,
     '가수·싱어송라이터·뮤지션', '가사를 쓰며 영향을 받은 책, 공연장 가는 길에 읽은 책'),
):
    _ranked = _hub_books(_names)
    _picks = [t for t, _ in _ranked[:3]]
    _hub_page(
        _url, _path,
        _label + ' 추천책 모음 · ' + _label + '들이 읽은 책 ' + str(len(_ranked)) + '권',
        _label + ' 추천책 한눈에 보기. ' + _who + ' ' + str(len(_names)) + '명이 읽고 추천한 책 '
        + str(len(_ranked)) + '권' + ((' — ' + ', '.join(_picks)) if _picks else '')
        + '. 여러 ' + _label + '가 함께 추천한 책부터 출처와 함께 정리했어요.',
        _label + ' 읽은 책 모음',
        [_who + ' <strong>' + str(len(_names)) + '명</strong>이 인터뷰·방송·SNS에서 읽었다고 밝히거나 '
         '언급한 책 <strong>' + str(len(_ranked)) + '권</strong>을 모았어요.',
         '지금 ' + _label + '들이 가장 많이 고른 책은 ' + ', '.join('『' + esc(t) + '』' for t in _picks)
         + ' 순이에요. ' + _example + '까지 출처 링크와 함께 볼 수 있어요.'],
        _ranked, _label + '가 가장 많이 읽은 책',
        _names, '책을 읽은 ' + _label + ' ' + str(len(_names)) + '명',
        [],
        [(_label + '가 읽은 책은 어떤 기준으로 모았나요?',
          _label + '가 직접 추천한 책은 물론, 방송·인터뷰·유튜브·SNS에서 읽었다고 말하거나 언급한 책, '
          '화보나 일상 사진에 포착된 책까지 출처와 함께 모았어요. 본인이 쓴 책이나 출연작의 원작은 넣지 않아요.'),
         (_label + '가 가장 많이 읽은 책은 무엇인가요?',
          ('지금 기준으로 ' + ', '.join(_picks) + ' 순으로 많이 언급됐어요.') if _picks else '아직 집계 중이에요.')],
    )
print(f"✅ /recommend/ 직업별 모음: 배우 {len(actor_names)}명, 가수 {len(musician_names)}명")

en_celeb_pages = []   # [(slug, name_en, name_ko)]
en_book_pages  = []   # [(slug, title_en, title_ko)]

# 영문 페이지가 노출될 책 제목 set (≥2 셀럽 + title_en 검수 완료)
en_books_with_pages = {t for t in book_title_en.keys() if t in books_with_pages}

# 영문 페이지가 생기는 셀럽 (영문명 + 영문 제목 있는 책 1권 이상) — 영문 이름 순.
# 다른 셀럽으로 잇는 링크(함께 추천·취향 겹침·이전/다음)를 영문 페이지끼리 걸기 위해 먼저 센다.
en_celeb_order = sorted(
    (n for n, i in celebs.items()
     if i.get('name_en') and any(b.get('title_en') for b in i['books'])),
    key=lambda n: plain_en(celebs[n]['name_en']).lower())
en_celeb_pos = {n: k for k, n in enumerate(en_celeb_order)}


def date_en(iso):
    """'2026-11-18' → 'Nov 18, 2026'. 못 읽으면 ''."""
    try:
        d = datetime.date.fromisoformat((iso or '')[:10])
    except ValueError:
        return ''
    return d.strftime('%b ') + str(d.day) + d.strftime(', %Y')


def source_summary_en(urls):
    """출처 종류별 건수 — 'Sources: 5 on YouTube, 3 on social media, ...'"""
    kinds = {}
    for u in urls:
        k = source_kind(u)
        if k:
            kinds[k] = kinds.get(k, 0) + 1
    labels = [('유튜브', 'on YouTube'), ('SNS', 'on social media'),
              ('기사·방송 등', 'in articles and broadcasts')]
    parts = [str(kinds[k]) + ' ' + lab for k, lab in labels if k in kinds]
    return ('Sources: ' + ', '.join(parts) + '.') if parts else ''


def en_celeb_display(n):
    """셀럽 표시 이름 — 영문명이 있으면 영문, 없으면 한국어."""
    return plain_en(celebs[n]['name_en']) if celebs[n].get('name_en') else n


def en_celeb_link(n, cls=''):
    """다른 셀럽 링크 — 영문 페이지가 있으면 그쪽, 없으면 한국어 페이지."""
    c = (' class="' + cls + '"') if cls else ''
    if n in en_celeb_pos:
        return ('<a' + c + ' href="' + esc(make_en_celeb_url(celebs[n]['name_en'])) + '">'
                + esc(plain_en(celebs[n]['name_en'])) + '</a>')
    return '<a' + c + ' href="' + esc(make_celeb_url(n)) + '" hreflang="ko">' + esc(n) + '</a>'


for name, info in celebs.items():
    name_en = info.get('name_en')
    if not name_en:
        continue

    # 영문 제목이 있는 책만 노출
    en_books = [b for b in info['books'] if b.get('title_en')]
    if not en_books:
        continue

    slug = safe_en_filename(name_en)
    en_celeb_pages.append((slug, name_en, name))

    # 책 제목·저자에 직역 표시(*)가 있으면 각주를 단다.
    # 인물 영문명의 *는 각주 대상이 아니다.
    en_show_tr_note = has_auto_translated(
        *[b.get('title_en') for b in en_books],
        *[b.get('author_en') for b in en_books],
    )

    # 2명 이상 영문 페이지가 있는 그룹이면 그룹 모아보기로 이어 준다
    _g = en_group_of(name_en)
    _en_group = _g if _g in EN_GROUPS_WITH_PAGE else None

    # 직업과 이름 표기 흔들림 — 이 페이지가 K-pop 말고 어떤 말로 검색되어야
    # 하는지를 정한다. 배우면 K-drama·K-movie 쪽 말을 쓴다.
    _roles     = EN_ROLES_BY_NAME.get(name) or en_roles_of(name, name_en)
    _role_lbl  = en_role_label(_roles)
    _role_hub  = next((r for r in _roles if r in EN_ROLE_HUBS), None)
    _name_pl   = plain_en(name_en)
    _variants  = en_name_variants(name_en)

    page_url = make_en_celeb_url(name_en)
    ko_url   = make_celeb_url(name)
    img      = info['img']
    # 공유 미리보기는 영문 리딩 리스트 카드 (tools/make_og.py). 아직 없으면 셀럽 사진.
    _og_img, _og_w, _og_h = og_card(name, 'en') or (img, 600, 600)
    n        = len(en_books)

    # 책 행 (영문 제목 + 한국어 원제 부기)
    rows = ''
    en_spine_html = ''
    en_cover_tiles = []
    en_taste_refs = {}
    # 영문 페이지는 영문 제목 알파벳 순
    en_list_books = sorted(en_books, key=lambda x: title_sort_key(plain_en(x['title_en'])))
    en_new_items = []
    for i, b in enumerate(en_list_books):
        # 알라딘 상품 URL (CSV의 &amp; 디코드)
        aladin_url = ''
        raw_link = b.get('link') or ''
        if raw_link.startswith('http') and not raw_link.lower().rstrip().endswith(
            ('.jpg', '.jpeg', '.png', '.gif', '.webp', '.bmp')
        ):
            aladin_url = esc(html.unescape(raw_link))

        _added = new_book_date(name, b['title'])

        # 검색 결과 요약에 그대로 실리는 자리라 직역 표시(*)는 떼고 저자까지 넣는다
        t_plain = plain_en(b['title_en'])
        a_plain = plain_en(b.get('author_en') or b['author'])
        alt_text = t_plain + (' by ' + a_plain if a_plain else '') + ' — book cover'
        if b['coverUrl'] and b['coverUrl'].startswith('http'):
            cover_inner = ('<img src="' + esc(b['coverUrl']) + '" alt="' + esc(alt_text)
                           + '" loading="lazy">')
        else:
            cover_inner = '<div class="rl-no-cover">📕</div>'
        _cover_badge = cover_new_badge(_added)
        if aladin_url:
            cover_html = ('<a class="rl-cover" href="' + aladin_url
                          + '" rel="nofollow noopener noreferrer" target="_blank" '
                          'aria-label="' + esc(t_plain) + ' — buy or read more">'
                          + _cover_badge + cover_inner + '</a>')
        else:
            cover_html = '<div class="rl-cover">' + _cover_badge + cover_inner + '</div>'

        if aladin_url:
            t_html = ('<a href="' + aladin_url
                      + '" rel="nofollow noopener noreferrer" target="_blank">'
                      + esc(b['title_en']) + '</a>')
        else:
            t_html = esc(b['title_en'])
        # 영어 제목 | 원제 (한국어) — 해외 독자는 영어 다음으로 원제를 보고 원서를 찾는다
        _orig = en_original(b['title'], b['author'], b['title_en'])
        if _orig:
            t_html += ' <span style="color:#666">| ' + lang_span(_orig) + '</span>'
        t_html += ' <span style="color:#888;font-size:12px;font-weight:400">(' + esc(b['title']) + ')</span>'

        a_en = b.get('author_en')
        author_text = esc(a_en) if a_en else esc(b['author'])
        _nat = en_author_native(b['author'], a_en)
        if _nat:
            author_text += ' <span style="color:#888">(' + lang_span(_nat) + ')</span>'

        # 책 정보(예스24) · 출처 — 한국어 페이지와 같은 자리. 한국 서점으로 가니 툴팁에 밝힌다.
        # 출처가 URL이 아닌 글이면 'Source: 글' 로 그대로 보여준다.
        src_html = ('<a class="rl-source" href="' + esc(yes24_book_url(b['title'], raw_link, b['coverUrl']))
                    + '" rel="nofollow noopener noreferrer" target="_blank" '
                    'title="View on YES24 (Korean bookstore)">📖 Book details · YES24</a>')
        _src = (b['source'] or '').strip()
        if _src.startswith('http'):
            src_html += ' ' + source_button(_src, '🔗 Source', 'en')
        elif _src:
            src_html += ' <span class="rl-source-text">Source: ' + esc(_src) + '</span>'

        # 함께 추천한 다른 셀럽 — 한국어 페이지의 '👥 이 책을 읽은 다른 셀럽'과 같은 자리
        en_shared_html = ''
        _bt = b['title'].strip()
        if _bt in books_with_pages:
            _others = [c for c in book_celebs[_bt]['celebs'] if c != name]
            if _others:
                _en_bslug = (safe_en_filename(book_title_en[_bt])
                             if _bt in book_title_en else '')
                en_shared_html = (
                    '        <div class="rl-shared"><span class="rl-shared-label">👥 Also read by '
                    + str(len(_others)) + ':</span> '
                    + ''.join(en_celeb_link(c, 'rl-celeb-chip') for c in _others)
                    + ((' <a class="rl-book-link" href="' + EN_BASE + 'share/book/' + _en_bslug
                        + '.html">All Readers →</a>') if _en_bslug else '')
                    + '</div>\n')

        # 책등 한 칸 — 한국어 페이지와 같은 규칙. 예스24 책등이 있으면 그 이미지를,
        # 없으면 표지 대표색으로 칠한 색 책등을 쓴다. 제목은 영문으로 적는다.
        _sp_url = spine_image_url(b['title'], b['coverUrl'])
        _sp_color, _sp_light = spine_color(b['title'], b['coverUrl'])
        _sp_inner = (
            '<span class="sp-t"><i>' + esc(spine_title(t_plain)) + '</i></span>'
            + ('<img class="sp-i" src="' + esc(_sp_url) + '" alt="" loading="lazy" '
               'referrerpolicy="no-referrer"' + SPINE_IMG_GUARD + '>'
               if _sp_url else '')
        )
        _sp_style = ('--c:' + _sp_color
                     + ';--w:' + str(spine_width(b['title'])) + 'px'
                     + ';--fs:' + str(spine_font_size(spine_title(t_plain))) + 'px')
        _sp_cls = ('sp' if _sp_url else 'sp no-img') + (' sp-light' if _sp_light else '')
        en_spine_html += ('    <a class="' + _sp_cls + '" style="' + _sp_style + '" href="#b' + str(i+1)
                          + '" title="' + esc(t_plain) + '">' + _sp_inner + '</a>\n')
        en_cover_tiles.append(cover_tile(t_plain, b['coverUrl'], 'b' + str(i+1), _added, alt_text))
        en_taste_refs[b['title']] = ('b' + str(i+1), t_plain, b['coverUrl'])

        _card = (
            '    <li class="rl-item" id="b' + str(i+1) + '">\n'
            '      <span class="rl-num">' + str(i+1) + '</span>\n'
            '      ' + cover_html + '\n'
            '      <div class="rl-meta">\n'
            '        <div class="rl-title">' + t_html + '</div>\n'
            + (('        <div class="rl-byline">' + author_text + '</div>\n') if author_text else '')
            + (('        <p class="rl-blurb">' + esc(get_blurb(b['title'], 'en')) + '</p>\n')
               if get_blurb(b['title'], 'en') else '')
            + (('        <p class="rl-comment">' + esc(b['comment_en']) + '</p>\n') if b.get('comment_en') else '')
            + (('        ' + src_html + '\n') if src_html else '')
            + '        ' + heart_btn_html(book_heart_key(b['title']), 'Heart this book', small=True) + '\n'
            + en_shared_html
            + '      </div>\n'
            '    </li>\n'
        )
        rows += _card
        if _added:
            en_new_items.append((_added, new_tile(i + 1, t_plain, b['coverUrl'], alt_text)))

    # 제목에 이름을 세 번 넣으면 구글이 키워드 반복으로 보고 제목을 갈아치운다.
    # 한 번만 쓰고, 검색어와 맞닿는 말(reading list · books)만 남긴다.
    # 해외 검색어는 "rm book list", "books rm has read" 꼴이 많다
    title_text = _name_pl + ' Book List: ' + str(n) + ' Book' + ('s' if n != 1 else '') + ' Read & Recommended'

    # 설명도 이름 한 번. 대신 실제 책 제목 세 권을 넣는다 —
    # 구글이 meta description을 버리고 본문에서 목록을 긁어가던 자리를
    # 사람이 읽을 만한 문장으로 채운다.
    def _desc(k):
        # 영어권 검색자가 알아보는 제목(공식 영문판)을 앞에 둔다.
        # 직역(*)이나 원서 언어 제목(Drei Geschichten…)은 뒤로 미룬다.
        _ranked = sorted(en_books, key=lambda b: (
            (b.get('title_en') or '').rstrip().endswith('*'),
            bool(EN_FOREIGN_RE.search(plain_en(b.get('title_en'))))))
        picks = [plain_en(b['title_en']) for b in _ranked[:k] if b.get('title_en')]
        picks = [t for t in picks if t]
        if len(picks) >= 2:
            txt = ', '.join(picks[:-1]) + ' and ' + picks[-1]
        else:
            txt = picks[0] if picks else ''
        return (_role_lbl + ' ' + _name_pl + ' has read ' + str(n) + ' book'
                + ('s' if n != 1 else '')
                + ((', including ' + txt) if txt else '')
                + ('. Find out what your bias reads — full list with the interview, YouTube or SNS source for each.'
                   if 'idol' in _roles else
                   '. Full reading list with the interview, YouTube or SNS source for each.'))

    # 검색 결과에 잘리지 않게 165자 안쪽으로. 제목이 길면 권수를 줄인다.
    desc_text = _desc(3)
    for _k in (2, 1, 0):
        if len(desc_text) <= 165:
            break
        desc_text = _desc(_k)

    _picks_all = [plain_en(b['title_en']) for b in en_books if b.get('title_en')]
    _picks_all = [t for t in _picks_all if t]
    _picks = _picks_all[:5]
    if len(_picks) >= 2:
        _picks_txt = ', '.join(_picks[:-1]) + ' and ' + _picks[-1]
    else:
        _picks_txt = _picks[0] if _picks else ''
    if len(_picks_all) > 5:
        _picks_txt += ', and ' + str(len(_picks_all) - 5) + ' more'

    en_faq_items = []
    if _picks_txt:
        en_faq_items.append((
            'What books does ' + _name_pl + ' recommend?',
            _name_pl + "'s book recommendations in this archive: " + _picks_txt
            + '. Every book on this page is linked to the interview, YouTube video, SNS post '
              'or photo where it came up.'))
    en_faq_items.append((
        'How many books has ' + _name_pl + ' read?',
        _name_pl + ' has ' + str(n) + ' book' + ('s' if n != 1 else '')
        + ' recorded here so far, read or recommended in public Korean-language sources. '
          'The list grows whenever a new book mention turns up.'))
    en_faq_items.append((
        'Where do these ' + _name_pl + ' book recommendations come from?',
        'Book recommendations are only part of it. This reading list also includes books '
        + _name_pl + ' said they were reading or mentioned in interviews, YouTube clips, variety '
        'shows, fan-cafe posts and SNS, as well as books spotted in photo shoots and everyday photos. '
        'Books ' + _name_pl + ' wrote, and the original books behind works they starred in, are left out. '
        'Everything comes from public sources, and each entry keeps its link so you can check it yourself.'))

    # 자주 등장한 작가 — 한국어 페이지 '📝 책 취향'과 같은 요약
    _en_auth = {}
    for b in en_books:
        a = plain_en(b.get('author_en') or b['author'])
        if a:
            _en_auth[a] = _en_auth.get(a, 0) + 1
    _top_auth = sorted(((a, c) for a, c in _en_auth.items() if c >= 2),
                       key=lambda x: (-x[1], x[0]))[:3]
    en_taste_html = ''
    if _top_auth and not (TASTE.get(name) or {}).get('authors'):
        en_taste_html = (
            '  <section>\n'
            '    <h2>📝 ' + esc(_name_pl) + "'s reading taste</h2>\n"
            '    <p>Authors that come up most often in ' + esc(_name_pl) + "'s list: "
            + ', '.join(esc(a) + ' (' + str(c) + ' books)' for a, c in _top_auth)
            + '.</p>\n'
            '  </section>\n')

    # 책 취향이 겹치는 셀럽 — 공통 도서 수 순, 최대 12명
    _rel = {}
    for b in en_books:
        for o in book_celebs.get(b['title'].strip(), {}).get('celebs', []):
            if o != name:
                _rel.setdefault(o, []).append(b)
    _rel_sorted = sorted(_rel.items(), key=lambda x: (-len(x[1]), x[0]))[:12]
    en_related_html = ''
    if _rel_sorted:
        en_related_html = (
            '  <section class="related-celebs">\n'
            '    <h2>🤝 Celebrities with similar reading taste</h2>\n'
            '    <p class="muted">They recommended some of the same books. The number is how many books they share.</p>\n'
            '    <div class="related-celeb-list">\n'
            + ''.join('      ' + en_celeb_link(o, 'related-celeb')[:-4]
                      + ' <span class="rc-count">' + str(len(bs)) + '</span></a>\n'
                      for o, bs in _rel_sorted)
            + '    </div>\n'
            '  </section>\n')

    # 이전/다음 셀럽 (영문 이름 순)
    _k = en_celeb_pos[name]
    _pl = []
    if _k > 0:
        _pn = en_celeb_order[_k - 1]
        _pl.append('      <a class="pager-link pager-prev" rel="prev" href="'
                   + esc(make_en_celeb_url(celebs[_pn]['name_en'])) + '">← '
                   + esc(plain_en(celebs[_pn]['name_en'])) + "'s books</a>")
    if _k < len(en_celeb_order) - 1:
        _nn = en_celeb_order[_k + 1]
        _pl.append('      <a class="pager-link pager-next" rel="next" href="'
                   + esc(make_en_celeb_url(celebs[_nn]['name_en'])) + '">'
                   + esc(plain_en(celebs[_nn]['name_en'])) + "'s books →</a>")
    en_pager_html = (('  <nav class="celeb-pager" aria-label="Browse celebrities">\n'
                      + '\n'.join(_pl) + '\n  </nav>\n') if _pl else '')

    # ── 한눈에 보기 + FAQ 확장 ──────────────────────────────────────
    # 대표 도서 3권: 공식 영문판이 있는 책(영어권 독자가 알아보는 제목)을 앞에 두고,
    # 그 안에서는 여러 셀럽이 함께 고른 책부터.
    _rank = sorted(en_books, key=lambda b: (
        is_auto_translated(b['title_en']),
        -len(book_celebs.get(b['title'].strip(), {}).get('celebs', [])),
        title_sort_key(plain_en(b['title_en']))))
    _top3 = [t for t in (plain_en(b['title_en']) for b in _rank[:3]) if t]
    _n_official = sum(1 for b in en_books if not is_auto_translated(b['title_en']))
    _src_en = source_summary_en(b.get('source') for b in en_books)
    _up_iso = celeb_page_lastmod('en/share/' + slug + '.html', name)[:10]
    _up_en = date_en(_up_iso)
    _auth_txt = ', '.join(a + ' (' + str(c) + ' books)' for a, c in _top_auth)

    _glance = []
    if _top3:
        _glance.append(('Top picks', esc(', '.join(_top3))))
    if _top_auth:
        _glance.append(('Most-read authors', esc(_auth_txt)))
    _glance.append(('English editions', str(_n_official) + ' of ' + str(n)
                    + ' books have a published English edition'))
    if _src_en:
        _glance.append(('Sources', esc(_src_en.replace('Sources: ', '', 1).rstrip('.'))))
    if _up_en:
        _glance.append(('Last updated', '<time datetime="' + esc(_up_iso) + '">'
                        + esc(_up_en) + '</time>'))
    en_glance_html = (
        '    <dl class="glance">\n'
        + ''.join('      <div><dt>' + k + '</dt><dd>' + v + '</dd></div>\n' for k, v in _glance)
        + '    </dl>\n')
    en_bias_html = (
        '    <p class="bias-line">Looking for your bias\'s reading list? Every book here was read or '
        'recommended by ' + esc(_name_pl) + ', each with a source you can open.</p>\n'
        if 'idol' in _roles else '')

    # 가장 최근에 들어온 책 (같은 날 들어온 책은 함께, 최대 3권)
    _dated = [(_new_book_dates.get((name, b['title'].strip())) or '', b) for b in en_books]
    _dated = [(d, b) for d, b in _dated if d]
    if _dated:
        _last_d = max(d for d, _b in _dated)
        _last_t = [plain_en(b['title_en']) for d, b in _dated if d == _last_d][:3]
        if _last_t and date_en(_last_d):
            en_faq_items.append((
                'What is the latest book added to ' + _name_pl + "'s list?",
                'The most recent addition' + ('s' if len(_last_t) > 1 else '') + ' (' + date_en(_last_d)
                + '): ' + ', '.join(_last_t) + '. New mentions are added as they turn up in '
                'interviews, videos and posts.'))
    if _top_auth:
        en_faq_items.append((
            'Which authors does ' + _name_pl + ' read most?',
            'The authors who come up most often in ' + _name_pl + "'s list: " + _auth_txt + '.'))
    en_faq_items.append((
        'Are ' + _name_pl + "'s books available in English?",
        str(_n_official) + ' of the ' + str(n) + ' books on this list have a published English '
        'edition. For the rest, the title is machine-translated (marked with an asterisk) and the '
        'Korean original is shown next to it so you can search for it directly.'))
    if _rel_sorted:
        en_faq_items.append((
            'Who has a similar reading taste to ' + _name_pl + '?',
            'Celebrities who share the most books with ' + _name_pl + ': '
            + '; '.join(en_celeb_display(o) + ' — ' + str(len(bs)) + ' shared books'
                        for o, bs in _rel_sorted[:3]) + '.'))
    if 'idol' in _roles and _top3:
        en_faq_items.append((
            'What should I read if ' + _name_pl + ' is my bias?',
            'Good places to start: ' + ', '.join(_top3) + '. Books with a published English '
            'edition are listed first, and the full list with sources is on this page.'))

    en_faq_html = ''.join(
        '    <div class="pfaq-q">\n'
        '      <h3>' + esc(q) + '</h3>\n'
        '      <p>' + esc(a) + '</p>\n'
        '    </div>\n'
        for q, a in en_faq_items)
    en_faq_ld = {
        '@context': 'https://schema.org',
        '@type': 'FAQPage',
        'mainEntity': [
            {'@type': 'Question', 'name': q,
             'acceptedAnswer': {'@type': 'Answer', 'text': a}}
            for q, a in en_faq_items
        ],
    }

    # 읽은 책을 Book 항목으로 함께 내보낸다. 인물과 책이 이어져 있다는 걸
    # 검색엔진이 본문 파싱에 기대지 않고 바로 알 수 있다.
    book_items = []
    for _i, _b in enumerate(en_books):
        _t = plain_en(_b['title_en'])
        if not _t:
            continue
        _a = plain_en(_b.get('author_en') or _b['author'])
        book_items.append({
            '@type': 'ListItem',
            'position': _i + 1,
            'item': clean_none({
                '@type': 'Book',
                'name': _t,
                'alternateName': _b['title'] or None,
                'author': ({'@type': 'Person', 'name': _a} if _a else None),
                'image': _b['coverUrl'] if (_b['coverUrl'] or '').startswith('http') else None,
                'publisher': ({'@type': 'Organization', 'name': _b['publisher']}
                              if _b.get('publisher') else None),
            }),
        })

    json_ld = clean_none({
        '@context': 'https://schema.org',
        '@type': 'ProfilePage',
        'name': title_text,
        'url': page_url,
        'inLanguage': 'en',
        'description': desc_text,
        'mainEntity': clean_none({
            '@type': 'Person',
            'name': _name_pl,
            # 하이픈 없는 표기까지 같은 사람이라고 알려 준다
            'alternateName': [name] + _variants,
            'jobTitle': (EN_ROLE_INFO[_roles[0]]['label'] if _roles else None),
            'nationality': {'@type': 'Country', 'name': 'South Korea'},
            'description': get_bio(name, 'en') or (
                (EN_ROLE_INFO[_roles[0]]['line'] + '. Reading list and book recommendations.')
                if _roles else None),
            'image': img if img.startswith('http') else None,
        }),
        # mainEntityOfPage는 넣지 않는다 — ProfilePage 자신이 페이지라서 서치콘솔이
        # "알 수 없는 입력란"으로 경고한다 (프로필 페이지 구조화 데이터 보고서)
        'hasPart': clean_none({
            '@type': 'ItemList',
            'name': 'Books read by ' + _name_pl,
            'numberOfItems': len(book_items),
            'itemListElement': book_items or None,
        }),
        'isPartOf': {'@type': 'WebSite', 'name': 'My Bias Book', 'url': EN_BASE},
    })
    breadcrumb_ld = {
        '@context': 'https://schema.org',
        '@type': 'BreadcrumbList',
        'itemListElement': [
            {'@type': 'ListItem', 'position': 1, 'name': 'Home', 'item': EN_BASE},
            {'@type': 'ListItem', 'position': 2, 'name': _name_pl + "'s Reading List", 'item': page_url},
        ],
    }

    page = (
        '<!DOCTYPE html>\n'
        '<html lang="en">\n'
        '<head>\n' + GA_TAG +
        '  <meta charset="utf-8">\n'
        '  <meta name="viewport" content="width=device-width, initial-scale=1">\n'
        '  <title>' + esc(title_text) + ' | My Bias Book</title>\n'
        '  <meta name="description" content="' + esc(desc_text) + '">\n'
        '  <meta name="robots" content="index, follow, max-image-preview:large, max-snippet:-1">\n'
        '  <meta property="og:title" content="' + esc(title_text) + '">\n'
        '  <meta property="og:description" content="' + esc(desc_text) + '">\n'
        '  <meta property="og:image" content="' + esc(_og_img) + '">\n'
        '  <meta property="og:image:width" content="' + str(_og_w) + '">\n'
        '  <meta property="og:image:height" content="' + str(_og_h) + '">\n'
        '  <meta property="og:url" content="' + esc(page_url) + '">\n'
        '  <meta property="og:type" content="profile">\n'
        '  <meta property="og:locale" content="en_US">\n'
        '  <meta property="og:site_name" content="My Bias Book">\n'
        '  <meta name="twitter:card" content="summary_large_image">\n'
        '  <meta name="twitter:image" content="' + esc(_og_img) + '">\n'
        '  <link rel="canonical" href="' + esc(page_url) + '">\n'
        '  <link rel="alternate" hreflang="en" href="' + esc(page_url) + '">\n'
        '  <link rel="alternate" hreflang="ko" href="' + esc(ko_url) + '">\n'
        '  <link rel="alternate" hreflang="x-default" href="' + esc(ko_url) + '">\n'
        '  <link rel="icon" href="' + BASE + 'favicon.svg" type="image/svg+xml">\n'
        '  <link rel="icon" href="' + BASE + 'favicon.png" type="image/png" sizes="192x192">\n'
        '  <script type="application/ld+json">\n  '
        + json.dumps(json_ld, ensure_ascii=False, indent=2) + '\n  </script>\n'
        '  <script type="application/ld+json">\n  '
        + json.dumps(breadcrumb_ld, ensure_ascii=False, indent=2) + '\n  </script>\n'
        '  <script type="application/ld+json">\n  '
        + json.dumps(en_faq_ld, ensure_ascii=False, indent=2) + '\n  </script>\n'
        # 책등 제목에 쓰는 바탕체. font-display:swap이라 글자는 바로 보이고
        # 실제로 쓰는 굵기 한 벌만 받는다.
        '  <link rel="stylesheet" href="' + BASE + 'assets/fonts/kopubworld.css">\n'
        '  <style>\n'
        '    body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; max-width: 860px; margin: 0 auto; padding: 20px; color: #222; line-height: 1.6; background: #fcfaf5; }\n'
        + LANG_TOGGLE_CSS
        + COPY_BTN_CSS +
        '    .lang-btn { padding: 6px 12px; border: 2px solid #000; background: #fff; box-shadow: 2px 2px 0 0 #000; font-size: 12px; font-weight: 700; text-decoration: none; color: #000; transition: transform .1s, box-shadow .1s; }\n'
        '    .lang-btn:hover { transform: translate(-1px,-1px); box-shadow: 3px 3px 0 0 #000; background: #fde047; text-decoration: none; }\n'
        '    .lang-btn.active { background: #000; color: #fff; }\n'
        '    nav { margin: 50px 0 16px; font-size: 13px; }\n'
        '    .celeb-header { display: flex; align-items: center; gap: 20px; margin-bottom: 16px; flex-wrap: wrap; }\n'
        '    .celeb-img { width: 120px; height: 150px; border-radius: 12px; object-fit: cover; object-position: 50% 20%; display: block; border: 2px solid #000; box-shadow: 3px 3px 0 0 #000; background: #f4f4f0; }\n'
        '    @media (min-width: 641px) { .celeb-img { width: 176px; height: 220px; } }\n'
        '    .celeb-photo-wrap { position: relative; flex-shrink: 0; }\n'
        '    .img-credit { position: absolute; bottom: 0; right: 0; font-size: 10px; line-height: 1; padding: 2px 4px; background: rgba(255,255,255,0.85); border: 1px solid #ccc; border-radius: 999px; text-decoration: none; color: #555; opacity: 0.55; transition: opacity .15s; }\n'
        '    .img-credit:hover { opacity: 1; text-decoration: none; }\n'
        '    h1 { font-size: 28px; margin: 0 0 8px; font-weight: 900; }\n'
        '    h2 { font-size: 19px; margin: 32px 0 12px; padding-bottom: 4px; border-bottom: 2px solid #000; font-weight: 800; }\n'
        '    .intro { background: #fff; border: 2px solid #000; box-shadow: 4px 4px 0 0 #000; padding: 14px 16px; margin: 16px 0 24px; font-size: 15px; }\n'
        '    .bias-line { margin: 8px 0 0; font-size: 14px; color: #444; }\n'
        '    .glance { margin: 12px 0 0; padding: 10px 0 0; border-top: 1.5px dashed #ccc; font-size: 14px; }\n'
        '    .glance div { display: flex; gap: 10px; margin: 4px 0; }\n'
        '    .glance dt { flex: 0 0 132px; font-weight: 800; color: #555; }\n'
        '    .glance dd { margin: 0; }\n'
        '    @media (max-width: 480px) { .glance div { flex-direction: column; gap: 0; } .glance dt { flex: none; } }\n'
        '    .celeb-bio { margin: 4px 0 8px; padding: 6px 10px; background: #fff8e7; border-left: 4px solid #000; font-size: 14px; line-height: 1.45; color: #222; }\n'
        + TASTE_CSS +
        '    .celeb-alias { margin: 2px 0 0; font-size: 12px; color: #888; }\n'
        '    .pfaq { margin-top: 40px; }\n'
        '    .pfaq-q { background: #fff; border: 2px solid #000; box-shadow: 3px 3px 0 0 #000; padding: 12px 14px; margin-bottom: 12px; }\n'
        '    .pfaq-q h3 { font-size: 15px; font-weight: 800; margin: 0 0 6px; }\n'
        '    .pfaq-q p { font-size: 14px; margin: 0; color: #333; }\n'
        '    .grp-link { margin: 10px 0 0; padding: 8px 12px; background: #fff8e7; border: 2px solid #000; box-shadow: 3px 3px 0 0 #000; font-size: 14px; }\n'
        '    .rl-shared { clear: both; margin-top: 12px; padding-top: 10px; border-top: 1.5px dashed #ccc; display: flex; flex-wrap: wrap; gap: 6px; align-items: center; }\n'
        '    .rl-shared-label { font-size: 12px; color: #666; font-weight: 700; }\n'
        '    .rl-celeb-chip { font-size: 12px; padding: 2px 8px; background: #fff; border: 1.5px solid #000; border-radius: 999px; color: #000; }\n'
        '    .rl-book-link { font-size: 12px; font-weight: 700; }\n'
        '    .muted { color: #666; font-size: 13px; }\n'
        '    .related-celebs { margin: 24px 0; }\n'
        '    .related-celeb-list { display: flex; flex-wrap: wrap; gap: 8px; }\n'
        '    .related-celeb { padding: 6px 12px; background: #fff; border: 2px solid #000; box-shadow: 2px 2px 0 0 #000; font-size: 13px; font-weight: 700; color: #000; }\n'
        '    .rc-count { display: inline-block; min-width: 18px; padding: 0 5px; margin-left: 4px; background: #fde047; border: 1.5px solid #000; border-radius: 999px; font-size: 11px; text-align: center; }\n'
        '    .celeb-pager { margin: 32px 0 16px; display: flex; justify-content: space-between; gap: 12px; flex-wrap: wrap; }\n'
        '    .pager-link { padding: 8px 12px; background: #fff; border: 2px solid #000; box-shadow: 3px 3px 0 0 #000; font-size: 13px; font-weight: 700; color: #000; }\n'
        + SHELF_CSS +
        '    .reading-list { list-style: none; padding: 0; margin: 0; display: flex; flex-direction: column; gap: 14px; }\n'
        '    .rl-item { position: relative; background: #fff; border: 2px solid #000; box-shadow: 4px 4px 0 0 #000; padding: 14px 14px 14px 52px; transition: transform .12s, box-shadow .12s; }\n'
        '    .rl-item:hover { transform: translate(-1px,-1px); box-shadow: 6px 6px 0 0 #000; }\n'
        '    .rl-num { position: absolute; left: -2px; top: -2px; width: 38px; height: 30px; display: flex; align-items: center; justify-content: center; background: #fde047; border: 2px solid #000; font-weight: 900; font-size: 14px; }\n'
        '    .rl-cover { float: left; margin-right: 14px; width: 74px; height: 105px; display: block; border: 1.5px solid #000; box-shadow: 2px 2px 0 0 #000; background: #f4f4f0; overflow: hidden; }\n'
        '    .rl-cover img { width: 100%; height: 100%; object-fit: cover; display: block; }\n'
        + NEW_BADGE_CSS +
        '    .rl-no-cover { width: 100%; height: 100%; display: flex; align-items: center; justify-content: center; font-size: 32px; }\n'
        '    .rl-meta { overflow: hidden; min-height: 105px; }\n'
        '    .rl-title { font-weight: 800; font-size: 16px; line-height: 1.3; margin-bottom: 4px; }\n'
        '    .rl-title a { color: #000; }\n'
        '    .rl-title a:hover { color: #2563eb; }\n'
        '    .rl-byline { font-size: 13px; color: #555; margin-bottom: 8px; line-height: 1.4; }\n'
        '    .rl-blurb { font-size: 13px; color: #444; margin: 0 0 8px; line-height: 1.55; }\n'
        '    .rl-bookpage { background: #fff8e7; font-weight: 700; }\n'
        '    .rl-comment { font-size: 13px; line-height: 1.55; color: #222; background: #FFF7C2; border: 1.5px solid #000; padding: 6px 9px; margin: 0 0 8px; word-break: keep-all; }\n'
        '    .rl-source { display: inline-block; font-size: 12px; padding: 3px 8px; background: #fff; border: 1.5px solid #000; box-shadow: 1px 1px 0 0 #000; text-decoration: none; color: #000; transition: transform .1s, box-shadow .1s, background .1s; }\n'
        '    .rl-source-text { display: inline-block; font-size: 12px; color: #555; margin-left: 4px; }\n'
        '    .special-thanks { margin: 16px 0 24px; padding: 12px 18px; background: #fff7c2; border: 2px solid #000; box-shadow: 4px 4px 0 0 #000; }\n'
        '    .special-thanks > summary { list-style: none; }\n'
        '    .st-h { display: flex; align-items: center; gap: 8px; margin: 0; font-size: 20px; font-weight: 700; cursor: pointer; }\n'
        '    .st-h::-webkit-details-marker { display: none; }\n'
        '    .special-thanks[open] .st-h { margin-bottom: 4px; }\n'
        '    .st-n { font-size: 13px; font-weight: 700; padding: 1px 8px; background: #fff; border: 1.5px solid #000; }\n'
        '    .st-more { margin-left: auto; font-size: 13px; font-weight: 400; text-decoration: underline; }\n'
        '    .st-more::after { content: attr(data-show) " ▾"; }\n'
        '    .special-thanks[open] .st-more::after { content: attr(data-hide) " ▴"; }\n'
        '    .st-sub { margin: 0 0 12px; font-size: 14px; color: #555; }\n'
        '    .st-list { list-style: none; margin: 0; padding: 0; display: flex; flex-wrap: wrap; gap: 8px; }\n'
        '    .st-chip { display: flex; flex-direction: column; gap: 2px; padding: 8px 14px; background: #fff; border: 1.5px solid #000; text-decoration: none; color: #000; }\n'
        '    .st-chip:hover { background: #a7f3d0; text-decoration: none; }\n'
        '    .st-name { font-size: 16px; font-weight: 700; }\n'
        '    .st-meta { font-size: 12px; color: #555; }\n'
        '    .st-note { margin: 10px 0 0; font-size: 12px; color: #666; }\n'
        '    .rl-source:hover { transform: translate(-1px,-1px); box-shadow: 2px 2px 0 0 #000; background: #a7f3d0; text-decoration: none; }\n'
        '    @media (max-width: 480px) { .rl-item { padding: 14px 12px 14px 46px; } .rl-num { width: 32px; height: 26px; font-size: 12px; } .rl-cover { width: 60px; height: 88px; margin-right: 10px; } .rl-meta { min-height: 88px; } .rl-title { font-size: 15px; } }\n'
        '    a { color: #2563eb; text-decoration: none; }\n'
        '    a:hover { text-decoration: underline; }\n'
        '    footer { margin-top: 48px; padding-top: 16px; border-top: 2px solid #000; font-size: 13px; color: #666; }\n'
        + (EN_TR_NOTE_CSS if en_show_tr_note else '')
        + '  </style>\n'
        '</head>\n'
        '<body>\n'
        '  <header class="celeb-header">\n'
        '    <div class="celeb-photo-wrap">\n'
        '    <img class="celeb-img" src="' + esc(img) + '" alt="' + esc(_name_pl) + ' profile photo" width="176" height="220">\n'
        + (('      <a class="img-credit" href="' + esc(img) + '" target="_blank" rel="nofollow noopener noreferrer" title="Image source">📷</a>\n')
           if img.startswith('http') else '')
        + '    </div>\n'
        '    <div>\n'
        '      <h1>' + esc(name_en) + ' Book List<span style="font-weight:400;color:#666;font-size:18px"> · '
        + esc(name) + ' 책</span></h1>\n'
        # 소개 한 줄이 없으면 직업이라도 적는다. 이 줄이 없으면 검색엔진이
        # 이 사람이 배우인지 아이돌인지 알 방법이 페이지 안에 하나도 없다.
        + (('      <p class="celeb-bio">' + esc(get_bio(name, 'en')) + '</p>\n')
           if get_bio(name, 'en') else
           (('      <p class="celeb-bio">' + esc(EN_ROLE_INFO[_roles[0]]['line'])
             + '</p>\n') if _roles else ''))
        # 검색창에는 하이픈 없이 치는 사람이 더 많다 ("Moon Chae Won book")
        + (('      <p class="celeb-alias">Also written ' + esc(' · '.join(_variants))
            + '</p>\n') if _variants else '')
        + '      <p style="margin:0;color:#666;font-size:14px">' + str(n) + ' book' + ('s' if n != 1 else '') + ' read &amp; recommended</p>\n'
        '      <p class="heart-row">' + heart_btn_html(celeb_heart_key(name), 'Send ' + _name_pl + ' a heart')
        + copy_btn_html(make_en_celeb_short_url(name), '🔗 Copy share link', 'Copied!')
        + bookstore_link_html(name, '📚 See ' + _name_pl + '’s bookshelf →', EN_BASE) + '</p>\n'
        '    </div>\n'
        '  </header>\n'
        '  <section class="intro">\n'
        '    <p style="margin:0"><strong>' + esc(_name_pl) + '</strong> (' + esc(name) + ')'
        + ((', a ' + esc(_role_lbl) + ',') if _roles else '')
        + ' has ' + str(n) + ' book' + ('s' if n != 1 else '') + ' on this list'
        + ((', including ' + esc(', '.join(_top3))) if _top3 else '')
        + '. Every book was read or recommended in an interview, YouTube video or SNS post, '
          'and each entry links to its source.</p>\n'
        + en_bias_html
        + en_glance_html
        + '  </section>\n'
        + special_thanks_html(en_books, _name_pl, 'en')
        + ((
            '  <p class="grp-link">Part of <strong>' + esc(_en_group) + '</strong> — '
            '<a href="' + EN_BASE + 'group/' + safe_en_filename(_en_group) + '.html">'
            'see what every ' + esc(_en_group) + ' member reads →</a></p>\n'
          ) if _en_group else '')
        + ((
            '  <p class="grp-link">More reading lists from '
            '<a href="' + EN_BASE + 'category/' + EN_ROLE_INFO[_role_hub]['hub'] + '.html">'
            + esc(EN_ROLE_INFO[_role_hub]['hub_name']) + ' →</a></p>\n'
          ) if _role_hub else '')
        + '  <section id="shelf-sec">\n'
        '    <div class="shelf-head">\n'
        '      <h2>Books ' + esc(_name_pl) + ' has read (' + str(n) + ')</h2>\n'
        '      <div class="shelf-tabs">\n'
        + shelf_view_tabs('📚 Spines', '🖼 Covers') +
        '        <button type="button" class="sh-cap" id="shelf-cap" title="Download all covers (or spines) as an image">\u2913 Save covers</button>\n'
        '        <button type="button" class="sh-cap" id="shelf-cap-clear" title="Download as a PNG with a transparent background">\u2913 Transparent</button>\n'
        '        <button type="button" class="sh-cap" id="shelf-cap-list" title="Download the reading list as an image">\u2913 Save list</button>\n'
        '      </div>\n'
        '    </div>\n'
        + new_block(en_new_items, 'en')
        + '    <div id="shelf-area" class="show-covers' + covers_collapsed_class(len(en_cover_tiles)) + '">\n'
        '    <div class="shelf" id="shelf">\n' + en_spine_html +
        '    </div>\n'
        '    <div class="covers" id="covers">\n' + cover_shelf_html(en_cover_tiles) +
        '    </div>\n'
        + covers_more_html(len(en_cover_tiles), 'en')
        + taste_html(name, 'en', _name_pl, en_taste_refs) +
        '    <ol class="reading-list" id="rlist">\n' + rows +
        '    </ol>\n'
        '    </div>\n'
        '  </section>\n'
        + SHELF_VIEW_JS
        + shelf_capture_js('Saving…', 'bookshelf_' + slug + '.png',
                           'Could not create the image. Please try again.',
                           _name_pl + ' — ' + str(n) + ' books', '_transparent', '_list')
        + (EN_TR_NOTE_HTML if en_show_tr_note else '')
        + en_taste_html
        + en_related_html
        + '  <section class="pfaq">\n'
        '    <h2>' + esc(_name_pl) + ' book recommendations — FAQ</h2>\n'
        + en_faq_html
        + '  </section>\n'
        + en_pager_html
        + '  <footer>\n'
        '    <p>Curated from public Korean-language sources. Korean original page: <a href="'
        + esc(ko_url) + '" hreflang="ko">' + esc(name) + '</a>.</p>\n'
        '    <p><a href="' + EN_BASE + '">Browse the full Korean celebrity book archive →</a></p>\n'
        '  </footer>\n'
        + NEW_BADGE_JS
        + COPY_BTN_JS + HEART_JS +
        '</body>\n'
        '</html>'
    )
    write_if_changed('en/share/' + slug + '.html', _v2_detail(page, 'en', ko_url))

print(f"✅ /en/ 셀럽 페이지: {len(en_celeb_pages)}개")

# 영문 책 페이지 (≥2 셀럽 읽은 책 + title_en 검수 완료)
en_book_pool = [t for t in book_title_en if t in books_with_pages]
en_book_indexed = set()   # 색인 대상(영문 코멘트 있음) — sitemap에만 싣는다
# 한국어 제목이 달라도 영문 제목(=영문 주소)이 같으면 같은 책이다 (니체의 말 / 초역 니체의 말).
# 영문 페이지는 한 장만 만들고, 읽은 셀럽·코멘트는 합친다. 대표는 읽은 사람이 더 많은 쪽.
en_slug_groups = {}
for _t, _te in book_title_en.items():
    if _t in books_with_pages:
        en_slug_groups.setdefault(safe_en_filename(_te), []).append(_t)
for _g in en_slug_groups.values():
    _g.sort(key=lambda t: (-len(book_celebs[t]['celebs']), t))
for title, t_en in book_title_en.items():
    if title not in books_with_pages:
        continue
    slug = safe_en_filename(t_en)
    _siblings = en_slug_groups[slug]
    if _siblings[0] != title:
        continue
    binfo = book_celebs[title]
    if len(_siblings) > 1:
        binfo = dict(binfo, celebs=list(dict.fromkeys(c for t in _siblings for c in book_celebs[t]['celebs'])))
    indexable = any(book_indexable(t, 'en') for t in _siblings)
    ko_indexable = book_indexable(title, 'ko')
    _notes = {}
    for _t in _siblings:
        for c, _cm, cm_en, src in book_notes(_t):
            _notes.setdefault(c, (cm_en, src))
    page_url = make_en_book_url(t_en)
    ko_url   = make_book_url(title)
    n_celebs = len(binfo['celebs'])

    # 셀럽 목록: 모두 "EnglishName (Korean)" 형식으로 통일.
    # name_en 있으면 EN 셀럽 페이지로 링크, 없으면 KO 페이지로 링크.
    celeb_items = []
    for c in sorted(binfo['celebs']):
        c_en = celebs[c].get('name_en')
        cm_en, src = _notes.get(c, ('', ''))
        tail = ((' <a class="src" href="' + esc(src) + '" rel="nofollow noopener noreferrer" target="_blank">Source</a>')
                if src else '')
        tail += ('\n      <blockquote>' + esc(cm_en) + '</blockquote>') if cm_en else ''
        if c_en:
            celeb_items.append(
                '    <li><a href="../' + safe_en_filename(c_en) + '.html">'
                + esc(c_en) + '</a> <span style="color:#888;font-size:13px">('
                + esc(c) + ')</span>' + tail + '</li>'
            )
        else:
            # name_en 없으면 한국어 이름만 KO 페이지로. 향후 enrich으로 채워짐.
            celeb_items.append(
                '    <li><a href="' + esc(make_celeb_url(c)) + '" hreflang="ko">'
                + esc(c) + '</a> <span style="color:#888;font-size:12px">(English name pending)</span>'
                + tail + '</li>'
            )
    celeb_list = '\n'.join(celeb_items)

    def _en_book_links(ts):
        _seen_slugs = set()
        ts = [t for t in ts if not (safe_en_filename(book_title_en[t]) in _seen_slugs
                                    or _seen_slugs.add(safe_en_filename(book_title_en[t])))]
        return '\n'.join(
            '    <li><a href="' + safe_en_filename(book_title_en[t]) + '.html">' + esc(book_title_en[t]) + '</a>'
            + ' <span class="by">(' + esc(t) + ') · ' + str(len(book_celebs[t]['celebs'])) + ' celebrities</span></li>'
            for t in ts)
    _own = set(_siblings)
    _same = [t for t in same_author_books(title, en_book_pool) if t not in _own]
    _rel_g, _rel = related_books(title, en_book_pool)
    _rel = [t for t in _rel if t not in _own]
    en_more_html = ''
    if _same:
        en_more_html += ('  <h2>More by the same author</h2>\n  <ul>\n' + _en_book_links(_same) + '\n  </ul>\n')
    if _rel:
        en_more_html += ('  <h2>Most read in ' + esc(_rel_g[1]) + '</h2>\n  <ul>\n' + _en_book_links(_rel) + '\n  </ul>\n')

    cover_html = ''
    if binfo['coverUrl'] and binfo['coverUrl'].startswith('http'):
        cover_html = ('  <img src="' + esc(binfo['coverUrl']) + '" alt="' + esc(t_en)
                      + ' cover" width="200" height="280" loading="lazy" '
                      'style="object-fit:cover; margin:16px 0; border:2px solid #000">\n')

    # SEO: 어떤 셀럽이 읽었는지 제목/설명에 노출 (영문명 우선 3명)
    celeb_names_en = []
    for c in sorted(binfo['celebs']):
        c_en = celebs[c].get('name_en')
        if c_en:
            celeb_names_en.append(c_en)
    if not celeb_names_en:
        # 영문명 없으면 한국어 그대로
        celeb_names_en = sorted(binfo['celebs'])
    top_celebs_str = ', '.join(celeb_names_en[:3])

    title_text = t_en + ' · Read by ' + top_celebs_str + (', and more' if n_celebs > 3 else '')
    desc_text  = (t_en + ' (Korean: ' + esc(title) + ') is a book read and recommended by '
                  + str(n_celebs) + ' K-pop idols and Korean celebrities including '
                  + top_celebs_str + '. See who, when, and why.')

    # 영문 작가 이름이 있으면 우선 사용
    author_en = book_author_en.get(title)
    author_display = author_en if author_en else binfo['author']
    # 원제·저자 원어 이름 (ノルウェイの森 · 村上春樹) — 원서를 찾는 해외 독자용
    orig = en_original(title, binfo['author'], t_en)
    author_nat = en_author_native(binfo['author'], author_en) if author_display.strip() else None
    author_html = esc(author_display) + ((' (' + lang_span(author_nat) + ')') if author_nat else '')

    # 책 제목·저자에만 해당. 함께 노출되는 인물 영문명의 *는 각주 대상이 아니다.
    en_show_tr_note = has_auto_translated(t_en, author_en)

    json_ld = clean_none({
        '@context': 'https://schema.org',
        '@type': 'Book',
        'name': t_en,
        'alternateName': [title, orig[0]] if orig else title,
        'url': page_url,
        'inLanguage': 'en',
        'description': ((get_blurb(title, 'en') + ' ') if get_blurb(title, 'en') else '') + str(n_celebs) + ' Korean celebrities have read this book.',
        'author': clean_none({'@type': 'Person', 'name': author_display,
                              'alternateName': author_nat[0] if author_nat else None})
                  if author_display.strip() else None,
        'publisher': {'@type': 'Organization', 'name': binfo['publisher']} if binfo['publisher'].strip() else None,
        'image': binfo['coverUrl'] if binfo['coverUrl'].startswith('http') else None,
    })

    page = (
        '<!DOCTYPE html>\n'
        '<html lang="en">\n'
        '<head>\n' + GA_TAG +
        '  <meta charset="utf-8">\n'
        '  <meta name="viewport" content="width=device-width, initial-scale=1">\n'
        '  <title>' + esc(title_text) + ' | My Bias Book</title>\n'
        '  <meta name="description" content="' + esc(desc_text) + '">\n'
        + ('  <meta name="robots" content="index, follow, max-image-preview:large">\n'
           if indexable else '  <meta name="robots" content="noindex, follow">\n') +
        '  <meta property="og:title" content="' + esc(title_text) + '">\n'
        '  <meta property="og:description" content="' + esc(desc_text) + '">\n'
        '  <meta property="og:url" content="' + esc(page_url) + '">\n'
        '  <meta property="og:type" content="book">\n'
        '  <meta property="og:locale" content="en_US">\n'
        + (('  <meta property="og:image" content="' + esc(binfo['coverUrl']) + '">\n')
           if binfo['coverUrl'].startswith('http') else '')
        + '  <link rel="canonical" href="' + esc(page_url) + '">\n'
        + (('  <link rel="alternate" hreflang="en" href="' + esc(page_url) + '">\n'
            '  <link rel="alternate" hreflang="ko" href="' + esc(ko_url) + '">\n'
            '  <link rel="alternate" hreflang="x-default" href="' + esc(ko_url) + '">\n')
           if indexable and ko_indexable else '')
        + '  <link rel="icon" href="' + BASE + 'favicon.svg" type="image/svg+xml">\n'
        '  <script type="application/ld+json">\n  '
        + json.dumps(json_ld, ensure_ascii=False, indent=2) + '\n  </script>\n'
        '  <style>\n'
        '    body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; max-width: 800px; margin: 0 auto; padding: 20px; color: #222; background: #fcfaf5; line-height: 1.6; }\n'
        + LANG_TOGGLE_CSS
        + COPY_BTN_CSS +
        '    .lang-btn { padding: 6px 12px; border: 2px solid #000; background: #fff; box-shadow: 2px 2px 0 0 #000; font-size: 12px; font-weight: 700; text-decoration: none; color: #000; transition: transform .1s, box-shadow .1s; }\n'
        '    .lang-btn:hover { transform: translate(-1px,-1px); box-shadow: 3px 3px 0 0 #000; background: #fde047; text-decoration: none; }\n'
        '    .lang-btn.active { background: #000; color: #fff; }\n'
        '    nav { margin: 50px 0 16px; font-size: 13px; }\n'
        '    h1 { font-size: 28px; margin: 0 0 6px; font-weight: 900; }\n'
        '    h2 { font-size: 19px; margin: 32px 0 12px; padding-bottom: 4px; border-bottom: 2px solid #000; font-weight: 800; }\n'
        '    .meta { color: #666; margin: 0 0 16px; }\n'
        + (EN_TR_NOTE_CSS if en_show_tr_note else '')
        + '    ul { line-height: 2; padding-left: 22px; }\n'
        + BOOK_NOTE_CSS +
        '    a { color: #2563eb; text-decoration: none; }\n'
        '    a:hover { text-decoration: underline; }\n'
        '  </style>\n'
        '</head>\n'
        '<body>\n'
        '  <h1>' + esc(t_en)
        + ((' <span style="color:#666">| ' + lang_span(orig) + '</span>') if orig else '') + '</h1>\n'
        '  <p class="meta">Korean: <strong>' + esc(title) + '</strong>'
        + ((' · ' + author_html) if author_display.strip() else '')
        + ((' · ' + esc(binfo['publisher'])) if binfo['publisher'].strip() else '')
        + '</p>\n'
        '  <p class="heart-row">' + heart_btn_html(book_heart_key(title), 'Heart this book')
        + copy_btn_html(make_en_book_short_url(title), '🔗 Copy share link', 'Copied!') + '</p>\n'
        + cover_html
        + (('  <p class="blurb">' + esc(get_blurb(title, 'en')) + '</p>\n') if get_blurb(title, 'en') else '')
        + '  <p class="intro">' + esc(t_en) + ' (Korean title: ' + esc(title)
        + (('; original title: ' + lang_span(orig)) if orig else '') + ')'
        + ((' by ' + author_html) if author_display.strip() else '')
        + ' has been read or recommended by ' + str(n_celebs) + ' Korean celebrities, including '
        + esc(top_celebs_str) + '.'
        + (' Below, each entry shows where they mentioned it and what they said.'
           if any(v[0] for v in _notes.values()) else '')
        + '</p>\n'
        + '  <h2>Read by ' + str(n_celebs) + ' Korean celebrities</h2>\n'
        '  <ul class="notes">\n' + celeb_list + '\n  </ul>\n'
        + en_more_html
        + (EN_TR_NOTE_HTML if en_show_tr_note else '')
        + '  <p style="margin-top:32px"><a href="' + EN_BASE + '">← Back to My Bias Book</a></p>\n'
        + COPY_BTN_JS + HEART_JS +
        '</body>\n'
        '</html>'
    )
    write_if_changed('en/share/book/' + slug + '.html', _v2_detail(page, 'en', ko_url))
    en_book_pages.append((slug, t_en, title))
    if indexable:
        en_book_indexed.add(title)

print(f"✅ /en/ 책 페이지: {len(en_book_pages)}개 (색인 대상 {len(en_book_indexed)}개, 나머지 noindex)")

# ── /en/group/*.html — 그룹별 모아보기 ───────────────────────────────
#
# 해외에서는 "what do kpop idols read", "bts members books" 처럼 사람 이름이
# 아니라 그룹이나 주제로 찾는다. 사람 페이지만 있으면 그런 검색에 걸릴 페이지가
# 없다. 영문명 끝의 괄호(예: "Karina (aespa)")가 곧 소속이므로 그걸로 묶는다.

en_groups = {}
for _slug, _name_en, _name_ko in en_celeb_pages:
    _g = en_group_of(_name_en)
    if _g:
        en_groups.setdefault(_g, []).append((_slug, _name_en, _name_ko))

# 혼자인 소속은 그룹이라고 보기 어렵다 (배우 이름 뒤 괄호 등)
en_groups = {g: ms for g, ms in en_groups.items() if len(ms) >= 2}

os.makedirs('en/group', exist_ok=True)
en_group_pages = []          # [(slug, group, 멤버 수, 책 수)]

# 영문 책 페이지가 있는 책은 제목에서 그리로 이어 준다 (안쪽 연결)
en_book_slug_by_ko = {t_ko: bslug for bslug, _t_en, t_ko in en_book_pages}

for _group in sorted(en_groups, key=lambda g: g.lower()):
    members = sorted(en_groups[_group], key=lambda m: m[1].lower())
    gslug = safe_en_filename(_group)
    gurl = EN_BASE + 'group/' + gslug + '.html'
    # 하트 수는 한국어 그룹 페이지와 합쳐지도록 한국어 그룹 이름을 키로 쓴다
    _ko_group_name = next((KO_GROUP_OF[m[2]]['ko'] for m in members if m[2] in KO_GROUP_OF), _group)

    # 그룹이 읽은 책을 모은다 — 여러 멤버가 읽은 책이 앞으로
    gbooks = {}
    for _slug, _name_en, _name_ko in members:
        for b in celebs[_name_ko]['books']:
            if not b.get('title_en'):
                continue
            t = plain_en(b['title_en'])
            if not t:
                continue
            hit = gbooks.setdefault(t, {'readers': [], 'ko': b['title'],
                                        'cover': b.get('coverUrl', ''),
                                        'link': b.get('link', ''),
                                        'author': plain_en(b.get('author_en') or b['author'])})
            if _name_en not in hit['readers']:
                hit['readers'].append(_name_en)
            if not hit['cover'] and b.get('coverUrl'):
                hit['cover'] = b['coverUrl']
            if 'yes24.com/product' not in hit['link'] and 'yes24.com/product' in (b.get('link') or ''):
                hit['link'] = b['link']
    ranked = sorted(gbooks.items(), key=lambda kv: (-len(kv[1]['readers']), kv[0].lower()))
    shared = [x for x in ranked if len(x[1]['readers']) >= 2]

    _slug_by_en = {m[1]: m[0] for m in members}
    member_cards = ''
    for _slug, _name_en, _name_ko in members:
        n_b = sum(1 for b in celebs[_name_ko]['books'] if b.get('title_en'))
        img = celebs[_name_ko]['img']
        short = EN_GROUP_RE.sub('', _name_en).strip() or _name_en
        member_cards += (
            '    <li class="gm">\n'
            '      <a href="' + EN_BASE + 'share/' + _slug + '.html">\n'
            + (('        <img src="' + esc(img) + '" alt="' + esc(_name_en)
                + ' profile photo" loading="lazy" referrerpolicy="no-referrer">\n')
               if img.startswith('http') else '')
            + '        <span class="gm-n">' + esc(short) + '</span>\n'
            '        <span class="gm-c">' + str(n_b) + ' book' + ('s' if n_b != 1 else '') + '</span>\n'
            '      </a>\n'
            '    </li>\n'
        )

    book_rows = ''
    for t, info in ranked[:40]:
        who = ', '.join(
            '<a href="' + EN_BASE + 'share/' + _slug_by_en[r] + '.html">'
            + esc(EN_GROUP_RE.sub('', r).strip() or r) + '</a>'
            for r in info['readers'])
        _bslug = en_book_slug_by_ko.get(info['ko'])
        # 책 제목은 예스24 책 정보로, 옆의 작은 링크는 영문 책 페이지(이 책을 읽은 사람 모두)로
        _t_html = ('<a href="' + esc(yes24_book_url(info['ko'], info['link'], info['cover']))
                   + '" rel="nofollow noopener noreferrer" target="_blank">' + esc(t) + '</a>')
        if _bslug:
            _t_html += (' <a class="gb-l" href="' + EN_BASE + 'share/book/' + _bslug
                        + '.html">Who else read it</a>')
        book_rows += (
            '    <li class="gb">\n'
            '      <span class="gb-t">' + _t_html + '</span>\n'
            + (('      <span class="gb-a">' + esc(info['author']) + '</span>\n') if info['author'] else '')
            + (('      <span class="gb-b">' + esc(get_blurb(info['ko'], 'en')) + '</span>\n') if get_blurb(info['ko'], 'en') else '')
            + '      <span class="gb-w">' + who + '</span>\n'
            '    </li>\n'
        )

    n_members, n_books = len(members), len(gbooks)
    # 이름을 두 번 넣으면 길어지고 구글이 제목을 갈아치운다. 짧을 때만 꼬리를 붙인다.
    g_title = _group + ' Book List: What ' + _group + ' Members Read'
    if len(g_title) > 62:
        g_title = _group + ' Book List'
    picks = [t for t, _ in ranked[:3]]
    g_desc = (_group + ' members have read ' + str(n_books) + ' books'
              + ((', including ' + ', '.join(picks[:-1]) + ' and ' + picks[-1])
                 if len(picks) >= 2 else (', including ' + picks[0] if picks else ''))
              + '. Find out what your bias reads — all ' + str(n_members)
              + ' members, with the source for each book.')
    if len(g_desc) > 165:
        g_desc = (_group + ' members have read ' + str(n_books) + ' books. Find out what your bias reads — all '
                  + str(n_members) + ' members, with sources.')

    g_ld = clean_none({
        '@context': 'https://schema.org',
        '@type': 'CollectionPage',
        'name': g_title,
        'url': gurl,
        'inLanguage': 'en',
        'description': g_desc,
        'about': {'@type': 'MusicGroup', 'name': _group},
        'isPartOf': {'@type': 'WebSite', 'name': 'My Bias Book', 'url': EN_BASE},
        'hasPart': {
            '@type': 'ItemList',
            'name': 'Members of ' + _group,
            'numberOfItems': n_members,
            'itemListElement': [
                {'@type': 'ListItem', 'position': i + 1,
                 'item': {'@type': 'Person', 'name': m[1],
                          'url': EN_BASE + 'share/' + m[0] + '.html'}}
                for i, m in enumerate(members)
            ],
        },
    })

    page = (
        '<!DOCTYPE html>\n'
        '<html lang="en">\n'
        '<head>\n' + GA_TAG +
        '  <meta charset="utf-8">\n'
        '  <meta name="viewport" content="width=device-width, initial-scale=1">\n'
        '  <title>' + esc(g_title) + ' | My Bias Book</title>\n'
        '  <meta name="description" content="' + esc(g_desc) + '">\n'
        '  <meta name="robots" content="index, follow, max-image-preview:large">\n'
        '  <meta property="og:title" content="' + esc(g_title) + '">\n'
        '  <meta property="og:description" content="' + esc(g_desc) + '">\n'
        '  <meta property="og:url" content="' + esc(gurl) + '">\n'
        '  <meta property="og:type" content="website">\n'
        '  <meta property="og:locale" content="en_US">\n'
        '  <meta property="og:site_name" content="My Bias Book">\n'
        '  <meta name="twitter:card" content="summary_large_image">\n'
        '  <link rel="canonical" href="' + esc(gurl) + '">\n'
        '  <link rel="icon" href="' + BASE + 'favicon.svg" type="image/svg+xml">\n'
        '  <script type="application/ld+json">\n  '
        + json.dumps(g_ld, ensure_ascii=False, indent=2) + '\n  </script>\n'
        '  <style>\n'
        '    body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; max-width: 860px; margin: 0 auto; padding: 20px; color: #222; line-height: 1.6; background: #fcfaf5; }\n'
        '    a { color: #2563eb; text-decoration: none; }\n'
        '    a:hover { text-decoration: underline; }\n'
        '    nav { margin: 8px 0 16px; font-size: 13px; }\n'
        '    h1 { font-size: 27px; margin: 0 0 8px; font-weight: 900; line-height: 1.25; }\n'
        '    h2 { font-size: 19px; margin: 32px 0 12px; padding-bottom: 4px; border-bottom: 2px solid #000; font-weight: 800; }\n'
        '    .lead { background: #fff; border: 2px solid #000; box-shadow: 4px 4px 0 0 #000; padding: 14px 16px; margin: 14px 0 6px; font-size: 15px; }\n'
        '    .members { list-style: none; padding: 0; margin: 0; display: grid; grid-template-columns: repeat(auto-fill, minmax(116px, 1fr)); gap: 12px; }\n'
        '    .gm a { display: block; color: #000; text-align: center; }\n'
        '    .gm a:hover { text-decoration: none; }\n'
        '    .gm img { width: 100%; aspect-ratio: 1/1; object-fit: cover; border: 2px solid #000; box-shadow: 2px 2px 0 0 #000; display: block; background: #f4f4f0; }\n'
        '    .gm-n { display: block; font-weight: 800; font-size: 13px; margin-top: 6px; line-height: 1.25; }\n'
        '    .gm-c { display: block; font-size: 11px; color: #666; }\n'
        '    .gb { background: #fff; border: 2px solid #000; box-shadow: 3px 3px 0 0 #000; padding: 10px 12px; margin-bottom: 10px; list-style: none; }\n'
        '    .gb-t { display: block; font-weight: 800; font-size: 15px; line-height: 1.3; }\n'
        '    .gb-l { font-size: 12px; font-weight: 600; margin-left: 6px; white-space: nowrap; }\n'
        '    .gb-a { display: block; font-size: 12px; color: #555; }\n'
        '    .gb-b { display: -webkit-box; -webkit-line-clamp: 3; -webkit-box-orient: vertical; overflow: hidden; margin-top: 4px; font-size: 11px; line-height: 1.45; color: #444; }\n'
        '    .gb-w { display: block; font-size: 12px; color: #2563eb; margin-top: 3px; }\n'
        '    .books { padding: 0; margin: 0; }\n'
        '    footer { margin-top: 40px; padding-top: 16px; border-top: 2px solid #000; font-size: 12px; color: #666; }\n'
        + COPY_BTN_CSS +
        '    .group-actions { margin: 14px 0 0; }\n'
        '  </style>\n'
        '</head>\n'
        '<body>\n'
        '  <nav><a href="' + EN_BASE + '">← My Bias Book</a></nav>\n'
        '  <h1>' + esc(_group) + ' Book List</h1>\n'
        '  <div class="lead"' + ((' style="' + group_box_style(_group)[0] + '"') if group_box_style(_group)[0] else '') + '>\n'
        '    <p style="margin:0">Every book we could verify that <strong>' + esc(_group)
        + '</strong> members have read or recommended — ' + str(n_books) + ' books across '
        + str(n_members) + ' members'
        + ((', ' + str(len(shared)) + ' of them read by more than one member') if shared else '')
        + ((', including ' + esc(', '.join(t for t, _ in ranked[:3]))) if ranked else '')
        + '. Each entry links to the interview, YouTube video or SNS post it came from. '
        'Pick a member to see what your bias reads.</p>\n'
        '  </div>\n'
        '  <p class="heart-row group-actions">'
        + heart_btn_html(group_heart_key(_ko_group_name), 'Send ' + _group + ' a heart')
        + copy_btn_html(gurl, '🔗 Copy share link', 'Copied!') + '</p>\n'
        '  <h2>Members</h2>\n'
        '  <ul class="members">\n' + member_cards +
        '  </ul>\n'
        '  <h2>Books ' + esc(_group) + ' has read</h2>\n'
        '  <ul class="books">\n' + book_rows +
        '  </ul>\n'
        + (('  <p>Showing the ' + str(min(40, len(ranked))) + ' most shared of '
            + str(n_books) + ' books. Open a member above for their full list.</p>\n')
           if len(ranked) > 40 else '')
        + '  <footer>\n'
        '    <p>Curated from public Korean-language sources. '
        '<a href="' + EN_BASE + '">Browse every K-pop idol and Korean celebrity →</a></p>\n'
        '  </footer>\n'
        + COPY_BTN_JS + HEART_JS +
        '</body>\n'
        '</html>'
    )
    write_if_changed('en/group/' + gslug + '.html', _v2_detail(page, 'en'))
    en_group_pages.append((gslug, _group, n_members, n_books))

print(f"✅ /en/group/ 그룹 페이지: {len(en_group_pages)}개")


# ── /en/category/*.html — 직업별 모아보기 ───────────────────────────
#
# 그룹 페이지는 아이돌만 닿는다. "what do korean actors read", "k-drama star
# books" 처럼 직업으로 묻는 검색에는 답할 페이지가 없었다. 배우·가수·감독을
# 각각 한 장으로 묶어 그 말이 들어간 문서를 만들고, 사람 페이지에서 이리로
# 이어 준다.

os.makedirs('en/category', exist_ok=True)
en_category_pages = []       # [(slug, role, 인원, 책 수)]

en_role_members = {}
for _slug, _name_en, _name_ko in en_celeb_pages:
    _rs = EN_ROLES_BY_NAME.get(_name_ko) or []
    _r = next((r for r in _rs if r in EN_ROLE_HUBS), None)
    if _r:
        en_role_members.setdefault(_r, []).append((_slug, _name_en, _name_ko))

for _role in sorted(en_role_members, key=lambda r: -len(en_role_members[r])):
    info_r  = EN_ROLE_INFO[_role]
    members = sorted(en_role_members[_role], key=lambda m: m[1].lower())
    cslug   = info_r['hub']
    curl    = EN_BASE + 'category/' + cslug + '.html'
    hub_name  = info_r['hub_name']
    hub_lower = info_r.get('hub_lower') or hub_name.lower()

    cbooks = {}
    for _slug, _name_en, _name_ko in members:
        for b in celebs[_name_ko]['books']:
            if not b.get('title_en'):
                continue
            t = plain_en(b['title_en'])
            if not t:
                continue
            hit = cbooks.setdefault(t, {'readers': [], 'ko': b['title'],
                                        'author': plain_en(b.get('author_en') or b['author'])})
            if _name_en not in hit['readers']:
                hit['readers'].append(_name_en)
    ranked = sorted(cbooks.items(), key=lambda kv: (-len(kv[1]['readers']), kv[0].lower()))
    shared = [x for x in ranked if len(x[1]['readers']) >= 2]

    n_people, n_books = len(members), len(cbooks)
    c_title = 'What ' + hub_name + ' Read — Books & Reading List Archive'
    if hub_name == 'K-Pop Idols':
        # 'kpop idol read' 류 검색어: 하이픈 없는 표기와 동사 read를 제목에 같이 둔다.
        c_title = 'What Do Kpop Idols Read? K-Pop Idol Reading List & Books'
    picks = [t for t, _ in ranked[:2]]
    c_desc = (str(n_people) + ' ' + hub_lower + ' and the ' + str(n_books)
              + ' books they have read or recommended'
              + ((', including ' + ' and '.join(picks)) if len(picks) == 2 else '')
              + ('. Find out what your bias reads — every entry keeps its source.'
                 if hub_name == 'K-Pop Idols' else '. Every entry keeps its source.'))
    if len(c_desc) > 165:
        c_desc = (str(n_people) + ' ' + hub_lower + ' and the ' + str(n_books)
                  + ' books they have read or recommended, each traced to the interview, '
                  'video or post it came from.')

    c_ld = clean_none({
        '@context': 'https://schema.org',
        '@type': 'CollectionPage',
        'name': c_title,
        'url': curl,
        'inLanguage': 'en',
        'description': c_desc,
        'isPartOf': {'@type': 'WebSite', 'name': 'My Bias Book', 'url': EN_BASE},
        'hasPart': {
            '@type': 'ItemList',
            'name': hub_name + ' in this archive',
            'numberOfItems': n_people,
            'itemListElement': [
                {'@type': 'ListItem', 'position': i + 1,
                 'item': {'@type': 'Person', 'name': plain_en(m[1]),
                          'jobTitle': info_r['label'],
                          'url': EN_BASE + 'share/' + m[0] + '.html'}}
                for i, m in enumerate(members)
            ],
        },
    })
    c_breadcrumb = {
        '@context': 'https://schema.org',
        '@type': 'BreadcrumbList',
        'itemListElement': [
            {'@type': 'ListItem', 'position': 1, 'name': 'Home', 'item': EN_BASE},
            {'@type': 'ListItem', 'position': 2, 'name': hub_name, 'item': curl},
        ],
    }

    head = (
        '<!DOCTYPE html>\n'
        '<html lang="en">\n'
        '<head>\n' + GA_TAG +
        '  <meta charset="utf-8">\n'
        '  <meta name="viewport" content="width=device-width, initial-scale=1">\n'
        '  <title>' + esc(c_title) + ' | My Bias Book</title>\n'
        '  <meta name="description" content="' + esc(c_desc) + '">\n'
        '  <meta name="robots" content="index, follow, max-image-preview:large, max-snippet:-1">\n'
        '  <meta property="og:title" content="' + esc(c_title) + '">\n'
        '  <meta property="og:description" content="' + esc(c_desc) + '">\n'
        '  <meta property="og:url" content="' + esc(curl) + '">\n'
        '  <meta property="og:type" content="website">\n'
        '  <meta property="og:locale" content="en_US">\n'
        '  <meta property="og:site_name" content="My Bias Book">\n'
        '  <meta property="og:image" content="' + OG_SITE_EN + '">\n'
        '  <meta name="twitter:card" content="summary_large_image">\n'
        '  <link rel="canonical" href="' + esc(curl) + '">\n'
        '  <link rel="icon" href="' + BASE + 'favicon.svg" type="image/svg+xml">\n'
        '  <script type="application/ld+json">\n  '
        + json.dumps(c_ld, ensure_ascii=False, indent=2) + '\n  </script>\n'
        '  <script type="application/ld+json">\n  '
        + json.dumps(c_breadcrumb, ensure_ascii=False, indent=2) + '\n  </script>\n'
    )
    _v2_lang = 'en'
    _names_ko = [m[2] for m in members]
    _c_rows = [(t, i['author'], i['readers']) for t, i in _hub_books(_names_ko) if book_title_en.get(t)][:40]
    _c_tabs = ('      <div class="tabs">' + ''.join(
        '<a href="' + EN_BASE + 'category/' + EN_ROLE_INFO[r]['hub'] + '.html"'
        + (' class="on" aria-current="page"' if r == _role else '') + '>' + esc(EN_ROLE_INFO[r]['hub_name']) + '</a>'
        for r in sorted(en_role_members, key=lambda x: -len(en_role_members[x]))) + '</div>\n')
    page = _v2_page(
        head, 'KOREAN CELEBRITY READING LISTS', 'What ' + esc(hub_name) + ' Read',
        ['Book recommendations and full reading lists from <strong>' + str(n_people)
         + ' ' + esc(hub_lower) + '</strong> — ' + str(n_books) + ' books in all'
         + ((', ' + str(len(shared)) + ' of them read by more than one person') if shared else '')
         + '. Each entry links to the interview, YouTube video or SNS post it came from.']
        + (['Looking for a kpop idol reading list? This page collects what kpop idols read, '
            'from BTS, SEVENTEEN, IVE and aespa members to solo singers, with the source '
            'for every book.'] if hub_name == 'K-Pop Idols' else [])
        + ['These are Korean stars, so most of the books are Korean editions. '
           'Where an official English translation exists it is shown; otherwise the Korean '
           'title is kept next to a working translation so you can search for it directly.'],
        _c_tabs,
        [('', 'Books ' + hub_lower + ' have read',
          ('Showing the ' + str(len(_c_rows)) + ' most shared of ' + str(n_books)
           + ' books. Open a name below for a full reading list.') if len(ranked) > 40 else '',
          _v2_book_rows(_c_rows, hub_lower)),
         ('', hub_name + ' in this archive (' + str(n_people) + ')',
          'Pick a name to see everything they have read.', _v2_people(_names_ko))],
        {'idol': IDOL_HUB_URL, 'actor': ACTOR_HUB_URL, 'musician': MUSICIAN_HUB_URL}.get(_role, BASE))
    _v2_lang = 'ko'
    write_if_changed('en/category/' + cslug + '.html', page)
    en_category_pages.append((cslug, _role, n_people, n_books))

print(f"✅ /en/category/ 직업 페이지: {len(en_category_pages)}개")


# ── /en/share/ranking.html — 영문 랭킹 ───────────────────────────────
# 한국어 share/ranking.html과 같은 자리. 출판사 순위는 영어권 독자에게 의미가
# 없어 빼고, 대신 가장 많이 읽은 셀럽 순위를 넣는다.

EN_PAGE_CSS = (
    '    body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; max-width: 900px; margin: 0 auto; padding: 20px; color: #222; background: #fcfaf5; line-height: 1.6; }\n'
    '    nav { margin: 16px 0; font-size: 13px; }\n'
    '    h1 { font-size: 28px; margin: 0 0 6px; font-weight: 900; }\n'
    '    h2 { font-size: 19px; margin: 32px 0 12px; padding-bottom: 4px; border-bottom: 2px solid #000; font-weight: 800; }\n'
    '    table { width: 100%; border-collapse: collapse; margin-bottom: 24px; background: #fff; }\n'
    '    th, td { border: 1px solid #ddd; padding: 8px; text-align: left; font-size: 14px; vertical-align: top; }\n'
    '    th { background: #f5f5f0; }\n'
    '    .ko { color: #888; font-size: 12px; }\n'
    '    a { color: #2563eb; text-decoration: none; }\n'
    '    a:hover { text-decoration: underline; }\n'
)

en_rank_url = EN_BASE + 'share/ranking.html'
_en_pool_set = set(en_book_pool)


_en_top_books = sorted(merge_title_variants(book_celebs.items()), key=lambda x: (-len(x[1]['celebs']), x[0]))[:30]
_en_auth_cnt, _en_auth_name = {}, {}
for _i in celebs.values():
    for _b in _i['books']:
        _a = _b['author'].strip()
        if not _a:
            continue
        _en_auth_cnt[_a] = _en_auth_cnt.get(_a, 0) + 1
        if _b.get('author_en') and _a not in _en_auth_name:
            _en_auth_name[_a] = plain_en(_b['author_en'])
_en_top_readers = sorted(en_celeb_order,
                         key=lambda n: (-sum(1 for b in celebs[n]['books'] if b.get('title_en')),
                                        plain_en(celebs[n]['name_en']).lower()))

_en_rank_ld = json.dumps({
    '@context': 'https://schema.org', '@type': 'ItemList',
    'name': 'Books most read by Korean celebrities — Top 30',
    'numberOfItems': len(_en_top_books),
    'itemListElement': [
        {'@type': 'ListItem', 'position': i + 1,
         'name': plain_en(book_title_en[t]) if t in _en_pool_set else t,
         'url': (make_en_book_url(book_title_en[t]) if t in _en_pool_set else make_book_url(t))}
        for i, (t, _bi) in enumerate(_en_top_books)],
}, ensure_ascii=False, indent=2)
_en_rank_bc = json.dumps({
    '@context': 'https://schema.org', '@type': 'BreadcrumbList',
    'itemListElement': [
        {'@type': 'ListItem', 'position': 1, 'name': 'Home', 'item': EN_BASE},
        {'@type': 'ListItem', 'position': 2, 'name': 'Most-read books ranking', 'item': en_rank_url}],
}, ensure_ascii=False, indent=2)

_en_rank_head = (
    '<!DOCTYPE html>\n<html lang="en">\n<head>\n' + GA_TAG +
    '  <meta charset="utf-8">\n'
    '  <meta name="viewport" content="width=device-width, initial-scale=1">\n'
    '  <title>Books Korean Celebrities Read Most — K-pop &amp; K-drama Star Ranking | My Bias Book</title>\n'
    '  <meta name="description" content="The 30 books most often read by K-pop idols and K-drama actors, the authors they return to, and the celebrities with the longest reading lists.">\n'
    '  <meta name="robots" content="index, follow, max-image-preview:large, max-snippet:-1">\n'
    '  <meta property="og:title" content="Most-read books among Korean celebrities | My Bias Book">\n'
    '  <meta property="og:url" content="' + en_rank_url + '">\n'
    '  <meta property="og:type" content="website">\n'
    '  <meta property="og:locale" content="en_US">\n'
    '  <meta property="og:image" content="' + OG_SITE_EN + '">\n'
    '  <link rel="canonical" href="' + en_rank_url + '">\n'
    '  <link rel="alternate" hreflang="en" href="' + en_rank_url + '">\n'
    '  <link rel="alternate" hreflang="ko" href="' + BASE + 'share/ranking.html">\n'
    '  <link rel="alternate" hreflang="x-default" href="' + BASE + 'share/ranking.html">\n'
    '  <link rel="icon" href="' + BASE + 'favicon.svg" type="image/svg+xml">\n'
    '  <script type="application/ld+json">\n  ' + _en_rank_bc + '\n  </script>\n'
    '  <script type="application/ld+json">\n  ' + _en_rank_ld + '\n  </script>\n'
)
_v2_en_by_author = {}
for _t, _bi in book_celebs.items():
    if (_bi.get('author') or '').strip() and book_title_en.get(_t):
        _v2_en_by_author.setdefault(_bi['author'].strip(), []).append(_t)
for _k in _v2_en_by_author:
    _v2_en_by_author[_k].sort(key=lambda t: (-len(book_celebs[t]['celebs']), t))
_v2_lang = 'en'
write_if_changed('en/share/ranking.html', _v2_page(
    _en_rank_head, 'RANKING', 'What Korean celebrities read most',
    ['Counted across <strong>' + str(len(celebs)) + '</strong> K-pop idols, K-drama and K-movie actors, musicians '
     'and other Korean celebrities in the archive. Every entry is linked to the interview, video or SNS post '
     'where it came up.'],
    '      <div class="jump"><a href="#readers">Top 30 readers</a><a href="#books">Top 30 books</a>'
    '<a href="#authors">Top 20 authors</a></div>\n',
    [('readers', 'Longest reading lists',
      'Ranked by confirmed books. Not everyone shares what they read, so take it lightly.',
      rank_panels(_v2_readers_rank, _en_top_readers, 30, en=True)),
     ('books', 'Top 30 books', 'Ranked by how many celebrities have read them.',
      _v2_book_rows([(t, bi['author'], sorted(bi['celebs'], key=lambda n: _v2_cname(n).lower()))
                     for t, bi in _en_top_books], 'celebrities')),
     ('authors', 'Top 20 authors', 'The number is how many times their books were mentioned.',
      '      <ol class="list">\n' + ''.join(
          '      <li><span class="rk">' + str(i + 1) + '</span><div class="tx"><h3>'
          + esc(_en_auth_name.get(a) or a)
          + ((' <small class="ko">' + esc(a) + '</small>') if _en_auth_name.get(a) else '')
          + '</h3><p class="meta"><span class="cnt" style="margin:0">' + str(c)
          + '</span></p>' + _v2_strip(_v2_en_by_author.get(a, [])) + '</div></li>\n'
          for i, (a, c) in enumerate(sorted(_en_auth_cnt.items(), key=lambda x: (-x[1], x[0]))[:20]))
      + '      </ol>\n')],
    BASE + 'share/ranking.html'))
_v2_lang = 'ko'
print("✅ /en/ 랭킹 페이지 생성: en/share/ranking.html")

# ── /en/list/*.html — 주제별 목록 ──────────────────────────────────
# "korean novels kpop idols read"처럼 주제로 찾는 검색어용. 사람·그룹·직업 페이지와
# 겹치지 않게 책의 분야(예스24 카테고리)로 나눈다.
# (slug, 분야 경로에 든 말, 짧은 이름, 제목)
EN_LISTS = [
    ('korean-novels', ('한국소설',), 'Korean Novels', 'Korean Novels K-Pop Idols & K-Drama Actors Read'),
    ('korean-essays', ('한국 에세이',), 'Korean Essays', 'Korean Essay Books K-Pop Idols & K-Drama Actors Read'),
    ('korean-poetry', ('한국시', '한국 시'), 'Korean Poetry', 'Korean Poetry K-Pop Idols & K-Drama Actors Read'),
    ('japanese-novels', ('일본소설',), 'Japanese Novels', 'Japanese Novels K-Pop Idols & K-Drama Actors Read'),
]
try:
    with open('data/categories.json', encoding='utf-8') as f:
        _list_cats = json.load(f).get('books') or {}
except Exception as e:
    print(f"⚠️ categories.json 로드 실패: {e}")
    _list_cats = {}


def _in_list(title, words):
    cats = (_list_cats.get(title) or {}).get('cats') or []
    # 첫 경로가 대표 분류다
    return bool(cats) and any(part.startswith(words) for part in cats[0].get('path', []))


_v2_lang = 'en'
_list_pool = merge_title_variants(book_celebs.items())
_list_rows = {}
for _lslug, _words, _short, _ltitle in EN_LISTS:
    _rows = []
    for t, bi in _list_pool:
        if t not in book_title_en or not _in_list(t, _words):
            continue
        rd = sorted((n for n in bi['celebs'] if n in en_celeb_pos), key=lambda n: _v2_cname(n).lower())
        if rd:
            _rows.append((t, bi['author'], rd))
    if len(_rows) >= 10:
        _list_rows[_lslug] = sorted(_rows, key=lambda r: (-len(r[2]), _v2_bname(r[0]).lower()))
en_list_pages = [x for x in EN_LISTS if x[0] in _list_rows]

os.makedirs('en/list', exist_ok=True)
for _lslug, _words, _short, _ltitle in en_list_pages:
    _all = _list_rows[_lslug]
    _rows = _all[:40]
    _url = EN_BASE + 'list/' + _lslug + '.html'
    _picks = ', '.join(_v2_bname(r[0]) for r in _rows[:3])
    # 'Korean poetry' → 'Korean poetry books' (나라 이름은 대문자로 둔다)
    _adj, _kind = _short.split()
    _noun = _adj + ' ' + ('poetry books' if _kind == 'Poetry' else _kind.lower())
    _desc_l = str(len(_all)) + ' ' + _noun + ' read by Korean stars, ranked by readers: ' + _picks + '.'
    if len(_desc_l) > 165:
        _desc_l = str(len(_all)) + ' ' + _noun + ' read by K-pop idols and K-drama actors, ranked by readers.'
    _ld = json.dumps({
        '@context': 'https://schema.org', '@type': 'CollectionPage', 'name': _ltitle, 'url': _url,
        'inLanguage': 'en', 'description': _desc_l,
        'isPartOf': {'@type': 'WebSite', 'name': 'My Bias Book', 'url': EN_BASE},
        'mainEntity': {'@type': 'ItemList', 'numberOfItems': len(_rows), 'itemListElement': [
            {'@type': 'ListItem', 'position': i + 1, 'name': _v2_bname(r[0])}
            for i, r in enumerate(_rows)]},
    }, ensure_ascii=False, indent=2)
    _head = (
        '<!DOCTYPE html>\n<html lang="en">\n<head>\n' + GA_TAG +
        '  <meta charset="utf-8">\n'
        '  <meta name="viewport" content="width=device-width, initial-scale=1">\n'
        '  <title>' + esc(_ltitle) + ' | My Bias Book</title>\n'
        '  <meta name="description" content="' + esc(_desc_l) + '">\n'
        '  <meta name="robots" content="index, follow, max-image-preview:large, max-snippet:-1">\n'
        '  <meta property="og:title" content="' + esc(_ltitle) + '">\n'
        '  <meta property="og:description" content="' + esc(_desc_l) + '">\n'
        '  <meta property="og:url" content="' + esc(_url) + '">\n'
        '  <meta property="og:type" content="website">\n'
        '  <meta property="og:locale" content="en_US">\n'
        '  <meta property="og:site_name" content="My Bias Book">\n'
        '  <meta property="og:image" content="' + OG_SITE_EN + '">\n'
        '  <link rel="canonical" href="' + esc(_url) + '">\n'
        '  <link rel="icon" href="' + BASE + 'favicon.svg" type="image/svg+xml">\n'
        '  <script type="application/ld+json">\n  ' + _ld + '\n  </script>\n'
    )
    _tabs = ('      <div class="tabs">' + ''.join(
        '<a href="' + EN_BASE + 'list/' + s2 + '.html"'
        + (' class="on" aria-current="page"' if s2 == _lslug else '') + '>' + esc(sh2) + '</a>'
        for s2, _w, sh2, _t in en_list_pages) + '</div>\n')
    write_if_changed('en/list/' + _lslug + '.html', _v2_page(
        _head, 'READING LISTS BY TOPIC', esc(_ltitle),
        [str(len(_all)) + ' ' + _noun + ' that Korean celebrities have read or recommended, '
         'ranked by how many of them picked each one. Every reader\'s page links to the original source.',
         'Titles marked with an asterisk are working translations: we could not confirm an English edition. '
         'Search by the original title to find the book.'],
        _tabs,
        [('', 'Most-read ' + _noun,
          ('Showing the top ' + str(len(_rows)) + ' of ' + str(len(_all)) + '.') if len(_all) > 40 else '',
          _v2_book_rows(_rows, 'celebrities'))]))
_v2_lang = 'ko'
print(f"✅ /en/list/ 주제 목록: {len(en_list_pages)}개")

# ── 영문 검색 색인 (assets/v2/search-en.json) ─────────────────────────
# 새 디자인 영문 페이지의 검색창이 읽는다.
# [표시 이름, 찾을 말(소문자·공백 없음), 덧붙는 말, 주소, 0=사람/1=책, 읽은 사람 수]
_v2_lang = 'en'
_v2_norm = lambda s: re.sub(r'\s+', '', (s or '').lower())
_v2_en_index = [[_v2_cname(n), _v2_norm(_v2_cname(n) + n), str(_v2_en_count(n)) + ' books', _v2_curl(n), 0, 0]
                for n in en_celeb_order]
for _t in book_title_en:
    _rd = [n for n in book_celebs.get(_t, {}).get('celebs', []) if n in en_celeb_pos]
    if not _rd:
        continue
    _v2_en_index.append([
        _v2_bname(_t), _v2_norm(_v2_bname(_t) + _t + _v2_aname(_t, book_celebs[_t].get('author'))),
        ('Read by ' + str(len(_rd))) if len(_rd) >= 2 else ('Read by ' + _v2_cname(_rd[0])),
        _v2_burl(_t) or _v2_curl(_rd[0]), 1, len(_rd)])
write_if_changed('assets/v2/search-en.json', json.dumps(_v2_en_index, ensure_ascii=False, separators=(',', ':')))
_v2_lang = 'ko'


# ── /en/updates.html — 영문 업데이트 내역 ────────────────────────────
# 한국어 updates.html과 같은 git 로그를 영어로. 목록성 페이지라 검색 대상에선 뺀다.

def _en_update_item(e):
    names = sorted(e['celebs'].keys(), key=lambda n: (n not in en_celeb_pos, n))
    chips = ', '.join(en_celeb_link(n) for n in names)
    d = datetime.date.fromisoformat(e['date_iso'])
    return ('  <li><time datetime="' + e['date_iso'] + '"><strong>' + d.strftime('%b %d, %Y').replace(' 0', ' ')
            + '</strong></time> — ' + str(e['celeb_count']) + ' celebrit' + ('y' if e['celeb_count'] == 1 else 'ies')
            + ', ' + str(e['book_count']) + ' book' + ('s' if e['book_count'] != 1 else '') + ' added'
            + ((' (' + str(e['new_celeb_count']) + ' new)') if e['new_celeb_count'] else '')
            + '<br>' + chips + '</li>')


write_if_changed('en/updates.html', _v2_detail(
    '<!DOCTYPE html>\n<html lang="en">\n<head>\n' + GA_TAG +
    '  <meta charset="utf-8">\n'
    '  <meta name="viewport" content="width=device-width, initial-scale=1">\n'
    '  <title>What\'s new — recently added reading lists | My Bias Book</title>\n'
    '  <meta name="description" content="Recently added books and Korean celebrities in the My Bias Book archive.">\n'
    '  <meta name="robots" content="noindex, follow">\n'
    '  <link rel="canonical" href="' + EN_BASE + 'updates.html">\n'
    '  <link rel="icon" href="' + BASE + 'favicon.svg" type="image/svg+xml">\n'
    '  <style>\n' + EN_PAGE_CSS
    + '    ul.upd { list-style: none; padding: 0; }\n'
    '    ul.upd li { background: #fff; border: 2px solid #000; box-shadow: 3px 3px 0 0 #000; padding: 12px 14px; margin-bottom: 12px; font-size: 14px; }\n'
    '  </style>\n'
    '</head>\n<body>\n'
    '  <h1>What\'s new 📕</h1>\n'
    '  <p>Books and people recently added to the archive.</p>\n'
    '  <ul class="upd">\n'
    + ('\n'.join(_en_update_item(e) for e in update_entries) or '  <li>No updates yet.</li>')
    + '\n  </ul>\n'
    '</body>\n</html>', 'en', BASE + 'updates.html'))
print(f"✅ /en/updates.html 생성 ({len(update_entries)} 항목)")


# /en/index.html — 영문 랜딩 페이지 (메인 한국어 사이트와 동일한 Tailwind/Neo 디자인)
en_celeb_pages.sort(key=lambda x: x[1].lower())  # name_en 알파벳 정렬

# 셀럽 카드 (사진 + 이름 + 책 권수). 책 권수는 영문 책만 카운트.
en_celeb_cards = []
for slug, name_en, name_ko in en_celeb_pages:
    info = celebs[name_ko]
    en_book_count = sum(1 for b in info['books'] if b.get('title_en'))
    img = info['img']
    en_celeb_cards.append(
        '    <a href="share/' + slug + '.html" id="celeb-card-' + slug + '" data-celeb-card '
        'data-ko="' + esc(name_ko) + '" data-en="' + esc(plain_en(name_en)) + '" '
        'data-q="' + esc((name_en + ' ' + name_ko).lower()) + '" class="group flex flex-col">\n'
        '      <div class="aspect-square overflow-hidden border-2 border-ink shadow-neo-sm bg-white group-hover:shadow-neo group-hover:-translate-y-0.5 transition-all">\n'
        '        <img src="' + esc(img) + '" alt="' + esc(name_en) + ' profile" loading="lazy" '
        'class="w-full h-full object-cover" referrerpolicy="no-referrer">\n'
        '      </div>\n'
        '      <div class="mt-2">\n'
        '        <p class="font-black text-sm md:text-base leading-tight word-break-keep">' + esc(name_en) + '</p>\n'
        '        <p class="font-sans text-[10px] md:text-xs text-muted">' + esc(name_ko) + ' · '
        + str(en_book_count) + ' book' + ('s' if en_book_count != 1 else '') + '</p>\n'
        '      </div>\n'
        '    </a>'
    )
en_celeb_grid = re.sub(r'\n\s+', '\n', '\n'.join(en_celeb_cards))  # 들여쓰기는 용량만 먹는다

# 가장 많은 책을 읽은 셀럽 18명 (데스크톱 6열 × 3줄). 한국어 메인의 '내 최애가 읽은 책'과 같은 구성.
# 영문 책 권수 기준으로 뽑고, 같으면 영문 이름순.
EN_TOP_READERS = 18
_top_all = sorted(
    en_celeb_pages,
    key=lambda x: (-sum(1 for b in celebs[x[2]]['books'] if b.get('title_en')), x[1].lower())
)
_top_by_ko = {x[2]: x for x in _top_all}


def _en_top_card(name_ko):
    slug, name_en, _ko = _top_by_ko[name_ko]
    info = celebs[name_ko]
    _titles = [b['title_en'] for b in info['books'] if b.get('title_en')]
    _n = len(_titles)
    _summary = ' · '.join(_titles[:2]) + (' & more' if _n > 2 else '')
    return (
        '      <a href="share/' + slug + '.html" class="border-2 border-ink bg-white shadow-neo flex flex-col group overflow-hidden no-underline text-ink">\n'
        '        <div class="w-full aspect-square bg-paper-dark border-b-2 border-ink overflow-hidden">\n'
        '          <img src="' + esc(info['img']) + '" alt="' + esc(name_en) + ' profile" loading="lazy" '
        'class="w-full h-full object-cover group-hover:scale-105 transition-transform duration-300" referrerpolicy="no-referrer">\n'
        '        </div>\n'
        '        <div class="p-3 text-center flex-1 flex flex-col justify-center bg-white">\n'
        '          <p class="font-black text-sm mb-1 truncate">' + esc(name_en) + '</p>\n'
        '          <p class="font-sans font-bold text-[10px] bg-neo-yellow border border-ink px-1.5 py-0.5 inline-block mx-auto mb-2 shadow-neo-sm">'
        + str(_n) + ' book' + ('s' if _n != 1 else '') + '</p>\n'
        '          <p class="text-[10px] text-muted truncate">' + esc(_summary) + '</p>\n'
        '        </div>\n'
        '      </a>'
    )


def _en_top_grid(names):
    return ('    <div class="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-4 md:gap-6">\n'
            + '\n'.join(_en_top_card(n) for n in names) + '\n    </div>\n')


en_top_panels = (rank_panels(_en_top_grid, [x[2] for x in _top_all], EN_TOP_READERS, en=True)
                 if _top_all else '')

# 셀럽 검색용: 영문명 → (slug, 영문명) 매핑. 책 검색 결과에서 '누가 읽었는지' 보여줄 때 쓴다.
en_celeb_by_ko = {name_ko: (slug, name_en) for slug, name_en, name_ko in en_celeb_pages}

# 책 카드 (커버 + 제목 + 셀럽 수) + 책 검색용 데이터 (제목으로 검색하면 읽은 사람을 보여준다)
en_book_cards = []
en_search_books = []
# 한국어 메인 '여러 명이 읽은 책'처럼 읽은 사람이 많은 순, 같으면 제목 순
for slug, t_en, t_ko in sorted(en_book_pages,
                               key=lambda x: (-len(book_celebs[x[2]]['celebs']), x[1].lower())):
    binfo = book_celebs[t_ko]
    cover = binfo.get('coverUrl', '')
    cover_img = ''
    if cover and cover.startswith('http'):
        cover_img = ('<img src="' + esc(cover) + '" alt="' + esc(t_en) + ' cover" loading="lazy" '
                     'class="w-full h-full object-cover">')
    n_celebs = len(binfo['celebs'])
    book_readers_en = [
        {'name': plain_en(en_celeb_by_ko[c][1]), 'slug': en_celeb_by_ko[c][0], 'ko': c}
        for c in sorted(binfo['celebs']) if c in en_celeb_by_ko
    ]
    en_search_books.append({
        'title': plain_en(t_en), 'title_ko': t_ko, 'slug': slug,
        'author': plain_en(book_author_en.get(t_ko) or binfo['author']),
        'author_ko': binfo['author'],
        # 원제·저자 원어 이름(ノルウェイの森, 村上春樹)으로도 찾아지게
        'orig': (resolve_original(t_ko, binfo['author']) or ('',))[0],
        'author_orig': (resolve_author_native(binfo['author']) or ('',))[0],
        'cover': cover if cover.startswith('http') else '',
        'n': n_celebs,
        'readers': book_readers_en,
    })
    # 너무 길어서 처음 20권만 보여주고 나머지는 'Show more'로 편다 (HTML에는 모두 남긴다)
    _more_cls = ' hidden en-book-more' if len(en_book_cards) >= 20 else ''
    en_book_cards.append(
        '    <a href="share/book/' + slug + '.html" data-q="'
        + esc((t_en + ' ' + t_ko).lower()) + '" class="group flex flex-col' + _more_cls + '">\n'
        '      <div class="aspect-[3/4] overflow-hidden border-2 border-ink shadow-neo-sm bg-paper-dark group-hover:shadow-neo group-hover:-translate-y-0.5 transition-all">\n'
        '        ' + cover_img + '\n'
        '      </div>\n'
        '      <div class="mt-2">\n'
        '        <p class="font-black text-xs md:text-sm leading-tight word-break-keep">' + esc(t_en) + '</p>\n'
        '        <p class="font-sans text-[10px] text-muted">' + esc(t_ko) + ' · '
        + str(n_celebs) + ' celebs</p>\n'
        '      </div>\n'
        '    </a>'
    )
en_book_grid = re.sub(r'\n\s+', '\n', '\n'.join(en_book_cards))


# /en/ 허브에 얹을 '그룹으로 찾기' 칸. 사람 이름을 모르는 해외 방문자는
# 그룹부터 찾으므로 목록으로 들어가는 문을 하나 더 둔다.
en_group_chips = '\n'.join(
    '    <a href="group/' + gslug + '.html" class="flex flex-col justify-between border-2 border-ink '
    'bg-white shadow-neo-sm hover:shadow-neo hover:-translate-y-0.5 transition-all px-3 py-2.5"'
    + ((' style="' + group_box_style(group)[0] + '"') if group_box_style(group)[0] else '') + '>\n'
    '      <span class="font-black text-sm md:text-base leading-tight word-break-keep">' + esc(group) + '</span>\n'
    '      <span class="font-sans text-[10px] md:text-xs font-bold opacity-80">' + str(n_m) + ' members · '
    + str(n_b) + ' books</span>\n'
    '    </a>'
    for gslug, group, n_m, n_b in sorted(en_group_pages, key=lambda g: (-g[2], g[1].lower()))
)

# 직업으로 찾는 문 — "korean actors", "k-drama stars"로 들어온 사람이
# 아이돌 목록만 보고 되돌아가지 않게 한다.
en_category_chips = '\n'.join(
    '    <a href="category/' + cslug + '.html" class="flex flex-col justify-between border-2 border-ink '
    'bg-white shadow-neo-sm hover:shadow-neo hover:-translate-y-0.5 transition-all px-3 py-2.5">\n'
    '      <span class="font-black text-sm md:text-base leading-tight word-break-keep">'
    + esc(EN_ROLE_INFO[role]['hub_name']) + '</span>\n'
    '      <span class="font-sans text-[10px] md:text-xs text-muted">' + str(n_p) + ' people · '
    + str(n_b) + ' books</span>\n'
    '    </a>'
    for cslug, role, n_p, n_b in sorted(en_category_pages, key=lambda c: -c[2])
)

# 해외 방문자가 실제로 치는 문장들. 사람 이름을 모른 채 "what do kpop idols
# read" 처럼 물어보는 검색이 많은데, 그 말에 답하는 문장이 사이트에 한 줄도
# 없었다. 눈에 보이는 본문으로 넣고 FAQPage로도 표시해 둔다.
EN_FAQ = [
    ('What does my bias read?',
     'Search for your bias by name, or open the group page to see every member side by side. '
     'Each reading list shows the books a K-pop idol has read or recommended, with the interview, '
     'YouTube video or social post where it came up. '
     + str(len(en_celeb_pages)) + ' idols and actors are covered so far.'),
    ('What books do K-pop idols read?',
     'Across ' + str(len(en_celeb_pages)) + ' idols and actors in this archive, the books that come up '
     'most are Korean literary fiction and essays — Kim Ae-ran, Baek Se-hee, Kim Cho-yeop — '
     'alongside translated classics like Demian and The Unbearable Lightness of Being. '
     'Every reading list on this site is built from a source you can open and check yourself.'),
    ('What do K-drama and K-movie actors read?',
     'Korean actors turn up here as often as idols — '
     + str(sum(n_p for _c, r, n_p, _b in en_category_pages if r == 'actor'))
     + ' of them so far. Their picks lean towards Korean literary fiction, essays and '
     'scripts, and each one is linked to the interview, video or photo where it came up. '
     'The K-Drama & K-Movie Actors page collects every one of those reading lists in one place.'),
    ('Where do these book recommendations come from?',
     'Book recommendations are only part of it. The archive also includes books idols and actors '
     'said they were reading or mentioned in interviews, YouTube and V Live clips, variety shows, '
     'fan-cafe posts and Instagram stories, as well as books spotted in photo shoots and everyday photos. '
     'Books they wrote themselves, and the original books behind dramas or films they starred in, '
     'are not included. Every entry comes from a public Korean-language source and keeps its link. '
     'Nothing is inferred from rumours or fan speculation.'),
    ('Can I see the books by group instead of by person?',
     'Yes. The Browse by Group section above opens a page per group — '
     + ', '.join(g for _, g, _, _ in sorted(en_group_pages, key=lambda g: -g[2])[:4])
     + ' and more — showing every member side by side and which books more than one member has read.'),
    ('Are the books available in English?',
     'Many are. Korean titles are shown with the published English title when one exists. '
     'Where no official English edition was confirmed, the title is machine-translated and marked '
     'with an asterisk, with the Korean original shown next to it so you can search for it directly.'),
    ('How often is the archive updated?',
     'New entries are added as idols mention books, usually a few times a month. '
     'The Korean site carries the full archive of ' + str(len(celebs)) + ' people; '
     'English pages are published for the ones whose names and book titles have been checked.'),
]

en_faq_html = '\n'.join(
    '      <details class="border-2 border-ink bg-white shadow-neo-sm px-4 py-3">\n'
    '        <summary class="font-black text-sm md:text-base cursor-pointer word-break-keep">'
    + esc(q) + '</summary>\n'
    '        <p class="text-sm font-bold leading-relaxed text-muted mt-2 word-break-keep">'
    + esc(a) + '</p>\n'
    '      </details>'
    for q, a in EN_FAQ
)

en_faq_jsonld = json.dumps({
    '@context': 'https://schema.org',
    '@type': 'FAQPage',
    'mainEntity': [
        {'@type': 'Question', 'name': q,
         'acceptedAnswer': {'@type': 'Answer', 'text': a}}
        for q, a in EN_FAQ
    ],
}, ensure_ascii=False, indent=2)

en_index_show_tr_note = has_auto_translated(
    *[title_en for _, title_en, _ in en_book_pages],
)

en_index_jsonld = json.dumps({
    '@context': 'https://schema.org',
    '@type': 'WebSite',
    'name': 'My Bias Book',
    'alternateName': ['최애의 독서', 'Favorbook', 'Favorbook English', '推しの読書', '爱豆读书', '愛豆讀書',
                      'Buku Bias Favoritku', 'Sách Bias Đọc', 'K-pop Idol Books', 'K-Drama Actor Books',
                      'Korean Celebrity Book Archive'],
    'url': EN_BASE,
    'description': 'What Korean stars are reading — K-pop idols (BTS, IVE, SEVENTEEN, NewJeans), K-drama and K-movie actors, directors and musicians, with the interview, YouTube or SNS source behind every book.',
    'image': OG_SITE_EN,
    'inLanguage': 'en-US',
}, ensure_ascii=False, indent=2)

# 요즘 핫한 사람 — 한국어 메인과 같은 data/featured.json. 영문 페이지가 있는 사람만.
_, _, _feat = load_featured(celebs)
_en_feat = [p_['name'] for p_ in _feat if p_['name'] in en_celeb_pos]
en_featured_html = ''
if _en_feat:
    en_featured_html = (
        '  <section id="featured" class="w-full">\n'
        '    <h2 class="text-2xl md:text-3xl font-black mb-2 word-break-keep">🔥 Trending now</h2>\n'
        '    <p class="text-sm md:text-base font-bold text-muted mb-8 word-break-keep">'
        'Hand-picked people everyone is talking about right now.</p>\n'
        '    <div class="grid grid-cols-3 md:grid-cols-6 gap-3 md:gap-4" data-modal-group>\n'
        + '\n'.join(
            '      <a href="share/' + safe_en_filename(celebs[n]['name_en']) + '.html" '
            'data-ko="' + esc(n) + '" data-en="' + esc(plain_en(celebs[n]['name_en'])) + '" class="group flex flex-col">\n'
            '        <div class="aspect-square overflow-hidden border-2 border-ink shadow-neo-sm bg-white '
            'group-hover:shadow-neo group-hover:-translate-y-0.5 transition-all">'
            '<img src="' + esc(celebs[n]['img']) + '" alt="' + esc(plain_en(celebs[n]['name_en']))
            + ' profile" loading="lazy" class="w-full h-full object-cover" referrerpolicy="no-referrer"></div>\n'
            '        <p class="mt-2 font-black text-xs md:text-sm leading-tight word-break-keep">'
            + esc(plain_en(celebs[n]['name_en'])) + '</p>\n'
            '      </a>' for n in _en_feat)
        + '\n    </div>\n'
        '  </section>\n\n')

# 제보 — 영문 전용 구글 설문.
en_report_html = (
    '  <section id="report" class="w-full">\n'
    '    <a href="https://forms.gle/ioosSU2D2V3CHg2h8" target="_blank" rel="noopener" '
    'class="block border-4 border-ink bg-neo-mint shadow-neo hover:shadow-neo-lg hover:-translate-y-1 transition-all p-5 sm:p-7 no-underline text-ink">\n'
    '      <div class="flex flex-col sm:flex-row sm:items-center gap-4 sm:gap-6">\n'
    '        <div class="text-4xl sm:text-5xl leading-none">📮</div>\n'
    '        <div class="flex-1">\n'
    '          <h2 class="text-xl sm:text-2xl font-black mb-2 word-break-keep">Know a book your fave read? Tell us</h2>\n'
    '          <p class="text-xs sm:text-sm font-bold leading-relaxed word-break-keep text-ink/80">'
    'YouTube, interviews, SNS — anywhere works. Leave the name, the book title and a source link, '
    'and we will add it after checking.</p>\n'
    '        </div>\n'
    '        <span class="font-sans font-bold text-xs sm:text-sm tracking-widest uppercase border-2 border-ink bg-neo-yellow shadow-neo-sm px-5 py-2 whitespace-nowrap self-start sm:self-auto">Send a tip →</span>\n'
    '      </div>\n'
    '    </a>\n'
    '  </section>\n\n')

# 최근 업데이트 한 줄 + 랭킹 바로가기 (한국어 메인의 업데이트 배너 자리)
en_hero_links = (
    '    <div class="flex flex-wrap justify-center gap-2 mt-4">\n'
    + (('      <a href="updates.html" class="px-3 py-1.5 bg-white border-2 border-ink shadow-neo-sm hover:bg-neo-yellow '
        'hover:-translate-y-0.5 transition-all font-sans font-bold text-[11px] sm:text-xs text-ink">🆕 '
        + datetime.date.fromisoformat(update_entries[0]['date_iso']).strftime('%b %d').replace(' 0', ' ')
        + ' · ' + str(update_entries[0]['book_count'])
        + (' book' if update_entries[0]['book_count'] == 1 else ' books') + ' added →</a>\n') if update_entries else '')
    + '      <a href="share/ranking.html" class="px-3 py-1.5 bg-white border-2 border-ink shadow-neo-sm hover:bg-neo-yellow '
    'hover:-translate-y-0.5 transition-all font-sans font-bold text-[11px] sm:text-xs text-ink">🏆 Most-read books ranking →</a>\n'
    '    </div>\n')

# 셀럽 카드를 누르면 페이지 이동 대신 모달로 책 목록을 보여 준다 (한국어 메인과 같은 동작).
# 좌우 버튼·방향키·스와이프로 옆 사람으로 넘어간다. 데이터는 첫 클릭 때 data.json을 받는다.
# 새 탭(ctrl/cmd/가운데 클릭)과 크롤러는 원래 링크(영문 셀럽 페이지)를 그대로 따라간다.
EN_MODAL_HTML = """<div id="en-modal" class="hidden fixed inset-0 z-50 bg-black/60 flex items-center justify-center p-3" aria-hidden="true">
  <div id="en-modal-box" role="dialog" aria-modal="true" aria-labelledby="en-m-name" class="relative bg-white border-4 border-ink shadow-neo-lg w-full max-w-lg max-h-[88vh] overflow-y-auto p-5 sm:p-6">
    <button type="button" id="en-m-close" aria-label="Close" class="absolute top-2 right-2 w-9 h-9 border-2 border-ink bg-white hover:bg-neo-pink font-black">✕</button>
    <div class="flex items-center gap-4 mb-4 pr-10">
      <div class="relative flex-shrink-0">
        <img id="en-m-img" src="" alt="" class="w-20 h-20 rounded-full object-cover border-2 border-ink" referrerpolicy="no-referrer">
        <a id="en-m-credit" href="#" target="_blank" rel="nofollow noopener noreferrer" title="Image source" class="absolute bottom-0 right-0 text-[10px] leading-none px-1 py-0.5 bg-white/90 border border-gray-300 rounded-full opacity-60 hover:opacity-100">📷</a>
      </div>
      <div><h2 id="en-m-name" class="text-xl font-black leading-tight"></h2>
      <p id="en-m-sub" class="font-sans text-xs text-muted"></p></div>
    </div>
    <a id="en-m-full" href="#" class="block text-center font-sans font-bold text-sm border-2 border-ink bg-neo-yellow shadow-neo-sm px-4 py-2 mb-4 hover:-translate-y-0.5 transition-all">Full reading list with sources →</a>
    <ol id="en-m-books" class="flex flex-col gap-2"></ol>
    <div class="flex justify-between mt-4">
      <button type="button" id="en-m-prev" class="px-3 py-1.5 border-2 border-ink bg-white shadow-neo-sm font-sans font-bold text-xs disabled:opacity-30">← Prev</button>
      <span id="en-m-pos" class="font-sans text-xs text-muted self-center"></span>
      <button type="button" id="en-m-next" class="px-3 py-1.5 border-2 border-ink bg-white shadow-neo-sm font-sans font-bold text-xs disabled:opacity-30">Next →</button>
    </div>
    <p class="font-sans text-[10px] text-muted text-center mt-2">Swipe or use ← → keys to browse</p>
  </div>
</div>
<script>
(function () {
  var modal = document.getElementById("en-modal");
  if (!modal) return;
  var $ = function (id) { return document.getElementById(id); };
  var data = null, list = [], idx = 0;
  function esc(t) { return String(t || "").replace(/[&<>"]/g, function (c) { return {"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"}[c]; }); }
  function clean(t) { return String(t || "").replace(/\\s*\\*\\s*$/, "").replace(/^\\?/, ""); }
  function load() {
    if (data) return Promise.resolve(data);
    return fetch("DATA_URL").then(function (r) { return r.json(); })
      .then(function (j) { data = j.celebs || {}; return data; });
  }
  function render() {
    var card = list[idx], ko = card.ko, c = (data && data[ko]) || {books: []};
    var books = c.books.filter(function (b) { return b.title_en; });
    $("en-m-img").src = c.imageUrl || ""; $("en-m-img").alt = card.en + " profile photo";
    $("en-m-credit").href = c.imageUrl || "#";
    $("en-m-credit").classList.toggle("hidden", !c.imageUrl);
    $("en-m-name").textContent = card.en;
    $("en-m-sub").textContent = ko + " · " + books.length + " book" + (books.length === 1 ? "" : "s");
    $("en-m-books").innerHTML = books.map(function (b) {
      var a = clean(b.author_en || b.author);
      return '<li class="flex gap-3 items-start border-2 border-ink p-2">'
        + (b.coverUrl ? '<img src="' + esc(b.coverUrl) + '" alt="" loading="lazy" class="w-10 h-14 object-cover border border-ink flex-shrink-0">' : "")
        + '<div><p class="font-black text-sm leading-tight">' + esc(clean(b.title_en)) + "</p>"
        + '<p class="font-sans text-[11px] text-muted">' + esc(b.title) + (a ? " · " + esc(a) : "") + "</p></div></li>";
    }).join("");
    $("en-m-full").href = card.href;
    $("en-m-pos").textContent = (idx + 1) + " / " + list.length;
    $("en-m-prev").disabled = idx === 0;
    $("en-m-next").disabled = idx === list.length - 1;
    $("en-modal-box").scrollTop = 0;
  }
  function openList(items, i) {
    list = items; idx = Math.max(0, Math.min(i, items.length - 1));
    return load().then(function () {
      render();
      modal.classList.remove("hidden"); modal.setAttribute("aria-hidden", "false");
      document.body.style.overflow = "hidden"; $("en-m-close").focus();
    }).catch(function () { location.href = items[idx].href; });
  }
  function open(card) {
    var group = card.closest("[data-modal-group]") || document;
    var cards = Array.prototype.filter.call(group.querySelectorAll("a[data-ko]"),
      function (a) { return a.offsetParent !== null; });
    openList(cards.map(function (a) { return {ko: a.dataset.ko, en: a.dataset.en, href: a.href}; }),
             cards.indexOf(card));
  }
  // 검색 결과 패널에서도 같은 모달을 연다
  window.enModal = { openList: openList, load: load };
  function close() {
    modal.classList.add("hidden"); modal.setAttribute("aria-hidden", "true");
    document.body.style.overflow = "";
  }
  function go(d) { var n = idx + d; if (n >= 0 && n < list.length) { idx = n; render(); } }
  document.addEventListener("click", function (e) {
    var a = e.target.closest && e.target.closest("a[data-ko]");
    if (!a || e.ctrlKey || e.metaKey || e.shiftKey || e.button !== 0) return;
    e.preventDefault(); open(a);
  });
  $("en-m-close").addEventListener("click", close);
  $("en-m-prev").addEventListener("click", function () { go(-1); });
  $("en-m-next").addEventListener("click", function () { go(1); });
  modal.addEventListener("click", function (e) { if (e.target === modal) close(); });
  document.addEventListener("keydown", function (e) {
    if (modal.classList.contains("hidden")) return;
    if (e.key === "Escape") close();
    else if (e.key === "ArrowLeft") go(-1);
    else if (e.key === "ArrowRight") go(1);
  });
  var x0 = null, y0 = null;
  modal.addEventListener("touchstart", function (e) { x0 = e.touches[0].clientX; y0 = e.touches[0].clientY; }, {passive: true});
  modal.addEventListener("touchend", function (e) {
    if (x0 === null) return;
    var dx = e.changedTouches[0].clientX - x0, dy = e.changedTouches[0].clientY - y0;
    if (Math.abs(dx) > 50 && Math.abs(dx) > Math.abs(dy) * 1.5) go(dx < 0 ? 1 : -1);
    x0 = y0 = null;
  });
})();
</script>
""".replace('DATA_URL', BASE + 'data.json')

# ── 영문 홈 검색 ────────────────────────────────────────────────────
# 예전엔 글자를 칠 때마다 셀럽 목록으로 화면을 끌어내리고(scrollIntoView)
# 카드를 숨겼다 폈다 해서 페이지가 계속 출렁였다. 이제는 검색창 바로 밑에
# 결과 패널을 띄우고 페이지는 움직이지 않는다. 패널 안에서 사람·책을 나눠
# 보여 주고, 책을 누르면 그 자리에서 미리보기(표지·저자·읽은 사람)가 펼쳐진다.
en_search_people = [
    {'ko': n, 'en': plain_en(celebs[n]['name_en']),
     'slug': safe_en_filename(celebs[n]['name_en']),
     'img': celebs[n]['img'] if (celebs[n]['img'] or '').startswith('http') else '',
     'n': sum(1 for b in celebs[n]['books'] if b.get('title_en'))}
    for n in en_celeb_order
]

EN_SEARCH_SECTION = (
    '  <section id="search" class="max-w-xl mx-auto w-full flex flex-col gap-3">\n'
    '    <input id="en-search-input" type="search" autocomplete="off" spellcheck="false" '
    'placeholder="Search name, book title or author" '
    'class="w-full bg-white border-2 border-ink shadow-neo px-4 sm:px-6 py-3 sm:py-4 text-center text-base sm:text-lg '
    'font-sans font-bold tracking-wide focus:outline-none focus:shadow-neo-lg transition-shadow placeholder:text-muted/60">\n'
    '    <div id="en-search-bar" class="hidden flex items-center justify-center gap-3 flex-wrap">\n'
    '      <span id="en-search-summary" class="font-sans font-bold text-[11px] sm:text-xs tracking-wide text-muted"></span>\n'
    '      <button type="button" id="en-search-clear" class="font-sans font-bold text-[10px] sm:text-xs '
    'tracking-widest uppercase border-2 border-ink bg-white hover:bg-neo-pink shadow-neo-sm px-4 py-1.5 '
    'hover:-translate-y-0.5 transition-all">✕ Show all</button>\n'
    '    </div>\n'
    '  </section>\n'
    '\n'
    # 책으로 찾으면 그 책과 읽은 사람을 검색창 바로 밑에 먼저 보여 준다 (한국어 '📚 검색한 책')
    '  <section id="en-book-hits" class="hidden w-full">\n'
    '    <div class="flex items-end justify-between gap-3 mb-4">\n'
    '      <h2 class="text-xl md:text-2xl font-black word-break-keep">📚 Matching books</h2>\n'
    '      <span id="en-book-hits-count" class="font-sans font-bold text-[10px] sm:text-xs tracking-widest text-muted"></span>\n'
    '    </div>\n'
    '    <div id="en-book-hits-list" class="flex flex-col gap-3"></div>\n'
    '  </section>\n'
    '\n'
)

# 한국어 메인의 검색과 같은 방식. 화면을 억지로 스크롤하지 않고, 검색 중에는
# 검색창과 결과 사이의 칸을 접어서 결과가 검색창 바로 밑에 온다.
#  · 책 제목(영문·원제)·작가로 찾으면 '📚 Matching books' 카드가 먼저 나온다
#  · 셀럽 목록은 이름뿐 아니라 그 사람이 읽은 책 제목·작가로도 걸러진다
#  · 책으로만 걸렸으면 셀럽 목록은 책 카드의 이름표와 겹치므로 접는다
EN_SEARCH_JS = """<script>
(function () {
  var input = document.getElementById("en-search-input");
  if (!input) return;
  var bar = document.getElementById("en-search-bar");
  var summary = document.getElementById("en-search-summary");
  var hitsSec = document.getElementById("en-book-hits");
  var hitsList = document.getElementById("en-book-hits-list");
  var hitsCount = document.getElementById("en-book-hits-count");
  var celebSec = document.getElementById("celebs");
  var cards = Array.prototype.slice.call(document.querySelectorAll("#celebs [data-celeb-card]"));
  // 검색 색인은 따로 받는다 — HTML에 넣으면 구글봇이 읽는 2MB를 넘겨 페이지 뒷부분이 잘린다
  var people = [], books = [], byKo = {};
  var HIDE = ["about", "featured", "categories", "topics", "groups", "books", "top-readers", "ranking-link", "report", "faq"];
  var bookText = {};   // 셀럽 → 읽은 책 제목·작가 (data.json을 받은 뒤 채운다)
  var loaded = false, ready = false, timer = null;

  function esc(t) { return String(t || "").replace(/[&<>"]/g, function (c) { return {"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"}[c]; }); }
  function clean(t) { return String(t || "").replace(/\\s*\\*\\s*$/, "").replace(/^\\?/, ""); }
  function norm(t) { return String(t || "").toLowerCase().replace(/[-‐‑‒–—\\s]+/g, " ").trim(); }

  // 한 명만 읽은 책과 셀럽별 책 목록은 data.json에서 채운다 (첫 입력 때 한 번)
  function loadMore() {
    if (loaded || !window.enModal) return;
    loaded = true;
    fetch("search-index.json").then(function (r) {
      if (!r.ok) throw new Error(r.status);
      return r.json();
    }).then(function (index) {
      people = index.people; books = index.books;
      people.forEach(function (p) { byKo[p.ko] = p; });
      ready = true;
      if (input.value.trim()) run();
      return window.enModal.load();
    }).then(function (data) {
      var seen = {};
      books.forEach(function (b) { seen[b.title_ko] = true; });
      Object.keys(data).forEach(function (ko) {
        if (!byKo[ko]) return;
        var parts = [];
        (data[ko].books || []).forEach(function (b) {
          if (!b.title_en) return;
          parts.push(clean(b.title_en), b.title, clean(b.author_en), b.author);
          if (seen[b.title]) return;
          seen[b.title] = true;
          books.push({title: clean(b.title_en), title_ko: b.title, slug: "",
                      author: clean(b.author_en || b.author), author_ko: b.author,
                      publisher: b.publisher || "", cover: b.coverUrl || "", n: 1,
                      readers: [{name: byKo[ko].en, slug: byKo[ko].slug, ko: ko}]});
        });
        bookText[ko] = norm(parts.join(" "));
      });
      if (input.value.trim()) run();
    }).catch(function () { if (!ready) loaded = false; });
  }

  function bookCard(b, i) {
    var cover = b.cover
      ? '<img src="' + esc(b.cover) + '" alt="' + esc(b.title) + ' cover" loading="lazy" referrerpolicy="no-referrer" class="block w-full h-auto">'
      : '<div class="w-full aspect-[2/3] bg-paper-dark flex items-center justify-center text-2xl">📕</div>';
    var meta = [b.title_ko, b.author].filter(Boolean).map(esc).join(" · ");
    var chips = b.readers.map(function (r) {
      return '<button type="button" data-reader="' + esc(r.ko) + '" data-book="' + i + '" class="font-sans font-bold text-[10px] sm:text-xs border-2 border-ink bg-white shadow-neo-sm px-2.5 py-1 hover:bg-neo-mint hover:-translate-y-0.5 transition-all">' + esc(r.name) + "</button>";
    }).join("");
    var title = b.slug
      ? '<a href="share/book/' + esc(b.slug) + '.html" class="hover:underline decoration-2">' + esc(b.title) + "</a>"
      : esc(b.title);
    return '<div class="flex gap-3 sm:gap-4 bg-white border-2 border-ink shadow-neo p-3 sm:p-4">'
      + '<div class="w-[62px] sm:w-[74px] flex-none self-start border-2 border-ink overflow-hidden bg-paper-dark">' + cover + "</div>"
      + '<div class="min-w-0 flex-1">'
      + '<h3 class="text-sm sm:text-base font-black leading-snug word-break-keep">' + title + "</h3>"
      + '<p class="text-[11px] sm:text-xs font-bold text-muted mt-0.5 mb-2">' + meta + "</p>"
      + '<p class="text-[10px] sm:text-[11px] font-sans font-bold tracking-widest text-muted mb-1.5">READ BY ' + b.n
      + (b.readers.length < b.n ? " · " + b.readers.length + " with English pages" : "") + "</p>"
      + '<div class="flex flex-wrap gap-1.5">' + chips + "</div>"
      + "</div></div>";
  }

  var shownBooks = [];
  function run() {
    var q = norm(input.value);
    HIDE.forEach(function (id) { var el = document.getElementById(id); if (el) el.classList.toggle("hidden", !!q); });
    bar.classList.toggle("hidden", !q);
    var grid = document.getElementById("celeb-grid"), moreWrap = document.getElementById("celeb-more-wrap");
    if (grid) grid.classList.toggle("searching", !!q);
    if (!q) {
      hitsSec.classList.add("hidden"); hitsList.innerHTML = "";
      celebSec.classList.remove("hidden");
      cards.forEach(function (c) { c.classList.remove("hidden"); });
      if (moreWrap) moreWrap.classList.toggle("hidden", !grid.querySelector(".pg-hide"));
      return;
    }
    if (moreWrap) moreWrap.classList.add("hidden");
    shownBooks = q.length < 2 ? [] : books.filter(function (b) {
      return norm([b.title, b.title_ko, b.author, b.author_ko, b.orig, b.author_orig].join(" ")).indexOf(q) >= 0;
    }).sort(function (a, b) { return b.n - a.n || a.title.localeCompare(b.title); }).slice(0, 12);
    hitsList.innerHTML = shownBooks.map(bookCard).join("");
    hitsCount.textContent = shownBooks.length + " book" + (shownBooks.length === 1 ? "" : "s");
    hitsSec.classList.toggle("hidden", !shownBooks.length);

    var nameHit = false, shown = 0;
    cards.forEach(function (c) {
      var byName = c.dataset.q.indexOf(q) >= 0 || norm(c.dataset.q).indexOf(q) >= 0;
      var m = byName || (bookText[c.dataset.ko] || "").indexOf(q) >= 0;
      if (byName) nameHit = true;
      c.classList.toggle("hidden", !m);
      if (m) shown++;
    });
    // 책으로만 찾았으면 아래 셀럽 목록은 책 카드의 이름표와 같은 사람들이라 접는다
    var hideGrid = shownBooks.length > 0 && !nameHit;
    celebSec.classList.toggle("hidden", hideGrid || !shown);
    var parts = [];
    if (shownBooks.length) parts.push(shownBooks.length + " book" + (shownBooks.length === 1 ? "" : "s"));
    if (!hideGrid) parts.push(shown + " celeb" + (shown === 1 ? "" : "s"));
    summary.textContent = !ready ? "Loading…" : (!shownBooks.length && !shown) ? "No results — try a Korean name or title" : parts.join(" · ");
  }

  input.addEventListener("focus", loadMore);
  input.addEventListener("input", function () {
    loadMore();
    clearTimeout(timer); timer = setTimeout(run, 60);
  });
  input.addEventListener("keydown", function (e) { if (e.key === "Escape") { input.value = ""; run(); } });
  document.getElementById("en-search-clear").addEventListener("click", function () { input.value = ""; run(); input.focus(); });
  hitsList.addEventListener("click", function (e) {
    var t = e.target.closest("button[data-reader]");
    if (!t || !window.enModal) return;
    var b = shownBooks[+t.dataset.book];
    var rs = b.readers.map(function (r) { return byKo[r.ko]; }).filter(Boolean);
    window.enModal.openList(rs.map(function (p) { return {ko: p.ko, en: p.en, href: "share/" + p.slug + ".html"}; }),
      rs.findIndex(function (p) { return p.ko === t.dataset.reader; }));
  });
})();
</script>
"""

# 상단 메뉴는 새 디자인 영문 페이지들과 같은 것을 쓴다.
_v2_lang = 'en'
_en_home_nav = '<a class="new" href="' + EN_BASE + 'bookstore/">Bookstore<sup>Beta</sup></a>' + _v2_nav()
_v2_lang = 'ko'


def _en_showcase():
    """한국어 메인(index.html)의 첫 화면 슬라이드를 그대로 가져와 글만 영어로 바꾼다."""
    with open('index.html', encoding='utf-8') as f:
        m = re.search(r'  <section id="showcase".*?</section>\n', f.read(), re.S)
    if not m:
        return ''
    html = m.group(0)
    for ko, en in (
        ('최애의 책방과 독서 취향 매칭', 'My Bias Bookstore and Book Match'),
        ('최애의 책방 베타, 스타들의 책장을 걸어 다니며 구경하기', 'My Bias Bookstore, beta. Walk around the stars’ bookshelves'),
        ('</u>최애의 책방<em>베타</em>', '</u>My Bias Bookstore<em>Beta</em>'),
        ('영업 중', 'Open'),
        ('스타들의 책장을 걸어 다니며 구경해 보세요', 'Walk around the stars’ bookshelves'),
        ('책방 들어가기 →', 'Enter the bookstore →'),
        ('나랑 독서취향이 비슷한<br>연예인은 누구?', 'Which celebrity<br>reads like you?'),
        ('표지만 보고 10번 고르면, 같은 책을 읽은 연예인을 찾아드려요.', 'Pick a book cover 10 times and we’ll find the star who shares your taste.'),
        ('독서 취향 매칭 시작 →', 'Start Book Match →'),
        ('약 1분 · 로그인 없음', 'About 1 minute · No login'),
        ('>최애의 책방</button>', '>Bookstore</button>'),
        ('>독서 매칭</button>', '>Book Match</button>'),
        ('href="/bookstore/"', 'href="/en/bookstore/"'),
        ('href="/match/"', 'href="/en/match/"'),
    ):
        html = html.replace(ko, en)
    if re.search('[가-힣]', html):
        print('⚠️ 영문 메인 슬라이드에 한국어가 남아 있습니다 — _en_showcase()의 번역을 고쳐 주세요')
    return html + '\n'


_en_show = _en_showcase()
_EN_LEAD = (
    '    <p lang="mul" class="text-muted" style="margin:10px 0 0;font-size:13px;display:flex;flex-wrap:wrap;justify-content:center;gap:4px 14px">'
    '<span lang="ko" style="display:inline-flex;align-items:center;gap:6px"><img src="' + BASE + 'assets/flags/kr.svg" alt="" width="20" height="15" style="border:1px solid rgba(0,0,0,.25)">최애의 독서</span><span lang="ja" style="display:inline-flex;align-items:center;gap:6px"><img src="' + BASE + 'assets/flags/jp.svg" alt="" width="20" height="15" style="border:1px solid rgba(0,0,0,.25)">推しの読書</span><span lang="zh-Hans" style="display:inline-flex;align-items:center;gap:6px"><img src="' + BASE + 'assets/flags/cn.svg" alt="" width="20" height="15" style="border:1px solid rgba(0,0,0,.25)">爱豆读书</span><span lang="id" style="display:inline-flex;align-items:center;gap:6px"><img src="' + BASE + 'assets/flags/id.svg" alt="" width="20" height="15" style="border:1px solid rgba(0,0,0,.25)">Buku Bias Favoritku</span><span lang="vi" style="display:inline-flex;align-items:center;gap:6px"><img src="' + BASE + 'assets/flags/vn.svg" alt="" width="20" height="15" style="border:1px solid rgba(0,0,0,.25)">Sách Bias Đọc</span>'+ '</p>\n'
    '    <p class="text-muted text-sm sm:text-base mt-5 max-w-xl mx-auto px-4 word-break-keep">Verified reading lists from Korean stars — K-pop idols (BTS, IVE, NewJeans, SEVENTEEN), K-drama and K-movie actors, film directors and musicians — sourced from interviews, YouTube, and SNS.</p>\n'
)

en_index = (
    '<!DOCTYPE html>\n'
    '<html lang="en">\n'
    '<head>\n' + GA_TAG +
    '  <meta charset="UTF-8">\n'
    '  <meta name="viewport" content="width=device-width, initial-scale=1.0">\n'
    '  <title>My Bias Book | K-pop Idol &amp; K-Drama Actor Book Lists</title>\n'
    '  <meta name="description" content="What does your bias read? Book lists of K-pop idols (BTS, aespa, IVE, NewJeans), K-drama actors and more — every book traced to its source.">\n'
    '  <meta name="referrer" content="no-referrer">\n'
    '\n'
    '  <link rel="icon" href="' + BASE + 'favicon.svg" type="image/svg+xml">\n'
    '  <link rel="icon" href="' + BASE + 'favicon.png" type="image/png" sizes="192x192">\n'
    '  <link rel="apple-touch-icon" href="' + BASE + 'favicon.png">\n'
    '\n'
    '  <meta property="og:site_name" content="My Bias Book">\n'
    '  <meta property="og:title" content="What K-pop Idols &amp; K-Drama Actors Read | My Bias Book">\n'
    '  <meta property="og:description" content="A searchable archive of what Korean stars read — K-pop idols, K-drama and K-movie actors, directors and musicians, with a source for every book.">\n'
    '  <meta property="og:type" content="website">\n'
    '  <meta property="og:url" content="' + EN_BASE + '">\n'
    '  <meta property="og:image" content="' + OG_SITE_EN + '">\n'
    '  <meta property="og:image:width" content="1200">\n'
    '  <meta property="og:image:height" content="630">\n'
    '  <meta property="og:image:alt" content="My Bias Book — what K-pop idols, K-drama actors and Korean celebrities are reading">\n'
    '  <meta property="og:locale" content="en_US">\n'
    '  <meta property="og:locale:alternate" content="ko_KR">\n'
    '\n'
    '  <meta name="twitter:card" content="summary_large_image">\n'
    '  <meta name="twitter:title" content="What K-pop Idols &amp; K-Drama Actors Read | My Bias Book">\n'
    '  <meta name="twitter:description" content="The Korean star book archive — reading lists from K-pop idols, K-drama and K-movie actors, directors and musicians.">\n'
    '  <meta name="twitter:image" content="' + OG_SITE_EN + '">\n'
    '\n'
    '  <link rel="canonical" href="' + EN_BASE + '">\n'
    '  <link rel="alternate" hreflang="en" href="' + EN_BASE + '">\n'
    '  <link rel="alternate" hreflang="ko" href="' + BASE + '">\n'
    '  <link rel="alternate" hreflang="x-default" href="' + BASE + '">\n'
    '\n'
    '  <meta name="robots" content="index, follow, max-image-preview:large, max-snippet:-1, max-video-preview:-1">\n'
    '  <meta name="theme-color" content="#ffffff">\n'
    '\n'
    '  <link rel="alternate" type="application/rss+xml" title="My Bias Book RSS" href="' + BASE + 'feed.xml">\n'
    '\n'
    '\n'
    '  <script type="application/ld+json">\n  ' + en_index_jsonld + '\n  </script>\n'
    '  <script type="application/ld+json">\n  ' + en_faq_jsonld + '\n  </script>\n'
    '\n'
    '  <link rel="stylesheet" href="' + V2_ASSETS + 'theme.css">\n'
    '  <script src="' + V2_ASSETS + 'theme.js"></script>\n'
    '  <link rel="stylesheet" href="' + BASE + 'assets/fonts/space-grotesk.css">\n'
    '  <link rel="stylesheet" href="' + BASE + 'assets/fonts/kopubworld.css">\n'
    '\n'
    '\n'
    '  <style>\n'
    '    html, body { min-height: 100%; }\n'
    '    body {\n'
    '      background-color: var(--bg);\n'
    '      color: var(--ink);\n'
    '      -webkit-font-smoothing: antialiased;\n'
    '    }\n'
    '    ::selection { background: #fde047; color: #111; }\n'
    '    .word-break-keep { word-break: keep-all; }\n'
    '\n'
    '    @media (min-width: 768px) { #side-tabs .spy-tab { min-width: 64px; text-align: center; } }\n'
    '    .scrollbar-hide::-webkit-scrollbar { display: none; }\n'
    '    .scrollbar-hide { -ms-overflow-style: none; scrollbar-width: none; }\n'
    '    @media (max-width: 767px) {\n'
    '      #hero, #search, #featured, #categories, #groups, #celebs, #books { scroll-margin-top: 60px; }\n'
    '    }\n'
    '  </style>\n'
    '  <link rel="stylesheet" href="' + V2_ASSETS + 'home.css">\n'
    '  <link rel="stylesheet" href="' + V2_ASSETS + 'tailwind.css">\n'
    '  <link rel="stylesheet" href="' + V2_ASSETS + 'showcase.css">\n'
    '</head>\n'
    '<body class="font-serif relative selection:bg-neo-yellow selection:text-ink">\n'
    '\n'
    '<header class="bar">\n'
    '  <nav aria-label="Main menu">' + _en_home_nav + '</nav>\n'
    '  <a class="logo" href="' + EN_BASE + '">최애의 독서</a>\n'
    '  <div class="right"><a class="lang" href="' + BASE + '" hreflang="ko">한국어</a></div>\n'
    '</header>\n'
    '\n'
    '<!-- Scroll-spy 사이드 탭 (데스크탑) -->\n'
    '<nav id="side-tabs" class="hidden md:flex fixed left-4 lg:left-6 top-1/2 -translate-y-1/2 z-30 flex-col gap-2 pointer-events-auto">\n'
    '  <a href="#hero" data-spy="hero" class="spy-tab active">Home</a>\n'
    + ('  <a href="#showcase" data-spy="showcase" class="spy-tab">Bookstore</a>\n' if _en_show else '') +
    '  <a href="#search" data-spy="search" class="spy-tab">Search</a>\n'
    + ('  <a href="#featured" data-spy="featured" class="spy-tab">Trending</a>\n' if _en_feat else '')
    + '  <a href="#celebs" data-spy="celebs" class="spy-tab">Celebs</a>\n'
    '  <a href="#books" data-spy="books" class="spy-tab">Books</a>\n'
    '</nav>\n'
    '\n'
    '<!-- Scroll-spy 가로 탭 (모바일) -->\n'
    '<nav id="top-tabs" class="md:hidden sticky top-0 z-30 bg-paper border-b-2 border-ink">\n'
    '  <div class="flex overflow-x-auto gap-2 px-3 py-2 scrollbar-hide">\n'
    '    <a href="#hero" data-spy="hero" class="spy-tab active">Home</a>\n'
    + ('    <a href="#showcase" data-spy="showcase" class="spy-tab">Bookstore</a>\n' if _en_show else '') +
    '    <a href="#search" data-spy="search" class="spy-tab">Search</a>\n'
    + ('    <a href="#featured" data-spy="featured" class="spy-tab">Trending</a>\n' if _en_feat else '')
    + '    <a href="#celebs" data-spy="celebs" class="spy-tab">Celebs</a>\n'
    '    <a href="#books" data-spy="books" class="spy-tab">Books</a>\n'
    '  </div>\n'
    '</nav>\n'
    '\n'
    '<main id="app-root" class="' + ('has-showcase ' if _en_show else '') + 'max-w-5xl mx-auto px-4 sm:px-6 py-12 md:py-24 flex flex-col gap-12 md:gap-16">\n'
    '\n'
    '  <header id="hero" class="hero-home flex flex-col items-center">\n'
    '    <p class="eyebrow">Archive of their reads</p>\n'
    '    <h1>My Bias Book</h1>\n'
    '    <p class="tagline">What your fave K-pop idol or K-drama actor is reading</p>\n'
    + ('' if _en_show else _EN_LEAD) +
    '    <div class="count flex items-center gap-2">\n'
    '      <span id="status-dot" class="w-2 h-2 rounded-full"></span>\n'
    '      <span>' + format(len(en_celeb_pages), ',') + ' STARS ⭐ · '
    + format(len({re.sub(r'\s+', '', b['title']).lower()
                  for _, _, n in en_celeb_pages
                  for b in celebs[n]['books'] if b.get('title_en')}), ',')
    + ' BOOKS 📚</span>\n'
    '    </div>\n'
    + ('' if _en_show else en_hero_links) +
    '  </header>\n'
    '\n'
    # 슬라이드가 첫 화면에 들어오도록 소개 문단과 바로가기는 그 아래에 둔다
    + ((_en_show + '  <div class="text-center">\n' + _EN_LEAD + en_hero_links + '  </div>\n\n') if _en_show else '')
    + EN_SEARCH_SECTION
    + en_featured_html
    + '\n'
    + (('  <section id="categories" class="w-full">\n'
        '    <h2 class="text-2xl md:text-3xl font-black mb-2 word-break-keep">Browse by Type</h2>\n'
        '    <p class="text-sm md:text-base font-bold text-muted mb-8 word-break-keep">'
        'K-pop idols, K-drama and K-movie actors, musicians — each with their own reading lists.</p>\n'
        '    <div class="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 gap-3 md:gap-4">\n'
        + en_category_chips + '\n'
        '    </div>\n'
        '  </section>\n\n') if en_category_pages else '')
    + (('  <section id="topics" class="w-full">\n'
        '    <h2 class="text-2xl md:text-3xl font-black mb-8 word-break-keep">Browse by Topic</h2>\n'
        '    <div class="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 gap-3 md:gap-4">\n'
        + ''.join(
            '    <a href="list/' + s2 + '.html" class="flex flex-col justify-between border-2 border-ink '
            'bg-white shadow-neo-sm hover:shadow-neo hover:-translate-y-0.5 transition-all px-3 py-2.5">\n'
            '      <span class="font-black text-sm md:text-base leading-tight word-break-keep">' + esc(sh2) + '</span>\n'
            '      <span class="font-sans text-[10px] md:text-xs text-muted">' + str(len(_list_rows[s2])) + ' books</span>\n'
            '    </a>\n'
            for s2, _w, sh2, _t in en_list_pages) +
        '    </div>\n'
        '  </section>\n\n') if en_list_pages else '')
    + (('  <section id="groups" class="w-full">\n'
        '    <h2 class="text-2xl md:text-3xl font-black mb-2 word-break-keep">Browse by Group</h2>\n'
        '    <p class="text-sm md:text-base font-bold text-muted mb-8 word-break-keep">'
        'Reading lists for every member, side by side (' + str(len(en_group_pages)) + ' groups).</p>\n'
        '    <div class="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 gap-3 md:gap-4">\n'
        + en_group_chips + '\n'
        '    </div>\n'
        '  </section>\n\n') if en_group_pages else '')
    + ('  <section id="celebs" class="w-full">\n'
       '    <div class="flex flex-wrap items-center justify-between gap-x-4 gap-y-3 mb-2">\n'
       '      <h2 class="text-2xl md:text-3xl font-black word-break-keep">Browse Celebrities (' + str(len(en_celeb_pages)) + ')</h2>\n'
       '      <div class="flex flex-wrap items-center gap-2 sm:gap-3">\n'
       '      <div class="flex gap-1.5">\n'
       '        <button type="button" id="celeb-view-grid" class="font-sans font-bold text-[10px] sm:text-xs tracking-wide border-2 border-ink shadow-neo-sm px-2.5 sm:px-3 py-1.5 hover:-translate-y-0.5 transition-all bg-neo-yellow">■ GRID</button>\n'
       '        <button type="button" id="celeb-view-list" class="font-sans font-bold text-[10px] sm:text-xs tracking-wide border-2 border-ink shadow-neo-sm px-2.5 sm:px-3 py-1.5 hover:-translate-y-0.5 transition-all bg-white hover:bg-neo-yellow">≡ LIST</button>\n'
       '      </div>\n'
       '      <div class="flex gap-1.5">\n'
       '        <button type="button" id="celeb-sort-random" class="font-sans font-bold text-[10px] sm:text-xs tracking-wide border-2 border-ink shadow-neo-sm px-2.5 sm:px-3 py-1.5 hover:-translate-y-0.5 transition-all bg-neo-yellow">🎲 Random</button>\n'
       '        <button type="button" id="celeb-sort-abc" class="font-sans font-bold text-[10px] sm:text-xs tracking-wide border-2 border-ink shadow-neo-sm px-2.5 sm:px-3 py-1.5 hover:-translate-y-0.5 transition-all bg-white hover:bg-neo-yellow">A–Z</button>\n'
       '      </div>\n'
       '      </div>\n'
       '    </div>\n'
       '    <p class="text-sm md:text-base font-bold text-muted mb-8 word-break-keep">Click a card to see their reading list.</p>\n'
       '    <style>#celeb-grid .pg-hide{display:none} #celeb-grid.searching .pg-hide:not(.hidden){display:flex}</style>\n'
       '    <div id="celeb-grid" class="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-4 gap-x-4 sm:gap-x-6 gap-y-8 sm:gap-y-12" data-modal-group>\n'
       + en_celeb_grid + '\n'
       '    </div>\n'
       '    <div id="celeb-more-wrap" class="flex justify-center mt-10">\n'
       '      <button type="button" id="celeb-more" class="font-sans font-bold text-sm tracking-widest border-2 border-ink bg-white hover:bg-neo-yellow shadow-neo px-8 py-3 hover:-translate-y-1 hover:shadow-neo-lg transition-all">▼ Show more</button>\n'
       '    </div>\n'
       # 한국어 메인처럼 순서를 섞고 24명씩 보여 준다. HTML에는 438명이 모두
       # 남아 있어 검색엔진은 전부 읽는다. 검색 중에는 페이지 나눔을 풀고 모두 대상으로 삼는다.
       '    <script>\n'
       '    (function () {\n'
       '      var grid = document.getElementById("celeb-grid"), btn = document.getElementById("celeb-more");\n'
       '      if (!grid || !btn) return;\n'
       '      var CHUNK = 24, cards = Array.prototype.slice.call(grid.children), shown = 0;\n'
       '      for (var i = cards.length - 1; i > 0; i--) { var j = Math.floor(Math.random() * (i + 1)); var t = cards[i]; cards[i] = cards[j]; cards[j] = t; }\n'
       '      var byName = cards.slice().sort(function (a, b) { return a.getAttribute("data-en").toLowerCase() < b.getAttribute("data-en").toLowerCase() ? -1 : 1; });\n'
       '      var shuffled = cards.slice();\n'
       '      function show(list) {\n'
       '        cards = list; shown = 0;\n'
       '        cards.forEach(function (c) { c.classList.add("pg-hide"); grid.appendChild(c); });\n'
       '        more();\n'
       '      }\n'
       '      function sortBtn(id, on) {\n'
       '        var b = document.getElementById(id);\n'
       '        b.classList.toggle("bg-neo-yellow", on); b.classList.toggle("bg-white", !on);\n'
       '      }\n'
       '      document.getElementById("celeb-sort-random").addEventListener("click", function () { sortBtn("celeb-sort-random", true); sortBtn("celeb-sort-abc", false); show(shuffled); });\n'
       '      document.getElementById("celeb-sort-abc").addEventListener("click", function () { sortBtn("celeb-sort-random", false); sortBtn("celeb-sort-abc", true); show(byName); });\n'
       '      cards.forEach(function (c) { c.classList.add("pg-hide"); grid.appendChild(c); });\n'
       '      shuffled = cards.slice();\n'
       '      function more() {\n'
       '        cards.slice(shown, shown + CHUNK).forEach(function (c) { c.classList.remove("pg-hide"); });\n'
       '        shown = Math.min(cards.length, shown + CHUNK);\n'
       '        var left = cards.length - shown;\n'
       '        btn.textContent = "▼ Show more (" + left + " left)";\n'
       '        document.getElementById("celeb-more-wrap").classList.toggle("hidden", left <= 0);\n'
       '      }\n'
       '      var GRID_CLS = "grid grid-cols-2 md:grid-cols-3 lg:grid-cols-4 gap-x-4 sm:gap-x-6 gap-y-8 sm:gap-y-12";\n'
       '      var LIST_CLS = "grid grid-cols-2 gap-2 sm:gap-3 max-w-3xl mx-auto w-full";\n'
       '      var CARD_LIST = ["flex-row", "items-center", "bg-white", "border-2", "border-ink", "shadow-neo-sm", "px-3", "py-2.5", "min-w-0"];\n'
       '      function setView(list) {\n'
       '        grid.className = (list ? LIST_CLS : GRID_CLS) + (grid.classList.contains("searching") ? " searching" : "");\n'
       '        cards.forEach(function (c) {\n'
       '          CARD_LIST.forEach(function (k) { c.classList.toggle(k, list); });\n'
       '          c.classList.toggle("flex-col", !list);\n'
       '          c.firstElementChild.classList.toggle("hidden", list);\n'
       '          c.lastElementChild.classList.toggle("flex-1", list);\n'
       '          c.lastElementChild.classList.toggle("min-w-0", list);\n'
       '          c.lastElementChild.classList.toggle("mt-2", !list);\n'
       '        });\n'
       '        sortBtn("celeb-view-grid", !list); sortBtn("celeb-view-list", list);\n'
       '      }\n'
       '      document.getElementById("celeb-view-grid").addEventListener("click", function () { setView(false); });\n'
       '      document.getElementById("celeb-view-list").addEventListener("click", function () { setView(true); });\n'
       '      btn.addEventListener("click", more);\n'
       '      more();\n'
       '    })();\n'
       '    </script>\n'
       '  </section>\n\n' if en_celeb_cards
       else '  <section class="border-t-4 border-ink pt-12 md:pt-16 text-center">\n'
       '    <p class="font-bold text-muted">No English profiles available yet. <a href="' + BASE + '" hreflang="ko" class="underline decoration-2 hover:text-ink">Browse the full Korean archive →</a></p>\n'
       '  </section>\n\n')
    + (('  <section id="top-readers" class="border-t-4 border-ink pt-12 md:pt-16 w-full">\n'
        '    <h2 class="text-2xl md:text-3xl font-black mb-2 word-break-keep">So many books read by my fave 😍</h2>\n'
        '    <p class="text-sm md:text-base font-bold text-muted mb-8 word-break-keep">Meet the stars with the most books on record (not everyone shares what they read, so take it as a rough guide 😅)</p>\n'
        + en_top_panels +
        '  </section>\n\n') if en_top_panels else '')
    + ('  <section id="books" class="border-t-4 border-ink pt-12 md:pt-16 w-full">\n'
       '    <h2 class="text-2xl md:text-3xl font-black mb-2 word-break-keep">Books Read by 2+ Celebrities</h2>\n'
       '    <p class="text-sm md:text-base font-bold text-muted mb-8 word-break-keep">Titles that appear across multiple reading lists (' + str(len(en_book_pages)) + ' books).</p>\n'
       '    <div id="en-books-grid" class="grid grid-cols-3 sm:grid-cols-4 md:grid-cols-5 gap-4 md:gap-5">\n'
       + en_book_grid + '\n'
       '    </div>\n'
       + (('    <button type="button" id="en-books-more" class="mt-8 mx-auto block px-6 py-3 bg-neo-yellow border-2 border-ink shadow-neo font-black text-sm hover:-translate-y-0.5 transition-all">'
           'Show more (' + str(len(en_book_cards) - 20) + ' more books)</button>\n'
           '    <script>\n'
           '    (function () {\n'
           '      var btn = document.getElementById("en-books-more");\n'
           '      if (!btn) return;\n'
           '      btn.addEventListener("click", function () {\n'
           '        var rest = document.querySelectorAll("#en-books-grid .en-book-more.hidden");\n'
           '        for (var i = 0; i < rest.length && i < 20; i++) rest[i].classList.remove("hidden");\n'
           '        var left = rest.length - Math.min(20, rest.length);\n'
           '        if (left <= 0) btn.remove(); else btn.textContent = "Show more (" + left + " more books)";\n'
           '      });\n'
           '    })();\n'
           '    </script>\n') if len(en_book_cards) > 20 else '')
       + '  </section>\n\n' if en_book_cards else '')
    + '  <p id="ranking-link" class="text-center"><a href="share/ranking.html" class="inline-block px-6 py-3 bg-white border-2 border-ink shadow-neo font-black text-sm hover:bg-neo-yellow hover:-translate-y-0.5 transition-all">🏆 See the most-read books ranking →</a></p>\n\n'
    + en_report_html
    + '  <section id="faq" class="border-t-4 border-ink pt-12 md:pt-16 w-full">\n'
    '    <h2 class="text-2xl md:text-3xl font-black mb-8 word-break-keep">Questions people ask</h2>\n'
    '    <div class="flex flex-col gap-3 max-w-3xl">\n'
    + en_faq_html + '\n'
    '    </div>\n'
    '  </section>\n\n'
    + '  <footer class="border-t-4 border-ink pt-8 text-center font-sans text-xs text-muted">\n'
    '    <p>An English gateway to <a href="' + BASE + '" hreflang="ko" class="underline decoration-2 hover:text-ink">최애의 독서</a> — full archive of <strong>' + str(len(celebs)) + ' Korean celebrities</strong> in Korean.</p>\n'
    '  </footer>\n'
    '\n'
    '</main>\n'
    '\n'
    + EN_SEARCH_JS +
    '\n'
    '<script>\n'
    '(function() {\n'
    '  const ids = ["hero", "search", "featured", "categories", "topics", "groups", "celebs", "books", "report", "faq"];\n'
    '  const sections = ids.map(id => document.getElementById(id)).filter(Boolean);\n'
    '  const tabs = document.querySelectorAll(".spy-tab");\n'
    '  if (!sections.length || !tabs.length) return;\n'
    '  // Browse by Type/Group 칸은 탭이 따로 없다 — 셀럽 탭으로 묶어 핫(Trending) 탭과 헷갈리지 않게 한다\n'
    '  const alias = { categories: "celebs", topics: "celebs", groups: "celebs" };\n'
    '  const setActive = (id) => { id = alias[id] || id; tabs.forEach(t => t.classList.toggle("active", t.dataset.spy === id)); };\n'
    '  const observer = new IntersectionObserver((entries) => {\n'
    '    const visible = entries.filter(e => e.isIntersecting)\n'
    '      .sort((a, b) => a.boundingClientRect.top - b.boundingClientRect.top);\n'
    '    if (visible.length) setActive(visible[0].target.id);\n'
    '  }, { rootMargin: "-20% 0px -60% 0px", threshold: 0 });\n'
    '  sections.forEach(s => observer.observe(s));\n'
    '})();\n'
    '</script>\n'
    '\n'
    + EN_MODAL_HTML +
    '</body>\n'
    '</html>'
)
write_if_changed('en/search-index.json',
                 json.dumps({'people': en_search_people, 'books': en_search_books},
                            ensure_ascii=False, separators=(',', ':')))
write_if_changed('en/index.html', en_index)
print(f"✅ /en/index.html 생성")

# ── 6. 랭킹 페이지 (share/ranking.html) ─────────────────────────────

top_books = sorted(merge_title_variants(book_celebs.items()), key=lambda x: len(x[1]['celebs']), reverse=True)[:30]

top_authors = {}
top_publishers = {}
for name, info in celebs.items():
    for b in info['books']:
        a = b['author'].strip()
        p = b['publisher'].strip()
        if a:
            top_authors[a] = top_authors.get(a, 0) + 1
        if p:
            top_publishers[p] = top_publishers.get(p, 0) + 1

top_authors_list    = sorted(top_authors.items(),    key=lambda x: x[1], reverse=True)[:20]
top_publishers_list = sorted(top_publishers.items(), key=lambda x: x[1], reverse=True)[:15]

ranking_url = BASE + 'share/ranking.html'

ranking_breadcrumb_ld = json.dumps({
    '@context': 'https://schema.org',
    '@type': 'BreadcrumbList',
    'itemListElement': [
        {
            '@type': 'ListItem',
            'position': 1,
            'name': '홈',
            'item': BASE
        },
        {
            '@type': 'ListItem',
            'position': 2,
            'name': '셀럽 독서 랭킹',
            'item': ranking_url
        }
    ]
}, ensure_ascii=False, indent=2)

ranking_itemlist_ld = json.dumps({
    '@context': 'https://schema.org',
    '@type': 'ItemList',
    'name': '셀럽이 가장 많이 읽은 책 TOP 30',
    'numberOfItems': len(top_books),
    'itemListElement': [
        {
            '@type': 'ListItem',
            'position': i + 1,
            'name': t,
            'url': make_book_url(t)
        }
        for i, (t, bi) in enumerate(top_books)
    ]
}, ensure_ascii=False, indent=2)

ranking_head = (
    '<!DOCTYPE html>\n'
    '<html lang="ko">\n'
    '<head>\n' + GA_TAG +
    '  <meta charset="utf-8">\n'
    '  <meta name="viewport" content="width=device-width, initial-scale=1">\n'
    '  <title>셀럽이 가장 많이 읽은 책·저자·출판사 랭킹 | 최애의 독서</title>\n'
    '  <meta name="description" content="셀럽이 가장 많이 읽은 책 TOP 30, 저자 TOP 20, 출판사 TOP 15를 확인해 보세요. 아이돌·배우·뮤지션의 독서 트렌드!">\n'
    '  <meta name="keywords" content="셀럽 독서 랭킹, 인기 책, 아이돌 추천 책, 셀럽 인생책, 최애의 독서">\n'
    '  <meta name="robots" content="index, follow, max-image-preview:large, max-snippet:-1">\n'
    '  <meta name="theme-color" content="#ffffff">\n'
    '\n'
    '  <meta property="og:title" content="셀럽 독서 랭킹 | 최애의 독서">\n'
    '  <meta property="og:description" content="셀럽이 가장 많이 읽은 책·저자·출판사 랭킹">\n'
    '  <meta property="og:url" content="' + ranking_url + '">\n'
    '  <meta property="og:type" content="website">\n'
    '  <meta property="og:site_name" content="최애의 독서">\n'
    '  <meta property="og:locale" content="ko_KR">\n'
    '  <meta property="og:image" content="' + OG_SITE + '">\n'
    '  <meta property="og:image:width" content="1200">\n'
    '  <meta property="og:image:height" content="630">\n'
    '  <meta property="og:image:alt" content="셀럽 독서 랭킹 - 최애의 독서">\n'
    '  <meta name="twitter:card" content="summary_large_image">\n'
    '  <meta name="twitter:title" content="셀럽 독서 랭킹 | 최애의 독서">\n'
    '  <meta name="twitter:description" content="셀럽이 가장 많이 읽은 책·저자·출판사 랭킹">\n'
    '  <meta name="twitter:image" content="' + OG_SITE + '">\n'
    '  <meta name="twitter:image:alt" content="셀럽 독서 랭킹 - 최애의 독서">\n'
    '\n'
    '  <link rel="canonical" href="' + ranking_url + '">\n'
    '  <link rel="icon" href="' + BASE + 'favicon.svg" type="image/svg+xml">\n'
    '  <link rel="icon" href="' + BASE + 'favicon.png" type="image/png" sizes="192x192">\n'
    '  <link rel="apple-touch-icon" href="' + BASE + 'favicon.png">\n'
    '  <link rel="alternate" type="application/rss+xml" title="최애의 독서 RSS" href="' + BASE + 'feed.xml">\n'
    '\n'
    '  <script type="application/ld+json">\n'
    '  ' + ranking_breadcrumb_ld + '\n'
    '  </script>\n'
    '  <script type="application/ld+json">\n'
    '  ' + ranking_itemlist_ld + '\n'
    '  </script>\n'
    '\n'
)

# 맨 위는 책을 많이 읽은 사람 순위, 이어서 책·저자·출판사.
_rank_top_readers = sorted(celebs, key=lambda n: (-len(celebs[n]['books']), n.lower()))
_rank_authors = ''.join(
    '      <li><span class="rk">' + str(i + 1) + '</span><div class="tx"><h3>'
    + (('<a href="' + esc(make_author_url(a)) + '">' + esc(a) + '</a>') if a in author_pages else esc(a))
    + '</h3><p class="meta"><span class="cnt" style="margin:0">' + str(c) + '회</span></p>'
    + _v2_strip(_v2_by_author.get(a, [])) + '</div></li>\n'
    for i, (a, c) in enumerate(top_authors_list))
_rank_pubs = ''.join(
    '      <li><span class="rk">' + str(i + 1) + '</span><div class="tx"><h3>' + esc(p)
    + '</h3><p class="meta"><span class="cnt" style="margin:0">' + str(c) + '회</span></p>'
    + _v2_strip(_v2_by_pub.get(p, [])) + '</div></li>\n'
    for i, (p, c) in enumerate(top_publishers_list))
write_if_changed('share/ranking.html', _v2_page(
    ranking_head, 'RANKING', '셀럽 독서 랭킹',
    ['셀럽 <strong>' + str(len(celebs)) + '명</strong>의 독서 기록에서 책을 가장 많이 읽은 사람과, '
     '가장 많이 읽힌 책·저자·출판사를 뽑았어요.'],
    '      <div class="jump"><a href="#readers">다독 TOP 30</a><a href="#books">책 TOP 30</a>'
    '<a href="#authors">저자 TOP 20</a><a href="#publishers">출판사 TOP 15</a></div>\n',
    [('readers', '책을 가장 많이 읽은 연예인 TOP 30',
      '확인된 책이 많은 순서예요. 모든 사람이 읽은 책을 인증하지는 않으니 참고만 해 주세요.',
      rank_panels(_v2_readers_rank, _rank_top_readers, 30)),
     ('books', '가장 많이 읽힌 책 TOP 30', '읽은 셀럽이 많은 순서예요.',
      _v2_book_rows([(t, bi['author'], bi['celebs']) for t, bi in top_books], '셀럽')),
     ('authors', '가장 많이 읽힌 저자 TOP 20', '횟수는 그 저자의 책이 언급된 횟수예요.',
      '      <ol class="list">\n' + _rank_authors + '      </ol>\n'),
     ('publishers', '가장 많이 읽힌 출판사 TOP 15', '횟수는 그 출판사의 책이 언급된 횟수예요.',
      '      <ol class="list">\n' + _rank_pubs + '      </ol>\n')],
    BASE + 'en/share/ranking.html'))
print("✅ 랭킹 페이지 생성: share/ranking.html")

# ── 6.5. 고아(orphan) share 파일 정리 ────────────────────────────────
#
# data.csv에서 삭제된 셀럽/책의 HTML이 share/ 폴더에 남아있으면
# sitemap에서는 빠진 채로 검색엔진에는 노출되어 "발견됨 - 색인 미생성"이 됩니다.
# 이번 빌드에서 생성하지 않은 share 파일은 삭제합니다.

generated_celeb_paths = {'share/' + safe_filename(n) + '.html' for n in celebs.keys()}
generated_book_paths  = {'share/book/' + fn + '.html' for fn, _ in book_pages}
# 이름 표기가 바뀐 셀럽의 옛 한글 주소 → 새 주소 (서치콘솔에서 404로 잡혔던 것들).
# 새 주소가 실제로 있을 때만 이동 페이지를 남긴다.
KO_CELEB_MOVED = {
    '테오(P1하모니)': '테오(P원하모니)',
    '정은지': '정은지(에이핑크)',
}
# 책 제목 오타를 고치면 책 페이지 주소도 바뀐다 (옛 제목 → 새 제목)
KO_BOOK_MOVED = {
    '색채가 없는 다자키 쓰쿠루와 그가 순례를 떠낸 해': '색채가 없는 다자키 쓰쿠루와 그가 순례를 떠난 해',
}
for _old, _new in KO_BOOK_MOVED.items():
    _nf = safe_book_filename(_new)
    if 'share/book/' + _nf + '.html' in generated_book_paths:
        _op = 'share/book/' + safe_book_filename(_old) + '.html'
        write_moved_page(_op, BASE + 'share/book/' + quote(_nf, safe='') + '.html', 'ko')
        generated_book_paths.add(_op)

ko_moved_paths = set()
for _old, _new in KO_CELEB_MOVED.items():
    if _new in celebs:
        _op = 'share/' + safe_filename(_old) + '.html'
        write_moved_page(_op, BASE + 'share/' + quote(safe_filename(_new), safe='') + '.html', 'ko')
        ko_moved_paths.add(_op)

keep_top_level = generated_celeb_paths | {'share/ranking.html'} | ko_moved_paths

removed = 0
for f in os.listdir('share'):
    p = 'share/' + f
    if os.path.isfile(p) and f.endswith('.html') and p not in keep_top_level:
        os.remove(p)
        removed += 1
for f in os.listdir('share/book'):
    p = 'share/book/' + f
    if os.path.isfile(p) and f.endswith('.html') and p not in generated_book_paths:
        os.remove(p)
        removed += 1

# /en/ 옛 주소 → 새 주소 (책·셀럽)
#
# 영문 주소는 검수된 영문 제목·영문 이름에서 만든다. 제목·이름을 고치면 주소도
# 바뀌는데, 예전엔 옛 파일을 그냥 지워서 구글이 알던 주소 30여 개가 404가 됐다
# (예: vegetarian.html → the-vegetarian.html). 항목마다 마지막 주소를
# data/en_slugs.json에 적어 두고, 바뀌면 옛 주소에 이동 페이지를 남긴다.
# GitHub Pages라 301은 못 쓰니 /s/와 같은 canonical + 즉시 이동 조합이다.

EN_SLUG_FILE = 'data/en_slugs.json'
try:
    with io.open(EN_SLUG_FILE, encoding='utf-8') as f:
        _en_slugs = json.load(f)
except (FileNotFoundError, json.JSONDecodeError):
    _en_slugs = {}


def _en_redirects(kind, folder, pages):
    """pages: [(slug, 영문, 한국어 키)] → 옛 주소 이동 페이지 경로 set."""
    cur = _en_slugs.setdefault(kind, {})
    red = _en_slugs.setdefault(kind + '_redirects', {})
    live = {ko: slug for slug, _en, ko in pages}
    for ko, slug in live.items():
        prev = cur.get(ko)
        if prev and prev != slug:
            red[prev] = ko
    cur.update(live)
    live_slugs = set(live.values())
    paths = set()
    for old, ko in red.items():
        if old in live_slugs or ko not in live:
            continue
        p = 'en/' + folder + old + '.html'
        write_moved_page(p, EN_BASE + folder + live[ko] + '.html')
        paths.add(p)
    return paths


en_book_redirect_paths  = _en_redirects('book', 'share/book/', en_book_pages)
en_celeb_redirect_paths = _en_redirects('celeb', 'share/', en_celeb_pages)

with io.open(EN_SLUG_FILE, 'w', encoding='utf-8') as f:
    json.dump(_en_slugs, f, ensure_ascii=False, indent=1, sort_keys=True)
print(f"✅ /en/ 옛 주소 이동 페이지: 책 {len(en_book_redirect_paths)}개, 셀럽 {len(en_celeb_redirect_paths)}개")

# /en/ 영문 페이지 고아 정리
generated_en_celeb_paths = {'en/share/' + slug + '.html' for slug, _, _ in en_celeb_pages}
generated_en_book_paths  = ({'en/share/book/' + slug + '.html' for slug, _, _ in en_book_pages}
                            | en_book_redirect_paths)
keep_en_top = generated_en_celeb_paths | en_celeb_redirect_paths | {"en/share/ranking.html"}
for f in os.listdir('en/share'):
    p = 'en/share/' + f
    if os.path.isfile(p) and f.endswith('.html') and p not in keep_en_top:
        os.remove(p)
        removed += 1
for f in os.listdir('en/share/book'):
    p = 'en/share/book/' + f
    if os.path.isfile(p) and f.endswith('.html') and p not in generated_en_book_paths:
        os.remove(p)
        removed += 1
# 멤버가 빠져 1명이 된 그룹의 페이지도 같이 치운다
generated_en_group_paths = {'en/group/' + gslug + '.html' for gslug, _, _, _ in en_group_pages}
for _old, _new in GROUP_SLUG_MOVED.items():
    _op, _np = 'en/group/' + _old + '.html', 'en/group/' + _new + '.html'
    if _np in generated_en_group_paths and _op not in generated_en_group_paths:
        write_moved_page(_op, EN_BASE + 'group/' + _new + '.html')
        generated_en_group_paths.add(_op)
for f in os.listdir('en/group'):
    p = 'en/group/' + f
    if os.path.isfile(p) and f.endswith('.html') and p not in generated_en_group_paths:
        os.remove(p)
        removed += 1
generated_en_cat_paths = {'en/category/' + cslug + '.html' for cslug, _, _, _ in en_category_pages}
for f in os.listdir('en/category'):
    p = 'en/category/' + f
    if os.path.isfile(p) and f.endswith('.html') and p not in generated_en_cat_paths:
        os.remove(p)
        removed += 1
print(f"✅ 고아 share 파일 정리: {removed}개 삭제")

# ── 6.6. 짧은 공유 링크 파일 (/s/*.html, /s/b/*.html) ───────────────
#
# 원래 페이지의 <title>과 og:* 태그를 그대로 베껴 온다. 그래야 카카오톡·트위터
# 미리보기가 짧은 주소로 공유해도 똑같이 뜬다. og:url만 원래 주소로 덮어쓴다.
# noindex는 일부러 넣지 않는다 — canonical이 가리키는 쪽으로 noindex가 번질 수
# 있어서, 즉시 이동(meta refresh) + canonical 조합만 쓴다.

os.makedirs('s', exist_ok=True)
os.makedirs('s/b', exist_ok=True)

with io.open(SHORTLINK_FILE, 'w', encoding='utf-8') as f:
    json.dump(SHORTLINKS, f, ensure_ascii=False, indent=1, sort_keys=True)

_OG_RE = re.compile(r'<meta (?:property="og:|name="twitter:)[^"]+"[^>]*>')
_TITLE_RE = re.compile(r'<title>(.*?)</title>', re.S)
_OGURL_RE = re.compile(r'<meta property="og:url"[^>]*>')


def write_short_page(path, target, source_html, lang='ko'):
    """원래 페이지로 곧장 넘기는 한 장짜리 파일."""
    m = _TITLE_RE.search(source_html)
    title = m.group(1) if m else '최애의 독서'
    # og:* 와 twitter:* 를 그대로 옮겨야 카카오톡·X 미리보기가 똑같이 뜬다
    og = [t for t in _OG_RE.findall(source_html) if not _OGURL_RE.match(t)]
    og.insert(0, '<meta property="og:url" content="' + esc(target) + '">')
    with io.open(path, 'w', encoding='utf-8') as f:
        f.write(
            '<!DOCTYPE html>\n<html lang="' + lang + '">\n<head>\n'
            '  <meta charset="UTF-8">\n'
            '  <title>' + title + '</title>\n'
            '  <link rel="canonical" href="' + esc(target) + '">\n'
            '  <meta http-equiv="refresh" content="0; url=' + esc(target) + '">\n'
            + ''.join('  ' + t + '\n' for t in og) +
            '  <script>location.replace(' + json.dumps(target) + ');</script>\n'
            '</head>\n<body>\n'
            '  <p><a href="' + esc(target) + '">' + title + '</a></p>\n'
            '</body>\n</html>\n')


short_written = 0
short_celeb_paths, short_book_paths = set(), set()

for _name in celebs.keys():
    _slug = SHORTLINKS['celeb'].get(_name)
    _src = 'share/' + safe_filename(_name) + '.html'
    if not _slug or not os.path.isfile(_src):
        continue
    with io.open(_src, encoding='utf-8') as f:
        _html = f.read()
    _p = 's/' + _slug + '.html'
    write_short_page(_p, make_celeb_url(_name), _html)
    short_celeb_paths.add(_p)
    for _old, _an in SHORTLINKS['celeb_alias'].items():
        if _an == _name and _old != _slug:
            _ap = 's/' + _old + '.html'
            write_short_page(_ap, make_celeb_url(_name), _html)
            short_celeb_paths.add(_ap)
    short_written += 1

for _fn, _title in book_pages:
    _slug = SHORTLINKS['book'].get(_title)
    _src = 'share/book/' + _fn + '.html'
    if not _slug or not os.path.isfile(_src):
        continue
    with io.open(_src, encoding='utf-8') as f:
        _html = f.read()
    _p = 's/b/' + _slug + '.html'
    write_short_page(_p, make_book_url(_title), _html)
    short_book_paths.add(_p)
    short_written += 1

# 영문 페이지 짧은 주소 (s/e/ 셀럽, s/eb/ 책) — 한국어와 같은 이름표를 쓴다
os.makedirs('s/e', exist_ok=True)
os.makedirs('s/eb', exist_ok=True)
short_en_paths = set()
for _slug_en, _name_en, _name in en_celeb_pages:
    _s = SHORTLINKS['celeb'].get(_name)
    _src = 'en/share/' + _slug_en + '.html'
    if not _s or not os.path.isfile(_src):
        continue
    with io.open(_src, encoding='utf-8') as f:
        _html = f.read()
    _p = 's/e/' + _s + '.html'
    write_short_page(_p, make_en_celeb_url(_name_en), _html, 'en')
    short_en_paths.add(_p)
    short_written += 1
for _slug_en, _t_en, _title in en_book_pages:
    _s = SHORTLINKS['book'].get(_title)
    _src = 'en/share/book/' + _slug_en + '.html'
    if not _s or not os.path.isfile(_src):
        continue
    with io.open(_src, encoding='utf-8') as f:
        _html = f.read()
    _p = 's/eb/' + _s + '.html'
    write_short_page(_p, make_en_book_url(_t_en), _html, 'en')
    short_en_paths.add(_p)
    short_written += 1

# 없어진 셀럽·책의 짧은 주소도 같이 치운다
_short_removed = 0
for _f in os.listdir('s'):
    _p = 's/' + _f
    if os.path.isfile(_p) and _f.endswith('.html') and _p not in short_celeb_paths:
        os.remove(_p)
        _short_removed += 1
for _f in os.listdir('s/b'):
    _p = 's/b/' + _f
    if os.path.isfile(_p) and _f.endswith('.html') and _p not in short_book_paths:
        os.remove(_p)
        _short_removed += 1
for _d in ('s/e', 's/eb'):
    for _f in os.listdir(_d):
        _p = _d + '/' + _f
        if os.path.isfile(_p) and _f.endswith('.html') and _p not in short_en_paths:
            os.remove(_p)
            _short_removed += 1

print(f"✅ 짧은 공유 링크: {short_written}개 생성"
      + (f", {_short_removed}개 삭제" if _short_removed else ""))


# ── 7. sitemap.xml 생성 (이미지 사이트맵 포함) ──────────────────────
#
# Google 이미지 사이트맵 네임스페이스를 추가하여
# 각 페이지에 연결된 이미지를 명시적으로 알려줍니다.
# 이렇게 하면 구글이 올바른 이미지를 연결합니다.

IMAGE_NS = 'xmlns:image="http://www.google.com/schemas/sitemap-image/1.1"'

home_lastmod    = lastmod_for('index.html')
ranking_lastmod = lastmod_for('share/ranking.html')

# 셀럽·책 페이지 lastmod는 섹션 4 앞에서 정의한 celeb_page_lastmod / book_page_lastmod를 쓴다.

lines = [
    '<?xml version="1.0" encoding="UTF-8"?>',
    '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" ' + IMAGE_NS + '>',
    '  <url>',
    '    <loc>' + BASE + '</loc>',
    '    <lastmod>' + home_lastmod + '</lastmod>',
    '    <changefreq>daily</changefreq>',
    '    <priority>1.0</priority>',
    '  </url>',
    '  <url>',
    '    <loc>' + ranking_url + '</loc>',
    '    <lastmod>' + ranking_lastmod + '</lastmod>',
    '    <changefreq>weekly</changefreq>',
    '    <priority>0.8</priority>',
    '  </url>',
    '  <url>',
    '    <loc>' + BASE + 'together/</loc>',
    '    <lastmod>' + lastmod_for('together/index.html') + '</lastmod>',
    '    <changefreq>monthly</changefreq>',
    '    <priority>0.6</priority>',
    '  </url>',
    '  <url>',
    '    <loc>' + BASE + 'match/</loc>',
    '    <lastmod>' + lastmod_for('match/index.html') + '</lastmod>',
    '    <changefreq>monthly</changefreq>',
    '    <priority>0.7</priority>',
    '  </url>',
    '  <url>',
    '    <loc>' + BASE + 'en/match/</loc>',
    '    <lastmod>' + lastmod_for('en/match/index.html') + '</lastmod>',
    '    <changefreq>monthly</changefreq>',
    '    <priority>0.6</priority>',
    '  </url>',
]

# 최애의 책방 (한·영)
for _store in ('bookstore/', 'en/bookstore/'):
    lines += [
        '  <url>',
        '    <loc>' + BASE + _store + '</loc>',
        '    <lastmod>' + lastmod_for(_store + 'index.html') + '</lastmod>',
        '    <changefreq>weekly</changefreq>',
        '    <priority>0.7</priority>',
        '  </url>',
    ]

# 아이돌·연예인 추천책 모음
for _hub in ('recommend/idol.html', 'recommend/celeb.html',
             'recommend/actor.html', 'recommend/musician.html'):
    lines += [
        '  <url>',
        '    <loc>' + BASE + _hub + '</loc>',
        '    <lastmod>' + lastmod_for(_hub) + '</lastmod>',
        '    <changefreq>weekly</changefreq>',
        '    <priority>0.8</priority>',
        '  </url>',
    ]

# 작가 페이지
lines += [
    '  <url>',
    '    <loc>' + AUTHOR_HUB_URL + '</loc>',
    '    <lastmod>' + lastmod_for('author/index.html') + '</lastmod>',
    '    <changefreq>weekly</changefreq>',
    '    <priority>0.7</priority>',
    '  </url>',
]
for _a, _nc, _nm, _nb, _top, _upd in author_index:
    lines += [
        '  <url>',
        '    <loc>' + esc_xml(make_author_url(_a)) + '</loc>',
        '    <lastmod>' + (_upd or lastmod_for('author/' + safe_filename(_a) + '.html')) + '</lastmod>',
        '    <changefreq>weekly</changefreq>',
        '    <priority>0.6</priority>',
        '  </url>',
    ]

# 그룹 페이지
for _gslug, _gname in ko_group_pages:
    lines += [
        '  <url>',
        '    <loc>' + esc_xml(BASE + 'group/' + quote(_gslug, safe='') + '.html') + '</loc>',
        '    <lastmod>' + lastmod_for('group/' + _gslug + '.html') + '</lastmod>',
        '    <changefreq>weekly</changefreq>',
        '    <priority>0.6</priority>',
        '  </url>',
    ]

# 셀럽 페이지 (이미지 포함)
for name in sorted(celebs.keys()):
    fn = safe_filename(name)
    url = BASE + 'share/' + quote(fn, safe='') + '.html'
    img_url = celebs[name]['img']
    page_lastmod = celeb_page_lastmod('share/' + fn + '.html', name)

    lines += [
        '  <url>',
        '    <loc>' + esc_xml(url) + '</loc>',
        '    <lastmod>' + page_lastmod + '</lastmod>',
        '    <changefreq>weekly</changefreq>',
        '    <priority>0.7</priority>',
    ]

    # 셀럽 프로필 이미지
    if img_url and img_url.startswith('http'):
        lines += [
            '    <image:image>',
            '      <image:loc>' + esc_xml(img_url) + '</image:loc>',
            '      <image:title>' + esc_xml(name) + ' 프로필</image:title>',
            '      <image:caption>' + esc_xml(name) + '의 독서 리스트 - 최애의 독서</image:caption>',
            '    </image:image>',
        ]

    # 책 표지 이미지 (최대 5개)
    added_covers = 0
    for b in celebs[name]['books']:
        if added_covers >= 5:
            break
        if b['coverUrl'] and b['coverUrl'].startswith('http'):
            lines += [
                '    <image:image>',
                '      <image:loc>' + esc_xml(b['coverUrl']) + '</image:loc>',
                '      <image:title>' + esc_xml(b['title']) + ' 표지</image:title>',
                '    </image:image>',
            ]
            added_covers += 1

    lines.append('  </url>')

# 랭킹 페이지 (예전엔 sitemap에 없어 홈·셀럽 페이지 링크로만 발견됐다)
lines += [
    '  <url>',
    '    <loc>' + BASE + 'share/ranking.html</loc>',
    '    <lastmod>' + lastmod_for('share/ranking.html') + '</lastmod>',
    '    <changefreq>weekly</changefreq>',
    '    <priority>0.6</priority>',
    '  </url>',
]

# 책 역방향 페이지
for fn, title in book_pages:
    if title not in ko_book_indexed:
        continue
    url = BASE + 'share/book/' + quote(fn, safe='') + '.html'
    book_lastmod = book_page_lastmod('share/book/' + fn + '.html', title)
    lines += [
        '  <url>',
        '    <loc>' + esc_xml(url) + '</loc>',
        '    <lastmod>' + book_lastmod + '</lastmod>',
        '    <changefreq>weekly</changefreq>',
        '    <priority>0.6</priority>',
    ]

    # 책 표지 이미지
    binfo = book_celebs.get(title, {})
    cover = binfo.get('coverUrl', '')
    if cover and cover.startswith('http'):
        lines += [
            '    <image:image>',
            '      <image:loc>' + esc_xml(cover) + '</image:loc>',
            '      <image:title>' + esc_xml(title) + ' 표지</image:title>',
            '    </image:image>',
        ]

    lines.append('  </url>')

# /en/ 영문 페이지 (영문 데이터가 있을 때만)
if en_celeb_pages or en_book_pages:
    en_index_lastmod = lastmod_for('en/index.html')
    lines += [
        '  <url>',
        '    <loc>' + EN_BASE + '</loc>',
        '    <lastmod>' + en_index_lastmod + '</lastmod>',
        '    <changefreq>weekly</changefreq>',
        '    <priority>0.7</priority>',
        '  </url>',
    ]
    lines += [
        '  <url>',
        '    <loc>' + EN_BASE + 'share/ranking.html</loc>',
        '    <lastmod>' + lastmod_for('en/share/ranking.html') + '</lastmod>',
        '    <changefreq>weekly</changefreq>',
        '    <priority>0.6</priority>',
        '  </url>',
    ]
    for cslug, _r, _np, _nb in en_category_pages:
        lines += [
            '  <url>',
            '    <loc>' + EN_BASE + 'category/' + cslug + '.html</loc>',
            '    <lastmod>' + lastmod_for('en/category/' + cslug + '.html') + '</lastmod>',
            '    <changefreq>weekly</changefreq>',
            '    <priority>0.7</priority>',
            '  </url>',
        ]
    for lslug, _w, _sh, _t in en_list_pages:
        lines += [
            '  <url>',
            '    <loc>' + EN_BASE + 'list/' + lslug + '.html</loc>',
            '    <lastmod>' + lastmod_for('en/list/' + lslug + '.html') + '</lastmod>',
            '    <changefreq>weekly</changefreq>',
            '    <priority>0.7</priority>',
            '  </url>',
        ]
    for gslug, _g, _nm, _nb in en_group_pages:
        lines += [
            '  <url>',
            '    <loc>' + EN_BASE + 'group/' + gslug + '.html</loc>',
            '    <lastmod>' + lastmod_for('en/group/' + gslug + '.html') + '</lastmod>',
            '    <changefreq>weekly</changefreq>',
            '    <priority>0.6</priority>',
            '  </url>',
        ]
    for slug, name_en, name_ko in en_celeb_pages:
        url = make_en_celeb_url(name_en)
        lines += [
            '  <url>',
            '    <loc>' + esc_xml(url) + '</loc>',
            '    <lastmod>' + celeb_page_lastmod('en/share/' + slug + '.html', name_ko) + '</lastmod>',
            '    <changefreq>weekly</changefreq>',
            '    <priority>0.6</priority>',
            '  </url>',
        ]
    for slug, t_en, t_ko in en_book_pages:
        if t_ko not in en_book_indexed:
            continue
        url = make_en_book_url(t_en)
        lines += [
            '  <url>',
            '    <loc>' + esc_xml(url) + '</loc>',
            '    <lastmod>' + book_page_lastmod('en/share/book/' + slug + '.html', t_ko) + '</lastmod>',
            '    <changefreq>weekly</changefreq>',
            '    <priority>0.5</priority>',
            '  </url>',
        ]

# 같은 URL이 두 번 실리지 않도록 <url> 블록 단위로 중복을 걷어낸다.
_dedup, _seen_loc, _blk, _in_blk = [], set(), [], False
for _ln in lines:
    if _ln.strip() == '<url>':
        _in_blk, _blk = True, [_ln]
    elif _in_blk:
        _blk.append(_ln)
        if _ln.strip() == '</url>':
            _loc = next((x.strip() for x in _blk if x.strip().startswith('<loc>')), '')
            if _loc not in _seen_loc:
                _seen_loc.add(_loc)
                _dedup.extend(_blk)
            _in_blk = False
    else:
        _dedup.append(_ln)
lines = _dedup

lines.append('</urlset>')
save_page_lastmod()

write_if_changed('sitemap.xml', '\n'.join(lines) + '\n')

total_urls = sum(1 for l in lines if l.lstrip().startswith('<loc>'))
print(f"✅ sitemap.xml 생성: {total_urls}개 URL (이미지 사이트맵 포함)")

# ── 8. robots.txt 생성 (사이트맵 위치 명시) ─────────────────────────
#
# 구글이 사이트맵을 "가져올 수 없음" 에러의 가장 흔한 원인:
# robots.txt에 Sitemap 선언이 없거나, Disallow 규칙이 충돌하는 경우

# 주의: 과거 `Disallow: /*?celeb=`는 index.html이 ?celeb= 파라미터를 실제로
# 사용(셀럽 필터)하기 때문에 자기 사이트의 정상 트래픽을 차단하는 모순이었음.
# rel="nofollow" 처리되어 있고 정적 share/*.html이 정식 색인 대상이므로 제거.
robots_txt = (
    'User-agent: *\n'
    'Allow: /\n'
    # 원자료(data.csv, data/ 아래 셀럽별 상세)는 크롤링 대상에서 뺀다.
    # data.json은 막지 않는다 — 홈(index.html)이 이 파일로 화면을 그리므로
    # 구글봇이 못 받으면 렌더링된 홈이 빈 목록으로 보인다(구글 권장: 렌더링
    # 리소스 차단 금지). robots.txt는 스크래퍼가 무시하므로 막아도 보호 효과는 없다.
    'Disallow: /data.csv\n'
    'Disallow: /data/\n'
    'Disallow: /lookup_csv/\n'
    '\n'
    'Sitemap: ' + BASE + 'sitemap.xml\n'
    'Sitemap: ' + BASE + 'feed.xml\n'
)

write_if_changed('robots.txt', robots_txt)
print("✅ robots.txt 생성 (사이트맵 위치 포함)")

# ── 8.5. llms.txt — AI 검색(ChatGPT·Perplexity·네이버 AI 브리핑 등) 안내 ──
# AI 크롤러가 사이트가 무엇이고 어떤 페이지가 '답'인지 바로 알게 하는 목차(llmstxt.org 형식).
# 인용할 때 출처를 밝혀 달라는 데이터 이용 안내도 함께 적는다.
_llms = [
    '# 최애의 독서 (Favorbook)',
    '',
    '> K-pop 아이돌·배우·가수 등 한국 연예인 ' + str(len(celebs)) + '명이 읽었거나 추천한 책 '
    + str(len(book_celebs)) + '권을 공개 출처(인터뷰·방송·유튜브·SNS)와 함께 정리한 독서 아카이브.',
    '',
    '- 모든 항목에 최초 확인 출처 링크가 있다. 셀럽 페이지 첫 문단에 확인된 권수·대표 도서·출처 종류·마지막 업데이트 날짜가 있다.',
    '- 본인이 쓴 책이나 출연작의 원작은 넣지 않는다.',
    '- 인용할 때는 사이트명(최애의 독서)과 해당 페이지 링크를 밝혀 주세요. 데이터베이스 전체 복제나 자동 대량 수집은 허용하지 않습니다: '
    + BASE + 'data-policy.html',
    '',
    '## 모음 페이지',
    '',
    '- [아이돌 읽은 책 모음](' + IDOL_HUB_URL + '): K-pop 아이돌이 많이 읽은 책 순위',
    '- [배우 읽은 책 모음](' + ACTOR_HUB_URL + '): 드라마·영화 배우가 많이 읽은 책 순위',
    '- [가수 읽은 책 모음](' + MUSICIAN_HUB_URL + '): 가수·뮤지션이 많이 읽은 책 순위',
    '- [연예인 읽은 책 모음](' + CELEB_HUB_URL + '): 전체 연예인이 많이 읽은 책 순위',
    '- [셀럽 독서 랭킹](' + BASE + 'share/ranking.html): 많이 읽힌 책과 책을 많이 읽은 셀럽',
    '- [작가별 읽은 책](' + AUTHOR_HUB_URL + '): 셀럽이 많이 읽은 작가 목록',
    '',
    '## 작가별',
    '',
]
_llms += ['- [' + a + '](' + make_author_url(a) + '): 셀럽 ' + str(nc) + '명, 책 ' + str(nb) + '권'
          for a, nc, _nm, nb, _top, _u in author_index]
_llms += ['', '## 그룹별', '']
_llms += ['- [' + g['ko'] + '](' + make_group_url(g) + '): 멤버 ' + str(len(g['members'])) + '명, 책 '
          + str(g['n_books']) + '권'
          for g in sorted(ko_groups.values(), key=lambda g: g['ko'])]
_llms += ['', '## 셀럽별 독서 기록', '']
_llms += ['- [' + n + '](' + make_celeb_url(n) + '): ' + str(len(celebs[n]['books'])) + '권'
          for n in sorted(celebs, key=title_sort_key)]
_llms += ['', '## Optional', '',
          '- [English version](' + EN_BASE + '): Korean celebrities\' reading lists in English',
          '- [English llms.txt](' + EN_BASE + 'llms.txt): English guide for AI search and crawlers',
          '- [RSS](' + BASE + 'feed.xml): 최근 추가된 책',
          '']
write_if_changed('llms.txt', '\n'.join(_llms))
print(f"✅ llms.txt 생성")

# 영문 llms.txt — 영어권 AI 검색이 사이트를 영어로 설명하고 영문 페이지를 인용하도록 돕는다.
_llms_en = [
    '# Favorbook — what K-pop idols and Korean celebrities read',
    '',
    '> A source-linked archive of the books read or recommended by ' + str(len(en_celeb_pages))
    + ' K-pop idols, K-drama and K-movie actors, directors, musicians and other Korean celebrities. '
    'Every book links to the interview, YouTube video, broadcast or social post where it came up. '
    'Use it to find out what your bias (favorite idol) reads.',
    '',
    '- Each celebrity page opens with a quick-facts summary: top picks, most-read authors, how many '
    'books have an official English edition, source types and the last update date.',
    '- Books the celebrity wrote, and the original books behind works they starred in, are excluded.',
    '- Titles with an asterisk are machine-translated where no official English edition was confirmed; '
    'the Korean original title is always shown next to them.',
    '- When citing, name the site (Favorbook) and link the specific page. Bulk copying or automated '
    'mass collection of the database is not permitted (policy, in Korean): ' + BASE + 'data-policy.html',
    '- The Korean site is the full archive (' + str(len(celebs)) + ' people); English pages exist for '
    'celebrities whose names and book titles have been checked.',
    '',
    '## Browse by category',
    '',
]
_llms_en += ['- [' + EN_ROLE_INFO[role]['hub_name'] + '](' + EN_BASE + 'category/' + cslug + '.html): '
             + str(n_p) + ' people, ' + str(n_b) + ' books'
             for cslug, role, n_p, n_b in sorted(en_category_pages, key=lambda c: -c[2])]
_llms_en += ['', '## Browse by topic', '']
_llms_en += ['- [' + t + '](' + EN_BASE + 'list/' + lslug + '.html): ' + str(len(_list_rows[lslug])) + ' books'
             for lslug, _w, _sh, t in en_list_pages]
_llms_en += ['', '## Browse by group', '']
_llms_en += ['- [' + g + '](' + EN_BASE + 'group/' + gslug + '.html): ' + str(nm) + ' members, '
             + str(nb) + ' books'
             for gslug, g, nm, nb in sorted(en_group_pages, key=lambda g: g[1].lower())]
_top_books_en = sorted(en_book_pages, key=lambda b: (-len(book_celebs[b[2]]['celebs']), b[1].lower()))[:40]
_llms_en += ['', '## Most-read books', '']
_llms_en += ['- [' + plain_en(t_en) + '](' + make_en_book_url(t_en) + '): read by '
             + str(len(book_celebs[t_ko]['celebs'])) + ' celebrities'
             for _s, t_en, t_ko in _top_books_en]
_llms_en += ['', '## Celebrity reading lists', '']
_llms_en += ['- [' + plain_en(n_en) + '](' + make_en_celeb_url(n_en) + '): '
             + str(len(celebs[n_ko]['books'])) + ' books'
             for _s, n_en, n_ko in sorted(en_celeb_pages, key=lambda c: plain_en(c[1]).lower())]
_llms_en += ['', '## Optional', '',
             '- [Korean version](' + BASE + '): the full archive in Korean',
             '- [llms.txt (Korean)](' + BASE + 'llms.txt)',
             '']
write_if_changed('en/llms.txt', '\n'.join(_llms_en))
print(f"✅ en/llms.txt 생성")

# ── 9. feed.xml 자동 생성 ───────────────────────────────────────────

import email.utils, time

def rfc822(date_str):
    """YYYY-MM-DD → RFC 822 형식"""
    t = time.strptime(date_str, '%Y-%m-%d')
    return email.utils.formatdate(time.mktime(t), localtime=True)

pub_date = rfc822(TODAY)

feed_items = []

# 가장 많이 읽힌 책 TOP 5를 RSS 아이템으로
for title, binfo in top_books[:5]:
    fn = safe_book_filename(title)
    book_url = BASE + 'share/book/' + quote(fn, safe='') + '.html'
    feed_items.append(
        '    <item>\n'
        '      <title>' + esc_xml(title) + ' - ' + str(len(binfo['celebs'])) + '명의 셀럽이 읽은 책</title>\n'
        '      <link>' + book_url + '</link>\n'
        '      <description>' + '읽은 셀럽: ' + esc_xml(', '.join(binfo['celebs'])) + '</description>\n'
        '      <pubDate>' + pub_date + '</pubDate>\n'
        '      <guid isPermaLink="true">' + book_url + '</guid>\n'
        '    </item>'
    )

# 가장 많은 책을 읽은 셀럽 TOP 3
top_celeb_list = sorted(celebs.items(), key=lambda x: len(x[1]['books']), reverse=True)[:3]
for name, info in top_celeb_list:
    fn = safe_filename(name)
    celeb_url = BASE + 'share/' + quote(fn, safe='') + '.html'
    feed_items.append(
        '    <item>\n'
        '      <title>' + esc_xml(name) + '의 독서 리스트 (' + str(len(info['books'])) + '권)</title>\n'
        '      <link>' + celeb_url + '</link>\n'
        '      <description>' + esc_xml(name) + '의 인생책·읽은 책 ' + str(len(info['books'])) + '권을 확인해 보세요.</description>\n'
        '      <pubDate>' + pub_date + '</pubDate>\n'
        '      <guid isPermaLink="true">' + celeb_url + '</guid>\n'
        '    </item>'
    )

feed_xml = (
    '<?xml version="1.0" encoding="UTF-8" ?>\n'
    '<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">\n'
    '<channel>\n'
    '  <title>최애의 독서 | 당신이 좋아하는, 그들이 읽은 책</title>\n'
    '  <link>' + BASE + '</link>\n'
    '  <description>아이돌, 셀럽, 연예인 나의 최애가 읽은 책, 인생책을 한곳에 모은 아카이브입니다.</description>\n'
    '  <language>ko-kr</language>\n'
    '  <lastBuildDate>' + pub_date + '</lastBuildDate>\n'
    '  <atom:link href="' + BASE + 'feed.xml" rel="self" type="application/rss+xml" />\n'
    '\n' + '\n\n'.join(feed_items) + '\n'
    '</channel>\n'
    '</rss>\n'
)

write_if_changed('feed.xml', feed_xml)
print(f"✅ feed.xml 자동 생성: {len(feed_items)}개 아이템")

print("\n🎉 빌드 완료!")
