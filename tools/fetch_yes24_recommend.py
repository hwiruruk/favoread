#!/usr/bin/env python3
"""셀럽 이름 -> 예스24 작가번호 탐색 -> 예스24 '작가파일'의 '작가의 추천'(= 아티스트의 추천) 수집.
알라딘 '저자의 추천'(tools/fetch_aladin_recommend.py)을 대신한다.

사용: python3 tools/fetch_yes24_recommend.py [--names 최정훈(잔나비),조인성] [--limit N] [--out 파일.csv]
      (--names 없으면 data.csv 의 '연예인' 열 전체. 이미 처리한 이름은 캐시로 건너뜀)
      python3 tools/fetch_yes24_recommend.py --ids 352906,114022     # 작가번호를 바로 지정

예스24 구조 (최정훈(잔나비) 작가파일로 확인)
  작가파일   https://www.yes24.com/product/author/{작가번호}
             <title> = "이름 | 직업 - 예스24"   (직업: 아티스트·문학가·…)
             '작가의 추천' 섹션(#authorRecommendList)이 서버에서 이미 렌더링돼 있다.
             화면에는 '아티스트의 추천'처럼 직업별 이름으로 나온다.
  추천 목록  GET /Product/Author/GetAuthorRecommendList?authNo={번호}&pageNumber={n}&pageSize={m}
             (화면 페이저 1·2 가 이 요청이다. pageSize 를 크게 주면 한 번에 다 온다.)
             <li class="item"> 하나가 추천 한 건:
               · /product/goods/{상품번호}     — 책 링크 (표지 https://image.yes24.com/goods/{상품번호}/L)
               · .info_name a                  — 도서명
               · .info_auth .auth a            — 저자 (여러 명이면 여러 개)
               · .info_pub a                   — 출판사
               · .info_origin                  — 추천사 본문 (펼쳐보기 전체 텍스트가 이미 들어 있음)
  이름 -> 번호  https://www.yes24.com/product/search?domain=ALL&query={이름}
             결과 속 저자 링크 ...&authorNo={번호}&author={표기} 에서 얻는다.
             표기는 '최정훈 (잔나비)' 처럼 괄호 앞에 공백이 들어간다.

알라딘 쪽과 다른 점
  · 알라딘은 '이 책을 이 사람이 추천'이 도서명 옆 마이리스트 칸이었고 광고 문구가 섞였다.
    예스24 는 칸이 분명해서 판촉 문구 거름 작업이 필요 없다.
  · 예스24 추천사에는 날짜가 없다.
"""
import argparse, csv, html, json, os, re, sys, threading, time, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor

UA = {"User-Agent": "Mozilla/5.0"}
BASE = "https://www.yes24.com"
SEARCH = BASE + "/product/search?domain={d}&query={k}"
AUTHOR = BASE + "/product/author/{n}"
RECLIST = BASE + "/Product/Author/GetAuthorRecommendList?authNo={n}&pageNumber={p}&pageSize=50"
CACHE = os.path.join(os.path.dirname(__file__), ".yes24_cache.json")
SLEEP = 0.4


def get(url):
    for _ in range(3):
        try:
            return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30).read().decode("utf-8", "ignore")
        except Exception:
            time.sleep(2)
    return ""


def base_name(n):  # 'RM(BTS)' -> 'RM'
    return re.sub(r"\(.*", "", n).strip()


def norm(s):  # '최정훈 (잔나비)' == '최정훈(잔나비)'
    return re.sub(r"\s+", "", html.unescape(s)).lower()


def clean(s):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s))).strip()


def candidates(full):
    """이름으로 검색해 (작가번호, 표기) 후보를 모은다. 표기가 이름과 같은 것만, 전체 표기(괄호 포함)가 같은 것을 앞에."""
    base = base_name(full)
    found = {}
    qs = [full] if full == base else [full, base + " " + re.sub(r".*\((.*)\).*", r"\1", full)]
    for q in qs:
        for d in ("ALL", "MUSIC"):
            page = get(SEARCH.format(d=d, k=urllib.parse.quote(q)))
            for no, label in re.findall(r"authorNo=(\d+)&(?:amp;)?author=([^\"&]+)", page):
                label = urllib.parse.unquote(html.unescape(label))
                found.setdefault(no, label)
            time.sleep(SLEEP)
    exact = [n for n, l in found.items() if norm(l) == norm(full)]
    same = [n for n, l in found.items() if base_name(l) == base and n not in exact]
    return (exact + same)[:8], found


def author_page(no):
    """작가파일 제목에서 이름·직업을 읽는다. 없는 번호면 None."""
    m = re.search(r"<title>(.*?)</title>", get(AUTHOR.format(n=no)), re.S)
    if not m or "|" not in m.group(1):
        return None
    name, rest = m.group(1).split("|", 1)
    return {"name": clean(name), "job": clean(rest.replace("- 예스24", ""))}


def parse_list(h):
    items = []
    for it in re.findall(r'<li class="item">(.*?)</li>\s*(?=<li class="item">|</ul>)', h, flags=re.S):
        gid = re.search(r"/product/goods/(\d+)", it)
        title = re.search(r'info_name">\s*<a[^>]*>(.*?)</a>', it, re.S)
        if not gid or not title:
            continue
        pub = re.search(r'info_pub"><a[^>]*>(.*?)</a>', it, re.S)
        txt = re.search(r'info_origin">(.*?)</span>', it, re.S)
        items.append({
            "상품번호": gid.group(1),
            "도서명": clean(title.group(1)),
            "저자": ", ".join(clean(x) for x in re.findall(r'class="auth"><a[^>]*>(.*?)</a>', it)),
            "출판사": clean(pub.group(1)) if pub else "",
            "추천사": clean(txt.group(1)) if txt else "",
        })
    return items


def recommendations(no):
    items, seen = [], set()
    for p in range(1, 20):
        got = [i for i in parse_list(get(RECLIST.format(n=no, p=p))) if i["상품번호"] not in seen]
        time.sleep(SLEEP)
        if not got:
            break
        for i in got:
            seen.add(i["상품번호"])
        items += got
    return items


def flags(c, it):
    f = []
    if c.get("동명후보"): f.append("동명후보 " + "/".join(c["동명후보"]))
    if not it["추천사"]: f.append("추천사 비어 있음")
    if re.search(r"(^|\s)중에서\s*$", it["추천사"]): f.append("인용 가능성")
    return "; ".join(f)


def fetch(no):
    a = author_page(no)
    if not a:
        return None
    return {"id": no, "name": a["name"], "job": a["job"], "items": recommendations(no)}


ROOT = os.path.join(os.path.dirname(__file__), "..")
# 예스24 작가파일의 직업 칸에서 연예인으로 볼 것. 문학가·인문/사회 저자 같은 일반 저자는 뺀다.
JOBS = re.compile(r"아티스트|유명|방송|배우|가수|연예")
HANGUL = re.compile(r"[가-힣]")   # 이름에 한글이 하나도 없으면 해외 아티스트로 보고 뺀다 (2026-12-20 요청)


def known_names():
    """이미 알라딘에서 찾아봤거나 기각한 이름. 새 이름 찾기에서 건너뛴다.
    data.csv(알라딘 검색 대상 전체) + 알라딘 추천사 CSV 2개 + 스캔 기록 + 편집기에서 삭제(기각)한 이름."""
    names = set()
    def add(n): names.add(norm(base_name(n)))
    for r in csv.DictReader(open(os.path.join(ROOT, "data.csv"), encoding="utf-8")): add(r["연예인"])
    d = os.path.join(ROOT, "data")
    for fn, col in (("aladin_recommend.csv", "연예인"), ("aladin_recommend_new.csv", "이름")):
        if os.path.exists(os.path.join(d, fn)):
            for r in csv.DictReader(open(os.path.join(d, fn), encoding="utf-8-sig")): add(r[col])
    if os.path.exists(os.path.join(d, "aladin_scan_hits.jsonl")):
        for l in open(os.path.join(d, "aladin_scan_hits.jsonl"), encoding="utf-8"):
            add(json.loads(l)["name"])
    if os.path.exists(os.path.join(d, "aladin_hidden.json")):
        for x in json.load(open(os.path.join(d, "aladin_hidden.json"), encoding="utf-8"))["items"]: add(x["연예인"])
    return names


def scan(lo, hi, threads, hits_path):
    """작가번호 [lo,hi) 를 훑어 '추천이 있고 직업이 연예인 계열'인 새 이름만 jsonl 에 덧붙인다."""
    scan_ids(range(lo, hi), threads, hits_path)
    print(f"{lo}~{hi-1} 완료", file=sys.stderr)


STATE = os.path.join(ROOT, "data", "yes24_scan_state.json")


def daily(count, threads, hits_path, state_path=STATE):
    """하루치: 상태 파일 queue([시작,끝) 구간 목록)의 앞에서부터 count 개 번호를 보고 커서를 옮긴다.
    GitHub Actions(.github/workflows/yes24-scan.yml)가 매일 돌린다."""
    st = json.load(open(state_path, encoding="utf-8"))
    q, ids = st["queue"], []
    while q and len(ids) < count:
        lo, hi = q[0]
        take = min(count - len(ids), hi - lo)
        ids += range(lo, lo + take)
        if lo + take >= hi: q.pop(0)
        else: q[0][0] = lo + take
    if not ids:
        print("훑을 번호가 없습니다 (큐가 비었어요)", file=sys.stderr); return
    scan_ids(ids, threads, hits_path)
    st["scanned"] = st.get("scanned", 0) + len(ids)
    st["updated"] = time.strftime("%Y-%m-%d")
    json.dump(st, open(state_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"{ids[0]}~{ids[-1]} {len(ids)}개 확인, 남은 구간 {q}", file=sys.stderr)


def scan_ids(ids, threads, hits_path):
    known = known_names()
    have = {json.loads(l)["id"] for l in open(hits_path, encoding="utf-8")} if os.path.exists(hits_path) else set()
    ids = [n for n in ids if str(n) not in have]   # 이미 찾은 사람은 다시 기록하지 않는다
    lock = threading.Lock()
    def one(n):
        time.sleep(0.1)
        if not parse_list(get(RECLIST.format(n=n, p=1))): return n, None
        a = author_page(n)
        if not a or not JOBS.search(a["job"]): return n, {"skip": a and a["job"]}
        if not HANGUL.search(a["name"]): return n, {"skip": "해외(이름에 한글 없음)"}
        return n, {"id": str(n), "name": a["name"], "job": a["job"], "items": recommendations(str(n)),
                   "known": norm(base_name(a["name"])) in known}
    jobs, n_hit, n_known = {}, 0, 0
    with ThreadPoolExecutor(min(threads, 8)) as ex, open(hits_path, "a", encoding="utf-8") as f:
        for n, r in ex.map(one, ids):
            if not r: continue
            if "skip" in r:
                jobs[r["skip"]] = jobs.get(r["skip"], 0) + 1; continue
            if r["known"]: n_known += 1; continue
            f.write(json.dumps(r, ensure_ascii=False) + "\n"); f.flush(); n_hit += 1
            print(r["id"], r["name"], r["job"], len(r["items"]), file=sys.stderr, flush=True)
    write_new_csv(hits_path)
    print(f"새 이름 {n_hit}명, 이미 아는 이름 {n_known}명, 건너뛴 직업 {jobs}", file=sys.stderr)


CATEGORY = BASE + "/Product/Author/CategoryAuthorList?type=region&domain=01&section={s}&pageNumber={p}&pageSize=50&order=regist"
HITS = os.path.join(ROOT, "data", "yes24_scan_hits.jsonl")
NEW_CSV = os.path.join(ROOT, "data", "yes24_recommend_new.csv")


def category_authors(section="13"):
    """예스24 작가파일 분류 목록(13=유명/방송인, 국내작가)의 (작가번호, 이름)을 끝 페이지까지 모은다."""
    out, seen = [], set()
    for p in range(1, 30):
        h = get(CATEGORY.format(s=section, p=p))
        got = [(n, clean(t)) for n, t in re.findall(r'/product/author/(\d+)">([^<]+)</a>', h) if clean(t)]
        got = [g for g in got if g[0] not in seen]
        if not got: break
        for n, t in got: seen.add(n)
        out += got
        time.sleep(SLEEP)
    return out


def discover(section="13"):
    """분류 목록에서 새 이름만 골라 추천을 읽고 HITS 에 덧붙인 뒤 CSV 를 다시 만든다."""
    known = known_names()
    have = {json.loads(l)["id"] for l in open(HITS, encoding="utf-8")} if os.path.exists(HITS) else set()
    people = category_authors(section)
    todo = [(n, t) for n, t in people if n not in have and norm(base_name(t)) not in known]
    print(f"분류 {len(people)}명, 이미 아는 이름 {sum(1 for n, t in people if norm(base_name(t)) in known)}명, 확인할 {len(todo)}명", file=sys.stderr)
    with open(HITS, "a", encoding="utf-8") as f:
        for n, t in todo:
            r = fetch(n)
            if r and r["items"]:
                r["known"] = False
                f.write(json.dumps(r, ensure_ascii=False) + "\n"); f.flush()
                print(n, r["name"], r["job"], len(r["items"]), file=sys.stderr)
    write_new_csv()


def write_new_csv(hits=HITS, out=NEW_CSV):
    """HITS(jsonl) -> data/yes24_recommend_new.csv. 편집기 '예스24 추천사' 창이 읽는다."""
    rows, seen = [], set()
    for l in open(hits, encoding="utf-8"):
        d = json.loads(l)
        if d["id"] in seen or not d.get("items"): continue
        seen.add(d["id"]); rows.append(d)
    with open(out, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["이름", "예스24작가번호", "직업", "도서명", "저자", "출판사", "추천사", "예스24상품번호", "확인필요", "출처"])
        for d in sorted(rows, key=lambda x: x["name"]):
            for it in d["items"]:
                w.writerow([d["name"], d["id"], d["job"], it["도서명"], it["저자"], it["출판사"], it["추천사"],
                            it["상품번호"], flags({}, it), AUTHOR.format(n=d["id"])])
    print(f"{len(rows)}명 -> {out}", file=sys.stderr)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--daily", type=int, default=0, help="하루치: 상태 파일 queue 앞에서 N개 번호만 훑기")
    ap.add_argument("--discover", action="store_true", help="예스24 '유명/방송인' 분류에서 새 이름 찾기 (알라딘에서 본·기각한 이름 제외)")
    ap.add_argument("--scan", help="작가번호 구간 '시작-끝'을 훑어 새 이름 찾기 (예: 348000-358000)")
    ap.add_argument("--threads", type=int, default=8)
    ap.add_argument("--hits", default=os.path.join(ROOT, "data", "yes24_scan_hits.jsonl"))
    ap.add_argument("--names"); ap.add_argument("--ids"); ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--out", default="yes24_recommend.csv")
    a = ap.parse_args()
    if a.discover: return discover()
    if a.daily: return daily(a.daily, a.threads, a.hits)
    if a.scan:
        lo, hi = map(int, a.scan.split("-")); return scan(lo, hi, a.threads, a.hits)
    cache = json.load(open(CACHE, encoding="utf-8")) if os.path.exists(CACHE) else {}
    rows = []
    if a.ids:  # 번호 직접 지정
        for no in a.ids.split(","):
            r = fetch(no.strip())
            if r and r["items"]:
                rows.append((r["name"], r, {}))
            print(no, "->", r and r["name"], r and len(r["items"]), file=sys.stderr)
    else:
        if a.names:
            names = a.names.split(",")
        else:
            root = os.path.join(os.path.dirname(__file__), "..", "data.csv")
            names = sorted({r["연예인"] for r in csv.DictReader(open(root, encoding="utf-8"))})
        if a.limit: names = names[:a.limit]
        def lookup(n):
            ids, _ = candidates(n)
            hits = []
            for i in ids:
                r = fetch(i)
                if r and r["items"]:
                    hits.append(r)
            found = hits[0] if hits else None
            if found: found["동명후보"] = [h["id"] for h in hits[1:]]
            return n, found or {"id": None, "items": []}
        todo = [n for n in names if n not in cache]
        with ThreadPoolExecutor(max(1, a.threads)) as ex:   # 이름 검색을 병렬로 (--threads, 기본 8)
            for n, res in ex.map(lookup, todo):
                cache[n] = res
                json.dump(cache, open(CACHE, "w", encoding="utf-8"), ensure_ascii=False)
        for n in names:
            c = cache[n]
            print(n, "->", c["id"], len(c["items"]), file=sys.stderr)
            if c["id"]: rows.append((n, c, c))
    with open(a.out, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["연예인", "예스24작가번호", "직업", "도서명", "저자", "출판사", "추천사", "예스24상품번호", "확인필요", "출처"])
        for n, c, meta in rows:
            for it in c["items"]:
                w.writerow([n, c["id"], c.get("job", ""), it["도서명"], it["저자"], it["출판사"], it["추천사"],
                            it["상품번호"], flags(meta, it), AUTHOR.format(n=c["id"])])


if __name__ == "__main__":
    main()
