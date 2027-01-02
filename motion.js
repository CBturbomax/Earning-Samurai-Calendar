/* ══ 움직임(1/2 회원님이 시안 보고 고르심) — build.py 가 화면 코드 맨 끝에 붙인다. 까닭·숫자는 docs/notes/screen.md 「움직임」 ══
   원칙: 차트는 다 그려진 그대로 두고 **나타나는 순간·바뀌는 순간만** 움직인다. 이 파일이 통째로 없어도 사이트는 똑같이 돈다.
   꺼지는 때: 그림 찍는 서버(webdriver) · '움직임 줄이기' 설정 · 느린 기기(사양이 낮거나, 재 보니 두 번 버벅임). */
(() => {
  const nav_ = navigator, weak = (nav_.hardwareConcurrency || 8) <= 2 || (nav_.deviceMemory || 8) <= 2;
  let ON = !nav_.webdriver && !weak && !matchMedia('(prefers-reduced-motion:reduce)').matches && !!Element.prototype.animate;
  if (/[?&]mo=1/.test(location.search)) ON = true;                 // 점검용 — 자동 브라우저에서도 켠다
  if (nav_.webdriver && !ON) return;
  const E = 'cubic-bezier(.2,.8,.2,1)', $ = id => document.getElementById(id), back = $('mdBack'), md = back.querySelector('.md'), fin = $('mdFin');

  /* 느린 기기 알아보기 — 움직이는 0.35초 동안 장면 간격의 가운데 값이 40ms(초당 25장)를 넘는 일이 두 번이면 그 뒤로 끈다 */
  let slow = 0, timing = 0;
  function watch() {
    if (timing || !ON) return;
    timing = 1;
    const d = [], t0 = performance.now();
    let p = t0;
    requestAnimationFrame(function f(n) {
      d.push(n - p); p = n;
      if (n - t0 < 350) return requestAnimationFrame(f);
      timing = 0;
      if (document.hidden) return;
      d.sort((a, b) => a - b);
      if (d[d.length >> 1] > 40 && ++slow > 1) ON = false;
    });
  }

  /* ── 팝업: 가운데에서 살짝 떠오르며 열리고, 가라앉으며 닫힌다 ── */
  let was = back.hidden, out = null;
  new MutationObserver(() => {
    if (back.hidden === was) return;
    was = back.hidden;
    if (out) { out.cancel(); out = null; back.classList.remove('mdout'); }
    if (!ON) return;
    if (!was) {
      md.animate([{ transform: 'translateY(26px) scale(.955)', opacity: 0 }, { opacity: 1, offset: .6 }, { transform: 'none', opacity: 1 }], { duration: 340, easing: E });
      back.animate([{ backgroundColor: 'rgba(6,10,14,0)' }, {}], { duration: 240 });
      watch();
    } else if (!PH) {                                              // 폰은 창 크기를 되돌리는 일과 겹쳐 닫힘은 그대로 둔다
      back.classList.add('mdout');
      md.animate([{}, { transform: 'translateY(20px) scale(.965)', opacity: 0 }], { duration: 170, easing: 'ease-in', fill: 'forwards' }).id = 'mdout';
      out = back.animate([{}, { backgroundColor: 'rgba(6,10,14,0)' }], { duration: 170, fill: 'forwards' });
      const a = out;
      a.onfinish = () => { if (out !== a) return; out = null; back.classList.remove('mdout'); a.cancel(); md.getAnimations().forEach(x => x.id === 'mdout' && x.cancel()); };
      a.oncancel = () => md.getAnimations().forEach(x => x.id === 'mdout' && x.cancel());
    }
  }).observe(back, { attributes: true, attributeFilter: ['hidden'] });

  /* ── 차트: 막대는 바닥에서 자라고 선은 그어진다(0.35초). 숫자와 눈금은 곧바로 보인다 ── */
  const big = s => { const r = s.getBoundingClientRect(); return r.width > 190 && r.height > 80; };
  const parts = s => [...s.querySelectorAll('rect,path,polyline,circle,text')].filter(e => !e.closest('defs,clipPath,mask'));
  const line = e => { if (!/^(path|polyline)$/.test(e.tagName)) return false; const c = getComputedStyle(e); return c.fill === 'none' && c.stroke !== 'none'; };
  const tidy = e => { e.style.transformBox = e.style.transformOrigin = e.style.vectorEffect = ''; if (!e.getAttribute('style')) e.removeAttribute('style'); };
  const play = (e, k, o) => { const a = e.animate(k, o); a.onfinish = a.oncancel = () => tidy(e); };
  /* 막대 고르기 — 투명한 누름칸·띠·배경은 빼고, 가장 많은 막대가 닿는 높이를 바닥으로 본다 */
  function bars(s, S) {
    const L = [], m = {};
    s.querySelectorAll('rect').forEach(e => {
      if (e.matches('.axhit,.qband') || e.closest('defs,clipPath,mask')) return;
      const r = e.getBoundingClientRect();
      if (r.width < 1.5 || r.width > S.width * .16 || r.height < .5) return;
      const c = getComputedStyle(e);
      if (c.fill === 'none' || /, 0\)$/.test(c.fill) || +c.opacity < .05 || +c.fillOpacity < .05 || c.visibility === 'hidden') return;
      L.push({ e, f: c.fill, x: r.left - S.left, y: r.top - S.top, w: r.width, h: r.height });
    });
    L.forEach(b => { for (const v of new Set([Math.round(b.y), Math.round(b.y + b.h)])) m[v] = (m[v] || 0) + 1; });
    let B = 0, n = 0;
    for (const v in m) if (m[v] > n) { n = m[v]; B = +v; }
    return { L, B, ok: L.length > 3 && n >= L.length * .3 };
  }
  function draw(e) {
    if (getComputedStyle(e).strokeDasharray !== 'none') return;     // 점선(예상치)은 그대로 둔다
    let n = 0;
    try { n = e.getTotalLength(); } catch (x) {}
    if (n > 20) e.animate([{ strokeDasharray: n + ' ' + n, strokeDashoffset: n }, { strokeDasharray: n + ' ' + n, strokeDashoffset: 0 }], { duration: 350, fill: 'backwards', easing: 'cubic-bezier(.3,.1,.3,1)' });
  }
  function enter(s) {
    const S = s.getBoundingClientRect();
    if (!ON || !S.width || !S.height) return;
    const P = parts(s), b = bars(s, S);
    if (P.length > 1400) return;
    const wide = P.filter(e => line(e) && e.getBoundingClientRect().width > S.width * .1);      // 재는 일을 먼저, 고치는 일은 나중에
    if (b.ok) b.L.forEach(r => {
      if (r.e.hasAttribute('transform')) return;
      r.e.style.transformBox = 'fill-box'; r.e.style.transformOrigin = '50% ' + (b.B - r.y) / r.h * 100 + '%';
      play(r.e, [{ transform: 'scaleY(0)' }, { transform: 'none' }], { duration: 240, delay: r.x / S.width * 110, fill: 'backwards', easing: E });
    });
    wide.forEach(draw);
    watch();
  }
  const io = new IntersectionObserver(L => L.forEach(x => {
    if (!x.isIntersecting) return;
    io.unobserve(x.target);
    let n = x.target;
    while (n.parentNode && n.parentNode !== fin) n = n.parentNode;
    delete n.esNew;
    if (big(x.target)) enter(x.target);
  }), { threshold: .01 });
  new MutationObserver(M => {
    if (ON) M.forEach(m => m.addedNodes.forEach(n => { if (n.esNew && n.querySelectorAll) (n.matches('svg') ? [n] : n.querySelectorAll('svg')).forEach(s => io.observe(s)); }));
  }).observe(fin, { childList: true });                             // esNew 는 mdStep 이 단다 — 주가가 와서 갈아 끼운 차트는 다시 움직이지 않는다

  /* ── 기간을 끌거나 단추를 누르면: 같은 분기끼리 짝을 지어 옛 자리에서 새 자리로 이어진다(0.38초) ── */
  const DAY = /^(?:[1-4]Q|[12]H)\d{2}E?$|^\d{2,4}년 ?\d{1,2}월$/;
  const at = s => { const o = []; for (let e = s; e && e !== document.body; e = e.parentElement) o.push([].indexOf.call(e.parentElement ? e.parentElement.children : [], e)); return o.join('.'); };
  function shot(s) {
    const S = s.getBoundingClientRect(), l = new Map();
    s.querySelectorAll('text').forEach(t => { const x = t.textContent.trim(); if (DAY.test(x) && !l.has(x)) { const r = t.getBoundingClientRect(); l.set(x, r.left + r.width / 2 - S.left); } });
    return { s, b: bars(s, S), l, d: [...s.querySelectorAll('path,polyline')].slice(0, 60).map(e => e.getAttribute('d') || e.getAttribute('points')).join('|') };
  }
  function morph(s, o) {
    const n = shot(s), S = s.getBoundingClientRect(), c = [...n.l.keys()].filter(k => o.l.has(k)), T = { duration: 380, easing: E };
    let M = null;
    if (c.length > 1) {
      const p = c[0], q = c[c.length - 1], a = (o.l.get(q) - o.l.get(p)) / (n.l.get(q) - n.l.get(p));
      if (a > 0 && isFinite(a)) M = x => o.l.get(p) + (x - n.l.get(p)) * a;
    }
    if (!M) return enter(s);
    const moved = Math.abs(M(0)) > 2 || Math.abs(M(S.width) - S.width) > 2, mine = new Set(), nth = {}, todo = [];
    if (n.b.ok) n.b.L.forEach(r => {
      mine.add(r.e);
      if (r.e.hasAttribute('transform')) return;
      const cx = r.x + r.w / 2, g = Math.round(cx), z = nth[g] = (nth[g] ?? -1) + 1;
      const near = o.b.L.filter(v => Math.abs(v.x + v.w / 2 - M(cx)) < Math.max(3, v.w * .45)), same = near.filter(v => v.f === r.f);
      const q = (same[z] ? same : near.filter(v => Math.min(Math.abs(v.y - o.b.B), Math.abs(v.y + v.h - o.b.B)) < 2).sort((a, b) => a.h - b.h))[z];
      const x = M(r.x), w = M(r.x + r.w) - x, y = q ? q.y : r.y, h = q ? q.h : r.h;
      let k = 1;
      try { k = r.w / r.e.getBBox().width || 1; } catch (e) {}
      if (Math.abs(x - r.x) + Math.abs(y - r.y) + Math.abs(w - r.w) + Math.abs(h - r.h) < 1) return;
      todo.push(() => {
        r.e.style.transformBox = 'fill-box'; r.e.style.transformOrigin = '0 0';
        play(r.e, [{ transform: `translate(${(x - r.x) / k}px,${(y - r.y) / k}px) scale(${w / r.w},${h / r.h})` }, { transform: 'none' }], T);
      });
    });
    if (!moved) {
      if (o.d !== n.d) parts(s).forEach(e => { if (line(e) && e.getBoundingClientRect().width > S.width * .1) todo.push(() => draw(e)); });
    } else {
      const X = [...n.l.values()], lo = Math.min(...X) - 12, hi = Math.max(...X) + 12, m = s.getScreenCTM(), k = m ? m.a : 1;
      parts(s).forEach(e => {
        if (mine.has(e) || e.tagName === 'rect') return;
        const r = e.getBoundingClientRect(), x = r.left - S.left, cx = x + r.width / 2;
        if (cx < lo || cx > hi) return;                              // 눈금 숫자·선 이름은 제자리
        if (e.tagName === 'text' || e.tagName === 'circle' || r.width < S.width * .04) {
          todo.push(() => e.animate([{ translate: (M(cx) - cx) / k + 'px 0px' }, { translate: '0px 0px' }], T));
          return;
        }
        let B;
        try { B = e.getBBox(); } catch (_) { return; }
        if (e.hasAttribute('transform') || !B.width) return;
        const z = r.width / B.width, x1 = M(x), w1 = M(x + r.width) - x1;
        todo.push(() => {
          e.style.transformBox = 'fill-box'; e.style.transformOrigin = '0 0'; e.style.vectorEffect = 'non-scaling-stroke';
          play(e, [{ transform: `translate(${(x1 - x) / z}px,0) scaleX(${w1 / r.width})` }, { transform: 'none' }], T);
        });
      });
    }
    todo.forEach(f => f());
    watch();
  }
  let shots = new Map(), later = 0;
  const pool = () => [...(back.hidden ? document.querySelectorAll('#cmpOut svg') : fin.querySelectorAll('svg'))];
  addEventListener('pointerdown', e => {
    shots = new Map(); clearTimeout(later);
    if (!ON || !e.target.closest || !e.target.closest('.axhit,button,.finlegend,.lg,[data-sid]')) return;
    for (const s of pool()) {
      if (shots.size > 5) break;
      const r = s.getBoundingClientRect();
      if (r.bottom > 0 && r.top < innerHeight && big(s) && s.querySelectorAll('*').length < 1400) shots.set(at(s), shot(s));
    }
  }, true);
  /* 새로 그려진 차트(요소가 바뀐 것)만 잇는다 — 안 바뀐 것은 재지도 않는다 */
  function chase() {
    clearTimeout(later);
    const H = shots;
    let t = 0;
    (function go() {
      if (H !== shots || !H.size) return;
      const P = new Map(pool().map(s => [at(s), s]));
      for (const [k, o] of H) { const s = P.get(k); if (s && s !== o.s) { H.delete(k); if (big(s)) try { morph(s, o); } catch (_) {} } }
      if (H.size && t++ < 6) later = setTimeout(go, t < 3 ? 16 : 90);
    })();
  }
  for (const n of ['pointerup', 'click', 'dblclick']) addEventListener(n, () => { if (ON && shots.size) setTimeout(chase, 0); }, true);

  /* ── 미리보기 카드: 마우스는 올리고 0.3초, 폰은 꾹 누르기 ── */
  const card = document.createElement('div');
  card.id = 'pkCard'; document.body.append(card);
  let tm = 0, cur = null, held = 0;
  const SEL = '.chip[data-key],.fdcard[data-key],.grow[data-key]', hide = () => { clearTimeout(tm); cur = null; card.classList.remove('on'); };
  const num = x => Math.abs(x) >= 10 ? Math.round(x).toLocaleString() : (Math.round(x * 10) / 10).toString(), pct = x => x == null || !isFinite(x) ? '–' : Math.round(x * 100) + '%';
  function show(a) {
    const k = a.dataset.key;
    if (!D_FULL || !back.hidden) return;
    coNeed(k).then(() => {
      const f = D.fin && D.fin[k], r = rowOfKey(k);
      if (cur !== a || !f || !f.points || !r || !back.hidden) return;
      const A = f.points.filter(p => p[1] != null), P = A.slice(-8);
      if (P.length < 2) return;
      const p = P[P.length - 1], lab = String(p[0]), ago = lab.replace(/\d\d(?=E?$)/, y => String(+y - 1).padStart(2, '0')), o = ago !== lab && A.find(q => q[0] === ago);
      const U = f.cur === 'JPY' ? [1e9, 'bil JPY'] : [1e6, 'mil ' + (f.cur || 'USD')], top = Math.max(...P.map(x => x[1]));
      card.innerHTML = '<h4>' + esc(r[2]) + '</h4><dl><div><dt>' + esc(lab) + ' 매출</dt><dd>' + num(p[1] / U[0]) + '<small>' + esc(U[1]) + '</small></dd></div><div><dt>YoY</dt><dd>' +
        pct(o && o[1] > 0 ? p[1] / o[1] - 1 : null) + '</dd></div><div><dt>OPM</dt><dd>' + pc2(p) + '</dd></div></dl><ul>' +
        P.map((x, i) => '<li><i style="height:' + Math.max(2, x[1] / top * 76) + 'px;animation-delay:' + i * 18 + 'ms"' + (i === P.length - 1 ? ' class="l"' : '') + '></i><span>' + esc(String(x[0])) + '</span></li>').join('') + '</ul>';
      const vv = visualViewport, z = PH && vv ? Math.max(1, vv.width / Math.min(screen.width, screen.height)) : 1;
      card.style.zoom = z;
      if (z > 1) { card.style.left = (vv.offsetLeft / z + 12) + 'px'; card.style.top = ((vv.offsetTop + vv.height) / z - card.offsetHeight - 24) + 'px'; }
      else {
        const q = a.getBoundingClientRect(), h = card.offsetHeight, w = card.offsetWidth;
        let x = q.right + 10;
        if (x + w > innerWidth - 8) x = q.left - w - 10;
        if (x < 8) x = Math.max(8, (innerWidth - w) / 2);
        card.style.left = x + 'px';
        card.style.top = Math.max(8, Math.min(q.top - 20, innerHeight - h - 8)) + 'px';
      }
      card.classList.add('on');
    }).catch(() => {});
  }
  const pc2 = p => pct(p[2] != null && p[1] ? p[2] / p[1] : null);
  document.addEventListener('pointerover', e => {
    if (e.pointerType !== 'mouse') return;
    const a = e.target.closest(SEL);
    if (a === cur) return;
    hide();
    if (a) { cur = a; tm = setTimeout(show, 300, a); }
  });
  document.addEventListener('pointerdown', e => {
    held = 0; hide();
    const a = e.pointerType !== 'mouse' && e.target.closest(SEL);
    if (a) { cur = a; tm = setTimeout(() => { held = 1; show(a); }, 420); }
  });
  for (const n of ['pointerup', 'pointercancel']) document.addEventListener(n, e => { if (e.pointerType !== 'mouse') hide(); });
  document.addEventListener('contextmenu', e => { if (held) e.preventDefault(); });
  addEventListener('click', e => { if (held) { held = 0; e.preventDefault(); e.stopImmediatePropagation(); } hide(); }, true);
  addEventListener('scroll', hide, { passive: true, capture: true });

  const st = document.createElement('style');
  st.textContent = `.mdback.mdout { display:flex; pointer-events:none; }
@media (hover:hover) { .chip[data-key]:hover, .fdcard[data-key]:hover { box-shadow:inset 3px 0 var(--a3); } }
#pkCard { position:fixed; z-index:45; left:0; top:0; width:344px; box-sizing:border-box; padding:14px 18px 12px; background:#1b232c; border:1px solid #43525f; box-shadow:0 18px 50px #000b; color:#fff;
  letter-spacing:-.02em; opacity:0; visibility:hidden; transform:translateY(8px); pointer-events:none; transition:opacity .14s, transform .24s ${E}, visibility 0s .14s; }
#pkCard.on { opacity:1; visibility:visible; transform:none; transition:opacity .14s, transform .24s ${E}; }
#pkCard h4 { margin:0 0 8px; font-size:21px; font-weight:800; line-height:1.3; }
#pkCard dl { display:flex; gap:20px; margin:0 0 10px; } #pkCard dt { font-size:15px; font-weight:600; color:#c3ced7; } #pkCard dd { margin:0; font-size:23px; font-weight:800; white-space:nowrap; } #pkCard dd small { margin-left:4px; font-size:14px; font-weight:600; }
#pkCard ul { display:flex; gap:5px; margin:0; padding:0; list-style:none; } #pkCard li { flex:1; display:flex; flex-direction:column; justify-content:flex-end; height:98px; text-align:center; }
#pkCard li i { display:block; background:#5B9BD5; transform-origin:50% 100%; animation:pkUp .3s ${E} backwards; } #pkCard li i.l { background:#FFCB05; } #pkCard li span { margin-top:4px; font-size:13px; font-weight:700; }
@keyframes pkUp { from { transform:scaleY(0); } }
@media (prefers-reduced-motion:reduce) { #pkCard, #pkCard li i { transition:none; animation:none; } }`;
  document.head.append(st);
  window.esMotion = () => ({ on: ON, slow });                       // 점검용
})();
