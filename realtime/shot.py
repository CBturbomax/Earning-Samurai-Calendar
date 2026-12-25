"""텔레그램 그림을 **사이트 화면 그대로** 찍는다 — 회원님(10/29): "어닝사무라이 형식을 그대로 베껴서."

matplotlib 으로 비슷하게 그리면 늘 어딘가 다르다. 그래서 사이트(index.html)를 머리 없는
크로미움에 한 번 띄워 두고, 사이트의 함수(fcstTable · finChart · segChart)를 그대로 불러
만든 조각을 찍는다. 새 분기는 사이트가 실시간 서버에서 받을 때 쓰는 rtApply 로 얹는다.
사이트에 없는 가이던스 변천 그림만 여기서 같은 class(fb·fx·vn…)로 그린다.

플레이라이트는 한 스레드에서만 다뤄야 해서 일꾼 스레드 하나가 줄을 받아 처리한다.
"""
import json
import os
import queue
import re
from collections.abc import Mapping
import threading
import traceback

JOBS = queue.Queue()

GUIDE_JS = r"""
// 사이트(build.py)에 같은 함수가 있다 — 옛 빌드를 띄웠을 때만 이것을 쓴다.
if (!window.tgGuide) window.tgGuide = function (gh, title, mkt) {
  const ST = ['최초', '1Q', '2Q', '3Q'];
  const fys = Object.keys(gh).sort().slice(-5);
  let last = null;
  fys.forEach(f => ST.forEach(s => { if (gh[f][s]) last = f + s; }));
  const one = (k, name) => {
    const cols = [];
    fys.forEach((f, gi) => {
      let st = ST;
      if (gi === fys.length - 1 && !gh[f]['실제']) {
        const got = ST.filter(s => gh[f][s]);
        if (got.length) st = ST.slice(0, ST.indexOf(got[got.length - 1]) + 1);
      }
      st.concat(gh[f]['실제'] ? ['실제'] : []).forEach(s => cols.push({ f, s, v: gh[f][s] ? gh[f][s][k] : null }));
      cols.push(null);
    });
    cols.pop();
    const raw = cols.filter(c => c && c.v != null).map(c => c.v);
    if (cols.filter(c => c && c.v != null && c.s !== '실제').length < 2) return '';   // 실제만 있는 칸은 안 그린다
    // 일본은 억엔 그대로(회원님이 본 모양), 미국은 사이트 차트와 같은 눈금(bil USD…), EPS 는 달러 그대로.
    const U = k === 2 && mkt === 'us' ? { div: 1, ko: 'USD/주' }
            : mkt === 'jp' ? { div: 1e8, ko: '억엔' } : unitFor(Math.max(...raw.map(Math.abs)), 'USD');
    const vals = raw.map(v => v / U.div);
    const mx = niceMax(Math.max(...vals, 1));
    const W = Math.max(880, cols.length * 58), L = 66, R = 20, B = 56, T = 30, H = 300, BASE = H - B;
    const step = (W - L - R) / cols.length;
    const cx = i => L + step * i + step / 2, y = v => BASE - (BASE - T) * v / mx;
    let s = [0, mx / 2, mx].map(v => '<line class="fz" x1="' + L + '" y1="' + y(v).toFixed(1) + '" x2="' + (W - R) +
      '" y2="' + y(v).toFixed(1) + '"/><text class="fx" x="' + (L - 8) + '" y="' + (y(v) + 4).toFixed(1) +
      '" text-anchor="end">' + fmtN(v) + '</text>').join('');
    const groups = {};
    cols.forEach((c, i) => {
      if (!c) return;
      (groups[c.f] = groups[c.f] || []).push(i);
      // 위 줄: 그 예상을 낸 결산단신이 다룬 **실제 분기**(달력, 예 3Q26). 아래 줄: 그 회사 회계연도 기준(예 FY2Q27).
      // 회원님(10/30): "회계연도 말고 실제 분기로, 그 밑에 FY2Q27 처럼."
      const fy = +c.f.slice(0, 4), fm = +c.f.slice(5, 7);
      const back = { '최초': 12, '1Q': 9, '2Q': 6, '3Q': 3, '실제': 0 }[c.s];
      let em = fm - back, ey = fy;
      while (em <= 0) { em += 12; ey -= 1; }
      const cal = Math.ceil(em / 3) + 'Q' + String(ey % 100).padStart(2, '0');
      const fyl = c.s === '최초' ? 'FY' + String(fy % 100).padStart(2, '0') + ' 최초'
                : c.s === '실제' ? 'FY' + String(fy % 100).padStart(2, '0') + ' 실제'
                : 'FY' + c.s + String(fy % 100).padStart(2, '0');
      const lab = '<text class="fx" x="' + cx(i).toFixed(1) + '" y="' + (BASE + 16) + '" text-anchor="middle"' +
        ((c.f + c.s) === last ? ' style="fill:#fff;font-weight:800"' : '') + '>' + cal + '</text>' +
        '<text class="fx" x="' + cx(i).toFixed(1) + '" y="' + (BASE + 31) + '" text-anchor="middle" style="font-size:10px;opacity:.75">' + fyl + '</text>';
      if (c.v == null) { s += lab; return; }
      const v = c.v / U.div, now = (c.f + c.s) === last;
      const fill = c.s === '실제' ? '#d7dde3' : now ? '#FFCB05' : '#5B9BD5';
      s += '<rect x="' + (cx(i) - step * 0.36).toFixed(1) + '" y="' + y(v).toFixed(1) + '" width="' + (step * 0.72).toFixed(1) +
        '" height="' + Math.max(BASE - y(v), 1).toFixed(1) + '" style="fill:' + fill + '"/>' +
        '<text class="vn rev" x="' + cx(i).toFixed(1) + '" y="' + (y(v) - 6).toFixed(1) + '" text-anchor="middle" style="font-size:11px' +
        (now ? ';fill:#FFCB05;font-weight:800' : '') + '">' + fmtN(v) + '</text>' + lab;
    });
    // 회계연도 묶음 사이는 빈 칸으로만 가른다 — 막대마다 FY 표기가 붙어 있다.
    return '<div class="finhead sub">' + name + ' <span class="dim">(단위: ' + U.ko + ' · 회사 연간 전망)</span></div>' +
      '<div class="finbox"><svg viewBox="0 0 ' + W + ' ' + H + '" class="finsvg">' + s + '</svg></div>';
  };
  const a = one(0, '매출 가이던스'), b = one(1, '영업이익 가이던스');
  const c = mkt === 'us' ? one(2, 'EPS 가이던스') : b ? '' : one(2, '순이익 가이던스');
  if (!a && !b && !c) return '';
  return '<div class="finwrap"><div class="finhead">' + title + ' 가이던스 변천' +
    '<span class="dim"><b style="color:#5B9BD5">■</b> 가이던스 <b style="color:#d7dde3">■</b> 실제 <b style="color:#FFCB05">■</b> 최신</span></div>' +
    a + b + c + '</div>';
};
window.tgBuild = function (ev, gh) {
  const m = ev.mkt, code = ev.code, key = m + ':' + code;
  if (ev.finAll) D.fin[key] = ev.finAll;            // 사이트에 이력이 없던 회사 — 서버가 즉석에서 받은 것
  try { rtApply(ev); } catch (e) {}
  const f = D.fin[key], sg = D.seg[key];
  const title = '<span style="color:#9cc6ee">[' + code + ']</span> ' + (ev.name || code);
  const out = [];
  // 상세창을 한 번 만들어 본다 — 그림들이 같이 쓰는 분기 칸(SEG_AXIS)과 GPM 선(GPM_AT)을 finBlock 이 정한다.
  // 이걸 안 거치던 때는 사이트에 있는 GPM 선이 텔레그램 그림에만 없었다(회원님 12/25 "바뀐 디자인을 반영 못 하는 것 같다").
  try { finBlock(m, code); GPM_AT = finGpm(key, f); } catch (e) { console.error('tgBuild finBlock', e); }
  const cur0 = (f && f.cur) || ({ jp: 'JPY', hk: 'HKD' })[m] || 'USD';
  const named = h => h.replace(/(<div class="finhead[^"]*">)/, '$1' + title + ' ');
  // 사업부별 이익 · 이익률 — 사이트 sopChart 그대로(회원님 12/25 "사업부별 마진도 쏴주는 걸로")
  const sopPart = () => typeof sopChart === 'function' ? sopChart(key, cur0, f && f.freq) : '';
  // 이번 분기 칸이 아직 없으면 앨범에는 안 싣는다 — 생기면 서버(late_check)가 답장으로 보낸다. 이익을 반기에만 내는 곳은 2Q = 1H, 4Q = 2H.
  const sopNow = () => {
    const l = ev.point && ev.point[0], q = /^([24])Q(\d\d)$/.exec(l || ''), h = q && q[1] / 2 + 'H' + q[2];
    return !l || (((D.sop || {})[key] || {}).pts || []).some(p => (p[0] === l || p[0] === h) && p.slice(1).some(v => v != null));
  };
  let t = '';
  try { t = fcstTable(m, code); } catch (e) {}
  if (t) out.push('<div class="finhead">' + title + ' 연간 실적 · 컨센서스</div>' + t);
  if (f && (f.points || []).length >= 2 && (f.freq === 'Q' || f.freq === 'H'))
    out.push(finChart(f).replace(/(<div class="finhead[^"]*">)/, '$1' + title + ' '));
  // 주가 2년(회원님 11/03: "사이트 주가 그래프 그대로, 2년치") — 서버가 넘겨준 /api/px 자료로 사이트 pxRender 를 그대로 부른다
  if (ev.px && (ev.px.pts || []).length > 20 && typeof pxRender === 'function') {
    try {
      PX[key] = { pts: ev.px.pts, ev: ev.px.ev || [], cur: ev.px.cur || '', range: '2년', sel: null };
      const p = (pxRender(key) || '')                         // 텔레그램에선 안 눌리는 기간 버튼·'끌어서' 안내는 뺀다
        .replace(/<span class="pxbtns">[\s\S]*?<\/span><\/div>/, '</div>')
        .replace(/<span class="src">끌어서 구간 수익률<\/span>/, '');
      if (p) out.push('<div class="finhead">' + title + ' 주가 <span class="dim">(2년)</span></div>' + p);
    } catch (e) {}
  }
  if (gh) { const g = tgGuide(gh, title, m, key); if (g) out.push(g); }
  if (sg) {
    const MC = { jp: 'JPY', hk: 'HKD' };
    const s = segChart(sg, (f && f.cur) || MC[m] || 'USD');
    if (s) out.push(s.replace(/(<div class="finhead[^"]*">)/, '$1' + title + ' '));
  }
  if (!ev.onlySeg && sopNow()) { const s = sopPart(); if (s) out.push(named(s)); }
  // 월차를 내는 일본 회사 — 사이트 월매출 그림(mnChart) 그대로. 방금 읽은 달(ev.mon.rows)을 얹는다.
  const monPart = () => {
    if (m !== 'jp' || typeof mnChart !== 'function') return '';
    const num = (D.monthlyNum || {})[code] || {};
    const rows = ((ev.mon && ev.mon.rows) || []);
    if (!rows.length && !(num.historyVerified && (num.m || []).length)) return '';
    const by = {};
    (num.historyVerified ? (num.m || []) : []).forEach(r => { by[r[0]] = r; });
    rows.forEach(r => { by[r[0]] = r; });
    const mm = Object.keys(by).sort().map(k => by[k]);
    const base = (ev.mon && ev.mon.base) || num.historyBase || num.base || '';
    return '<div class="finhead">' + title + ' 월 매출 <span class="dim">(月次' + (base ? ' · ' + base : '') +
      ' · 막대 위 숫자 = YoY)</span></div><div class="mndetail"><div class="mnmodalchart">' + mnChart(mm) + '</div></div>';
  };
  if (!ev.onlySeg) { const mp = monPart(); if (mp) out.push(mp); }
  if (ev.onlySeg === 'mon') {
    out.length = 0;
    const mp = monPart(); if (mp) out.push(mp);
  } else if (ev.onlySeg === 'segchart') {                  // 답장용 — 이번 분기를 얹은 사업부 그림만
    out.length = 0;
    if (D.seg[key]) {
      const s2 = segChart(D.seg[key], (f && f.cur) || ({ jp: 'JPY', hk: 'HKD' })[m] || 'USD');
      if (s2) out.push(s2.replace(/(<div class="finhead[^"]*">)/, '$1' + title + ' '));
    }
  } else if (ev.onlySeg === 'sopchart') {                  // 뒤늦게 확인된 사업부별 이익 — 그 장표만
    out.length = 0;
    const s2 = sopPart(); if (s2) out.push(named(s2));
  } else if (ev.onlySeg === 'geochart' || ev.onlySeg === 'ordchart') {   // 뒤늦게 확인된 지역별·수주 — 그 장표만 보강으로
    out.length = 0;
    const src = ev.onlySeg === 'geochart' ? D.geo : D.ord;
    if (src && src[key]) {
      const s2 = segChart(src[key], (f && f.cur) || ({ jp: 'JPY', hk: 'HKD' })[m] || 'USD');
      if (s2) out.push(s2.replace(/(<div class="finhead[^"]*">)/, '$1' + title + ' '));
    }
  } else if (ev.onlySeg === 'guide') {                     // 답장용 — 가이던스 변천만(미국: 보도자료를 읽은 뒤라 앨범보다 늦다)
    out.length = 0;
    if (gh) { const g = tgGuide(gh, title, m, key); if (g) out.push(g); }
  } else if (ev.onlySeg) {                          // 답장용 — 원문 AI 판독 표
    out.length = 0;
    const B = ev.brief || {}, parts = [];
    if (/fin/.test(ev.onlySeg) && B.fin) {
      const F = B.fin, pc = (a, b) => (a == null || !b) ? null : (a / b - 1) * 100;
      const row = (n, v) => !v || v[0] == null ? '' : '<tr><th>' + n + '</th><td>' + (+v[0]).toLocaleString() +
        '</td><td>' + (v[1] == null ? '—' : (+v[1]).toLocaleString()) + '</td><td class="' +
        ((pc(v[0], v[1]) || 0) > 0 ? 'up' : (pc(v[0], v[1]) || 0) < 0 ? 'dn' : '') + '">' +
        (pc(v[0], v[1]) == null ? '—' : (pc(v[0], v[1]) > 0 ? '+' : '') + pc(v[0], v[1]).toFixed(1) + '%') + '</td></tr>';
      parts.push('<div class="finhead">' + title + ' 이번 실적' + (F.period ? ' · ' + esc(F.period) : '') + '</div>' +
        '<div class="rtseg"><table><thead><tr><th style="text-align:left">' + esc(F.unit || '') + '</th><th>이번</th><th>전년 같은 기간</th><th>전년비</th></tr></thead><tbody>' +
        row('매출', F.rev) + row('영업이익', F.op) + row('순이익', F.ni) +
        '</tbody></table><div class="rtnote">회사 공시 원문의 손익 표를 AI 가 읽은 값 · ' + esc(ev.src || '') + '</div></div>');
    }
    if (/seg/.test(ev.onlySeg)) {
      try {
        const r = rtSegBlock(key);
        if (r) parts.push('<div class="finhead" style="margin-top:18px">' + title + ' 이번 발표 사업부별 매출</div>' + r);
      } catch (e) {}
    }
    if (parts.length) out.push(parts.join(''));
  }
  let host = document.getElementById('tgshot');
  if (!host) {
    host = document.createElement('div');
    host.id = 'tgshot';
    host.className = 'md';                                // 상세창 틀 — 사이트 디자인 규칙이 '.md …' 로 상세창 안에만 걸려 있다(각진 표·표 색, 회원님 12/25 "옛날 디자인으로 준다")
    host.style.cssText = 'position:absolute;left:0;top:0;width:986px;z-index:99999;background:#0f1419;' +
      'margin:0;padding:0;border:0;max-width:none;max-height:none;overflow:visible;box-shadow:none;transform:none;animation:none;';   // 창 자체의 테두리·여백·스크롤은 뺀다
    document.body.appendChild(host);
  }
  host.innerHTML = out.map((h, i) => '<div class="tgpart" style="padding:22px 26px 14px;background:#0f1419' +
    (/class="(fcbox|rtseg)"/.test(h) ? ';width:fit-content' : '') + '">' + h + '</div>').join('');
  return out.length;
};
"""


_MKT = re.compile(r"^(us|jp|hk|kr|eu):")
PAYLOAD_TAG = '<script id="payload" type="application/json">'


def split_html(t):
    """index.html -> (앞, 뒤). 가운데 payload(약 32MB)는 버리고 화면 틀(약 400KB)만 둔다."""
    i = t.index(PAYLOAD_TAG)
    i = t.index(">", i) + 1
    return t[:i], t[t.index("</script>", i):]


def slim(D, key):
    """그 회사 하나만 남긴 payload. 회사별 묶음(fin·seg·ann·geo…)은 그 회사 칸만, 캘린더 줄도 그 회사 것만.
    사이트 전체(36MB)를 띄운 탭은 메모리 750MB · 띄우기 6초였다(11/27) — 그림 한 장 찍는 데 3천 곳을 다 띄울 까닭이 없다."""
    code = key.split(":", 1)[1]
    out = {}
    for k, v in D.items():
        if k == "rows":
            out[k] = [r for r in v if f"{r[9]}:{r[1]}" == key]
        elif k == "monthlyNum" and isinstance(v, dict):
            out[k] = {c: x for c, x in v.items() if c == code}
        elif isinstance(v, Mapping) and not isinstance(v, dict) or \
                isinstance(v, dict) and len(v) > 50 and all(_MKT.match(str(x)) for x in list(v)[:50]):
            out[k] = {key: v[key]} if key in v else {}             # 조각(pack.Packed)이든 dict 든 그 회사 칸만
        else:
            out[k] = v
    return out


def page_html(parts, D, key):
    head, tail = parts
    return head + json.dumps(slim(D, key), ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/") + tail


LAST_ERR = [""]                 # 마지막 실패 까닭 — app 이 로그에 같이 적는다(예전엔 stderr 로만 가서 /api/log 에 안 보였다)


def _shoot(pw, get_src, ev, gh):
    """알림 하나 — 브라우저를 띄워 그 회사만 담은 작은 페이지를 찍고 바로 끈다."""
    parts, D = get_src()
    exe = os.environ.get("CHROMIUM_PATH") or None
    br = pw.chromium.launch(args=["--no-sandbox"], executable_path=exe)
    try:
        page = br.new_page(viewport={"width": 986, "height": 1200}, device_scale_factor=2)
        page.route("**/*railway.app/**", lambda r: r.abort())             # 사이트가 열리며 실시간 서버에 다시 붙지 않게
        page.set_content(page_html(parts, D, f"{ev.get('mkt')}:{ev.get('code')}"), wait_until="domcontentloaded", timeout=60000)
        page.add_script_tag(content=GUIDE_JS)
        page.wait_for_timeout(800)
        n = page.evaluate("([ev, gh]) => tgBuild(ev, gh)", [ev, gh])
        # scroll-padding: 사이트 맨 위 줄(12/24)이 이 값을 주면서, 높이 1,088~1,200px 인 그림은 112px 아래로 밀려 찍혀 밑이 잘렸다.
        page.add_style_tag(content="html{scroll-padding:0!important}.finbox{overflow:visible!important}.finsvg{min-width:0!important;width:100%!important}")
        return [el.screenshot(type="png") for el in page.query_selector_all("#tgshot .tgpart")][:n]
    finally:
        try:
            br.close()
        except Exception:                                                # noqa: BLE001
            pass


def _worker(get_src):
    """알림마다 **브라우저를 띄워 그 회사만 담은 작은 페이지**(약 560KB)를 찍고 끈다.
    예전엔 사이트 전체(36MB)를 띄운 브라우저를 늘 켜 두어 750MB(11/28 실측: 작은 페이지 1초, 그림은 같다), 그 뒤에도
    빈 브라우저가 늘 360MB 를 잡았다. 알림은 하루 수십 건이라 그때만 띄운다(띄우는 데 1초 안팎).
    알림이 몰려 줄을 서면 브라우저를 그대로 이어 쓰지 않고 하나씩 — 단순하게."""
    import time
    from playwright.sync_api import sync_playwright
    while True:
        job = JOBS.get()
        if job is None:
            return
        ev, gh, box, done = job
        if ev is None:                                                   # 예전 '미리 띄우기' — 할 일 없음
            done.set()
            continue
        try:
            with sync_playwright() as pw:
                box["pngs"] = _shoot(pw, get_src, ev, gh)
            # 크로미움 실행 파일(수백 MB)이 페이지 캐시에 남지 않게 — Railway 가 메모리로 센다(11/30, brief.drop_bin_cache 와 같은 까닭)
            try:
                import brief
                import playwright as _pw                         # 조종 프로그램(driver/node 63MB)도 — 12/02 file 캐시 1등
                dirs = (os.path.expanduser("~/.cache/ms-playwright"), os.path.join(os.path.dirname(_pw.__file__), "driver"))
                threading.Thread(target=brief.drop_bin_cache, args=(dirs,), daemon=True).start()
            except Exception:                                            # noqa: BLE001
                pass
        except Exception:                                                # noqa: BLE001
            LAST_ERR[0] = traceback.format_exc(limit=2)[-400:]
            traceback.print_exc(limit=3)
            time.sleep(1)
        finally:
            done.set()


def start(get_src):
    """get_src() -> ((앞, 뒤), payload dict) — split_html 의 화면 틀과 사이트 payload."""
    threading.Thread(target=_worker, args=(get_src,), daemon=True, name="shot").start()


def reload():
    """사이트가 새로 빌드됐다 — 알림마다 새로 띄우므로 할 일이 없다(부르는 쪽 호환용)."""


def render(ev, gh=None, timeout=60):
    """-> [png, …] 또는 None(실패 — 부른 쪽이 matplotlib 으로 대신 그린다)."""
    box, done = {}, threading.Event()
    JOBS.put((ev, gh, box, done))
    done.wait(timeout)
    return box.get("pngs")
