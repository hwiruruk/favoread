/**
 * Book Stack · 최애의 독서(favorbook) 공용 예스24 Open API 프록시 — Cloudflare Worker
 *
 * 이 Worker 하나를 Book Stack(hwiruruk.github.io)과 최애의 독서 편집기
 * (favorbook.co.kr)가 함께 쓴다. 예스24 경로(/goods/itemList, /goods/itemDetail)의
 * 동작은 두 저장소의 예전 코드와 똑같고, /library/* 경로만 추가됐다. 그래서 이
 * 파일로 교체해도 최애의 독서 쪽 검색은 그대로 동작한다.
 *
 * 왜 필요한가:
 * 예스24 Open API는 발급받은 API Key를 `X-Api-Key` 요청 헤더에 담아 인증한다.
 * 알라딘과 달리 헤더 인증이라, 편집기(브라우저)에서 <script> 태그(JSONP)로도,
 * 일반 fetch로도 직접 부를 수 없다(커스텀 헤더를 실으려면 서버가 필요하다).
 * 예스24 공식 문서도 "API Key는 클라이언트 사이드 코드에 직접 포함하지
 * 마세요"라고 명시한다.
 *
 * 그래서 이 Worker는:
 *  - API Key를 Worker의 환경변수(secret)로만 보관한다 (Book Stack 페이지나
 *    localStorage에는 전혀 노출되지 않음).
 *  - Book Stack은 이 Worker의 URL만 알면 되고, 커스텀 헤더 없이 평범한 GET으로
 *    호출한다. Worker가 X-Api-Key를 붙여 예스24 서버로 대신 요청한다.
 *  - 허용된 경로(goods/itemList, goods/itemDetail)로만 전달해 오픈 프록시로
 *    악용되는 것을 막는다.
 *
 * ────────────────────────────────────────────────────────
 * 배포 방법 (10분, 무료):
 *
 * 1. https://dash.cloudflare.com → Workers & Pages → Create → Create Worker
 * 2. 이름 입력 (예: yes24-proxy) → Deploy
 * 3. "Edit code" → 기존 코드 전체 삭제 → 이 파일 내용 붙여넣기 → Deploy
 * 4. Settings → Variables and Secrets:
 *      YES24_API_KEY   = 예스24 개발자센터(developers.yes24.com)에서 발급받은
 *                        API Key (Secret으로 추가 — 절대 평문 Variable로 넣지
 *                        말 것. Encrypt 체크박스를 켜서 저장)
 *      ALLOWED_ORIGIN  = https://hwiruruk.github.io,https://favorbook.co.kr,http://localhost:8000,http://localhost:8765
 *                        (콤마 구분. 이 Worker를 부르는 모든 출처를 적을 것.
 *                        GitHub Pages는 저장소 경로와 무관하게 출처가
 *                        https://hwiruruk.github.io 하나이므로, 다른
 *                        github.io 프로젝트와 이 Worker를 함께 쓰고 있다면
 *                        이미 등록돼 있을 수 있다.)
 * 5. 생성된 URL 복사 (예: https://yes24-proxy.your-name.workers.dev)
 *
 * 사용 방법:
 * - Book Stack 우측 상단 "⚙️ 설정" 버튼 → 위 URL을 그대로 입력
 *   (끝에 슬래시나 경로를 붙이지 않음)
 * - 저장 후 검색창에서 예스24 검색 사용
 *
 * (선택) 도서관 소장 확인:
 *   DATA4LIB_API_KEY = 도서관 정보나루(data4library.kr)에서 발급받은 인증키
 *                      (Secret으로 추가). 넣으면 /library/check, /library/loan
 *                      경로가 동작한다. 서울 공공도서관 소장 여부와 내 지역(예:
 *                      구로구) 도서관의 소장·대출 가능 여부를 조회한다.
 *
 * 무료 한도: Cloudflare Workers 무료 플랜은 일 10만 요청 (충분).
 * 예스24 쪽 한도는 API Key 등급별로 별도 적용됨(기본키 기준 일 20,000회,
 * 초당 10회) — 발급받은 키의 등급을 developers.yes24.com에서 확인할 것.
 * ────────────────────────────────────────────────────────
 */

const YES24_BASE = 'https://apis.yes24.com/v1';
const DATA4LIB_BASE = 'https://data4library.kr/api';
// Book Stack이 Worker가 최신 코드인지 알아보는 데 쓰는 버전. /library 응답에 함께 실린다.
const WORKER_VERSION = '2026-12-21.3';
// 오픈 프록시 악용 방지: 아래 경로로만 전달 허용.
const ALLOWED_PATHS = new Set(['/goods/itemList', '/goods/itemDetail']);
const LIBRARY_PATHS = new Set(['/library/check', '/library/loan', '/ebook/kyobo']);

export default {
  async fetch(request, env) {
    if (request.method === 'OPTIONS') {
      return new Response(null, { headers: corsHeaders(request, env) });
    }

    const url = new URL(request.url);
    if (LIBRARY_PATHS.has(url.pathname)) {
      return handleLibrary(url, request, env);
    }
    if (!ALLOWED_PATHS.has(url.pathname)) {
      return json(
        { success: false, message: `허용되지 않은 경로입니다. 허용: ${[...ALLOWED_PATHS, ...LIBRARY_PATHS].join(', ')}`, data: null, errorCode: 'PROXY_PATH' },
        404, request, env
      );
    }

    if (!env.YES24_API_KEY) {
      return json(
        { success: false, message: 'Worker에 YES24_API_KEY가 설정되지 않았습니다. Cloudflare 대시보드 Settings → Variables and Secrets에서 추가하세요.', data: null, errorCode: 'PROXY_CONFIG' },
        500, request, env
      );
    }

    const upstream = new URL(YES24_BASE + url.pathname);
    upstream.search = url.search;

    let upstreamRes;
    try {
      upstreamRes = await fetch(upstream.toString(), {
        method: 'GET',
        headers: {
          'X-Api-Key': env.YES24_API_KEY,
          'Accept': 'application/json',
        },
      });
    } catch (e) {
      return json(
        { success: false, message: `예스24 서버 호출 실패: ${e.message}`, data: null, errorCode: 'PROXY_FETCH' },
        502, request, env
      );
    }

    const text = await upstreamRes.text();
    return new Response(text, {
      status: upstreamRes.status,
      headers: {
        ...corsHeaders(request, env),
        'content-type': 'application/json; charset=utf-8',
        'cache-control': 'no-store',
      },
    });
  },
};

function corsHeaders(request, env) {
  const origin = request.headers.get('Origin') || '';
  // ALLOWED_ORIGIN이 비어 있어도 두 서비스가 모두 동작하도록 기본값에 둘 다 넣어 둔다
  const allowList = ((env && env.ALLOWED_ORIGIN) || 'https://hwiruruk.github.io,https://favorbook.co.kr,http://localhost:8000,http://localhost:8765')
    .split(',').map(s => s.trim()).filter(Boolean);
  const allow = allowList.includes(origin) ? origin : allowList[0];
  return {
    'access-control-allow-origin': allow,
    'access-control-allow-methods': 'GET, OPTIONS',
    'access-control-allow-headers': 'Content-Type',
    'vary': 'Origin',
  };
}

function json(obj, status, request, env) {
  return new Response(JSON.stringify(obj), {
    status,
    headers: {
      ...corsHeaders(request, env),
      'content-type': 'application/json; charset=utf-8',
    },
  });
}

/* ──────────────────────────────────────────────────────────
 * 도서관 소장 확인 (도서관 정보나루 Open API)
 *
 * GET /library/check?isbn=&title=&author=&region=11&focus=구로구
 *   - isbn이 없으면 제목/저자로 정보나루 도서 검색(srchBooks)을 해서 ISBN13을 찾는다.
 *   - libSrchByBook(도서 소장 도서관 조회)으로 region(11=서울) 안의 소장 도서관을
 *     모두 받고, 주소에 focus(예: 구로구)가 들어간 곳을 따로 추린다.
 *   - 응답: { success, data: { isbn, matchedTitle, regionCount, focus: [{code,name}] } }
 *
 * GET /library/loan?isbn=&libCodes=코드1,코드2
 *   - bookExist(소장 및 대출 가능 여부)를 도서관별로 조회한다. 최대 20곳.
 *   - 응답: { success, data: { results: [{ code, hasBook, loanAvailable }] } }
 *
 * 정보나루 인증키는 일일 호출 한도가 있으므로(기본 500회), Book Stack은
 * 소장 조회는 1권당 1~2회, 대출 가능 조회는 사용자가 누를 때만 호출한다.
 * ────────────────────────────────────────────────────────── */
async function handleLibrary(url, request, env) {
  const fail = (message, status = 400, errorCode = 'LIB_BAD_REQUEST') =>
    json({ success: false, message, data: null, errorCode, worker: WORKER_VERSION }, status, request, env);
  const ok = data => json({ success: true, data, worker: WORKER_VERSION }, 200, request, env);

  if (url.pathname === '/ebook/kyobo') {
    try {
      return ok(await searchKyoboEbook(url.searchParams));
    } catch (e) {
      return fail(e.message || '전자도서관 조회 실패', e.badRequest ? 400 : 502, e.badRequest ? 'LIB_BAD_REQUEST' : 'EBOOK_FETCH');
    }
  }

  if (!env.DATA4LIB_API_KEY) {
    return fail('Worker에 DATA4LIB_API_KEY가 설정되지 않았습니다. 도서관 정보나루 인증키를 Secret으로 추가하세요.', 500, 'PROXY_CONFIG');
  }
  const p = url.searchParams;
  const call = async (api, params) => {
    const u = new URL(`${DATA4LIB_BASE}/${api}`);
    u.search = new URLSearchParams({ authKey: env.DATA4LIB_API_KEY, format: 'json', ...params }).toString();
    // 주의: 정보나루는 Accept가 application/json·text/html이면 HTTP 406을 돌려준다.
    // */* 일 때만 정상 응답하므로(format=json이 JSON을 정한다) 명시적으로 */*를 보낸다.
    const res = await fetch(u.toString(), { headers: { Accept: '*/*', 'User-Agent': 'BookStack-Worker' } });
    const text = await res.text();
    let body = null;
    try { body = JSON.parse(text); } catch { /* HTML 오류 페이지 등 */ }
    const r = body && body.response;
    if (!r) throw new Error(`정보나루 응답 오류 (HTTP ${res.status}, ${res.headers.get('content-type') || '형식 모름'})`);
    if (r.error) throw new Error(`정보나루: ${r.error}`);
    return r;
  };

  try {
    if (url.pathname === '/library/loan') {
      const isbn = cleanIsbn(p.get('isbn'));
      const codes = (p.get('libCodes') || '').split(',').map(s => s.trim()).filter(Boolean).slice(0, 20);
      if (!isbn || !codes.length) return fail('isbn과 libCodes가 필요합니다.');
      const results = await Promise.all(codes.map(async code => {
        try {
          const r = await call('bookExist', { libCode: code, isbn13: isbn });
          return { code, hasBook: r.result?.hasBook === 'Y', loanAvailable: r.result?.loanAvailable === 'Y' };
        } catch (e) {
          return { code, error: e.message };
        }
      }));
      return ok({ results });
    }

    // /library/check
    let isbn = cleanIsbn(p.get('isbn'));
    let matchedTitle = '';
    const title = (p.get('title') || '').trim();
    const author = (p.get('author') || '').trim();
    if (!isbn) {
      if (!title) return fail('isbn 또는 title이 필요합니다.');
      const r = await call('srchBooks', { title, pageNo: '1', pageSize: '10' });
      const docs = (r.docs || []).map(d => d.doc).filter(d => d && d.isbn13);
      const want = norm(title.split(/[:(\[]| - /)[0]);
      const firstAuthor = norm(author.split(/[,(]/)[0]);
      const pick =
        docs.find(d => norm(d.bookname).includes(want) && (!firstAuthor || norm(d.authors).includes(firstAuthor))) ||
        docs.find(d => norm(d.bookname).includes(want)) ||
        null;
      if (!pick) {
        return ok({ isbn: '', matchedTitle: '', regionCount: 0, focus: [], notFound: true });
      }
      isbn = cleanIsbn(pick.isbn13);
      matchedTitle = pick.bookname || '';
    }

    const region = /^\d{2}$/.test(p.get('region') || '') ? p.get('region') : '11';
    const focusName = (p.get('focus') || '').trim();
    const libs = [];
    for (let page = 1; page <= 3; page++) {
      const r = await call('libSrchByBook', { isbn, region, pageNo: String(page), pageSize: '200' });
      const batch = (r.libs || []).map(l => l.lib).filter(Boolean);
      libs.push(...batch);
      const total = Number(r.numFound || 0);
      if (batch.length < 200 || libs.length >= total) break;
    }
    const focus = focusName
      ? libs.filter(l => (l.address || '').includes(focusName)).map(l => ({ code: l.libCode, name: l.libName, homepage: l.homepage || '' }))
      : [];
    return ok({ isbn, matchedTitle, regionCount: libs.length, focus });
  } catch (e) {
    return fail(e.message || '도서관 조회 실패', 502, 'LIB_FETCH');
  }
}

/* ──────────────────────────────────────────────────────────
 * 교보 전자도서관 소장 확인
 *
 * GET /ebook/kyobo?site=https://ebook.guro.go.kr&title=&author=
 *   - 교보 전자도서관(…/elibrary-front/)의 공개 검색 페이지를 읽어 결과를 정리한다.
 *     로그인 없이 볼 수 있는 페이지만 읽고, 원문 HTML은 돌려주지 않는다.
 *   - 응답: { total, matches: [{ title, author, type, loaned, copies, reserved }], searchUrl }
 * ────────────────────────────────────────────────────────── */
async function searchKyoboEbook(p) {
  const bad = msg => Object.assign(new Error(msg), { badRequest: true });
  let site;
  try { site = new URL(p.get('site') || ''); } catch { throw bad('site가 올바른 주소가 아닙니다.'); }
  if (site.protocol !== 'https:' && site.protocol !== 'http:') throw bad('site는 http(s) 주소여야 합니다.');
  const title = (p.get('title') || '').trim();
  const author = (p.get('author') || '').trim();
  if (!title) throw bad('title이 필요합니다.');

  const core = title.split(/\s*[:(\[]|\s+-\s+/)[0].trim() || title;
  const searchUrl = `${site.origin}/elibrary-front/search/searchList.ink?` +
    new URLSearchParams({ schClst: 'all', schDvsn: '000', orderByKey: '', schTxt: core }).toString();
  const res = await fetch(searchUrl, { headers: { Accept: 'text/html,*/*', 'User-Agent': 'Mozilla/5.0 (BookStack-Worker)' } });
  if (!res.ok) throw new Error(`전자도서관 응답 오류 (HTTP ${res.status})`);
  const html = await res.text();
  if (!html.includes('book_resultList') && !/검색결과/.test(html)) throw new Error('전자도서관 검색 결과를 읽지 못했습니다(로그인이 필요한 사이트일 수 있음).');

  const strip = v => String(v || '').replace(/<[^>]*>/g, '').replace(/&amp;/g, '&').replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&quot;/g, '"').replace(/&#39;/g, "'").replace(/\s+/g, ' ').trim();
  const totalM = html.match(/총\s*(?:<strong>)?\s*([\d,]+)\s*개/);
  const total = totalM ? Number(totalM[1].replace(/,/g, '')) : 0;

  const items = [];
  const re = /<li class="tit">\s*<a[^>]*>([\s\S]*?)<\/a>/g;
  let m;
  const blocks = [];
  while ((m = re.exec(html))) blocks.push({ start: m.index, end: re.lastIndex, title: strip(m[1]) });
  blocks.forEach((b, i) => {
    const before = html.slice(blocks[i - 1] ? blocks[i - 1].end : Math.max(0, b.start - 3000), b.start);
    const after = html.slice(b.end, blocks[i + 1] ? blocks[i + 1].start : b.end + 4000);
    const typeM = [...before.matchAll(/<span class="small[^"]*">([^<]+)<\/span>/g)].pop();
    const writerM = after.match(/<li class="writer">([\s\S]*?)(?:<span>|<\/li>)/);
    const useM = after.match(/대출\s*:\s*<strong>\s*(\d+)\s*\/\s*(\d+)\s*<\/strong>[\s\S]*?예약\s*:\s*<strong>\s*(\d+)/);
    items.push({
      title: b.title,
      author: writerM ? strip(writerM[1]) : '',
      type: typeM ? strip(typeM[1]) : '',
      loaned: useM ? Number(useM[1]) : null,
      copies: useM ? Number(useM[2]) : null,
      reserved: useM ? Number(useM[3]) : null,
    });
  });

  const want = norm(core);
  const firstAuthor = norm(author.split(/[,(]/)[0]).slice(0, 4);
  const matches = items.filter(it => {
    const t = norm(it.title);
    if (!t || !want) return false;
    if (!(t.includes(want) || want.includes(t))) return false;
    return !firstAuthor || !it.author || norm(it.author).includes(firstAuthor) || firstAuthor.includes(norm(it.author).slice(0, 4));
  }).slice(0, 5);
  return { total, matches, searchUrl };
}

function cleanIsbn(v) {
  const s = String(v || '').replace(/[^0-9Xx]/g, '');
  return s.length === 13 || s.length === 10 ? s : '';
}

function norm(v) {
  return String(v || '').toLowerCase().replace(/<[^>]*>/g, '').replace(/[\s\p{P}\p{S}]/gu, '');
}
