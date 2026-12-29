// 새 디자인의 밝은/어두운 화면 전환. <head>에서 바로 실행해 화면이 깜빡이지 않게 한다.
// 고른 값은 이 브라우저에 기억한다. 주소 뒤에 ?theme=dark / ?theme=light 를 붙여도 된다.
(function () {
  var KEY = 'favorbook-theme';
  var root = document.documentElement;
  var stored = null;
  try { stored = localStorage.getItem(KEY); } catch (e) {}
  var asked = (location.search.match(/[?&]theme=(dark|light)/) || [])[1];
  var theme = asked || stored || 'light';
  root.setAttribute('data-theme', theme);
  if (asked) { try { localStorage.setItem(KEY, asked); } catch (e) {} }

  document.addEventListener('DOMContentLoaded', function () {
    var slot = document.querySelector('.bar .right, .topbar-actions');
    if (!slot) return;
    var btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'theme-btn';
    var paint = function () {
      var dark = root.getAttribute('data-theme') === 'dark';
      var en = root.lang === 'en';
      btn.textContent = dark ? (en ? '☀ Light' : '☀ 밝게') : (en ? '☾ Dark' : '☾ 어둡게');
      btn.setAttribute('aria-label', dark
        ? (en ? 'Switch to light mode' : '밝은 화면으로 바꾸기')
        : (en ? 'Switch to dark mode' : '어두운 화면으로 바꾸기'));
    };
    btn.addEventListener('click', function () {
      var next = root.getAttribute('data-theme') === 'dark' ? 'light' : 'dark';
      root.setAttribute('data-theme', next);
      try { localStorage.setItem(KEY, next); } catch (e) {}
      paint();
    });
    paint();
    slot.appendChild(btn);
  });
})();

// 맨 위로 가는 단추(오른쪽 아래). 조금 내려가면 나타난다. 홈은 index.html에 같은 단추가 이미 있어 건너뛴다.
document.addEventListener('DOMContentLoaded', function () {
  if (document.getElementById('scroll-top-btn')) return;
  var en = document.documentElement.lang === 'en';
  var style = document.createElement('style');
  style.textContent =
    '.to-top{position:fixed;right:max(24px,env(safe-area-inset-right));bottom:max(24px,env(safe-area-inset-bottom));z-index:39;'
    + 'width:48px;height:48px;padding:0;display:flex;align-items:center;justify-content:center;border:1px solid var(--border);border-radius:50%;'
    + 'background:var(--bg);color:var(--ink);font:700 20px/1 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;cursor:pointer;'
    + 'opacity:0;visibility:hidden;transition:opacity .3s,visibility .3s,transform .2s}'
    + '.to-top.on{opacity:1;visibility:visible}'
    + '.to-top:hover{background:var(--yellow);color:var(--on-yellow);transform:translateY(-4px)}'
    + '@media print{.to-top{display:none}}';
  document.head.appendChild(style);
  var btn = document.createElement('button');
  btn.type = 'button';
  btn.className = 'to-top';
  btn.textContent = '↑';
  btn.setAttribute('aria-label', en ? 'Back to top' : '맨 위로');
  btn.addEventListener('click', function () {
    var calm = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    window.scrollTo({ top: 0, behavior: calm ? 'auto' : 'smooth' });
  });
  document.body.appendChild(btn);
  var paint = function () { btn.classList.toggle('on', window.scrollY > 600); };
  window.addEventListener('scroll', paint, { passive: true });
  paint();
});
