#!/usr/bin/env python3
"""어닝사무라이 실적 차트(finChart)를 그대로 뽑는다 — 1분 브리프용.

    python3 es_chart.py AVGO CIEN ADBE 6723 jp:2914 --out /tmp/es [--since 1Q23]

티커: 미국은 그대로(AVGO), 일본은 코드(6723 · 285A 또는 jp:6723), 홍콩은 hk:00700.
결과(--out 폴더, 기본 ./es_out):
  <시장_코드>.html  — 브리프 HTML 안에 그대로 붙이는 조각(<style> 포함, .es-fin 으로 감쌈)
  es_charts.html    — 모두 모은 미리보기 페이지
  es_charts.json    — {열쇠: {html, latest, nq}} (nq = [분기, 값, 출처] 또는 null)
  es_style.css      — 조각들이 쓰는 CSS(한 번만 넣고 싶을 때)
  <시장_코드>_card.html · _chart.html — 회사 카드(사업 한 줄·시총·연간 표)와 차트를 따로
  --no-card 로 카드를 빼고, --px ORCL=192.4 로 카드의 시총 기준 주가를 줄 수 있다.

그림은 사이트 index.html 안의 finChart 함수와 데이터(D.fin)를 그때그때 꺼내 node 로 돌린다.
그래서 사이트 그림과 늘 똑같다(가이던스 E칸 포함). 표준 라이브러리 + node 만 쓴다.

index.html 받는 곳(앞에서부터 되는 것): 환경변수 ES_HTML(파일 경로) → gh api(저장소 main)
→ GitHub Pages → raw.githubusercontent.com → 이 컴퓨터의 저장소 사본.
"""
import json, os, re, subprocess, sys, tempfile, time, urllib.request

REPO = "CBturbomax/Earning-Samurai-Calendar"
CACHE = os.path.join(tempfile.gettempdir(), "es_index.html")
CACHE_SEC = 3 * 3600
LOCAL = [os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "index.html"),
         "/home/user/earning-samurai-calendar/index.html",
         os.path.expanduser("~/earning-samurai-calendar/index.html")]


def _ok(b):
    return b and len(b) > 1_000_000 and b'"fin":{"' in b


def get_html():
    p = os.environ.get("ES_HTML")
    if p:
        return open(p, encoding="utf-8").read(), "ES_HTML " + p
    if os.path.exists(CACHE) and time.time() - os.path.getmtime(CACHE) < CACHE_SEC:
        return open(CACHE, encoding="utf-8").read(), "캐시 " + CACHE
    tries = []
    try:
        b = subprocess.run(["gh", "api", f"repos/{REPO}/contents/index.html",
                            "-H", "Accept: application/vnd.github.raw"],
                           capture_output=True, timeout=180).stdout
        if _ok(b):
            tries.append(("gh api main", b))
    except Exception:
        pass
    if not tries:
        for url in [f"https://raw.githubusercontent.com/{REPO}/main/index.html",
                    f"https://cbturbomax.github.io/Earning-Samurai-Calendar/index.html"]:
            try:
                b = urllib.request.urlopen(url, timeout=120).read()
                if _ok(b):
                    tries.append((url, b))
                    break
            except Exception:
                pass
    if tries:
        src, b = tries[0]
        with open(CACHE, "wb") as f:
            f.write(b)
        return b.decode("utf-8"), src
    for p in LOCAL:
        if os.path.exists(p):
            return open(p, encoding="utf-8").read(), "저장소 사본 " + p
    sys.exit("어닝사무라이 index.html 을 못 받았다(gh·Pages·raw·로컬 모두 실패). ES_HTML=파일경로 로 넘겨 줄 것.")


def grab_js(s, name):
    """index.html 스크립트에서 최상위 function/const/let 하나를 통째로 꺼낸다."""
    for kind, pat in (("f", r"\n\s*(?:async\s+)?function\s+" + name + r"\s*\("),
                      ("v", r"\n\s*(?:const|let|var)\s+" + name + r"\s*=")):
        m = re.search(pat, s)
        if m:
            break
    else:
        return None
    j = m.start() + 1
    i = s.find("{", m.end()) if kind == "f" else j
    d, q, prev = 0, None, "="
    while i < len(s):
        c = s[i]
        if q:                                   # 문자열·정규식 안
            if c == "\\":
                i += 2
                continue
            if q == "/" and c == "[":            # 정규식 [..] 안의 / 는 끝이 아니다
                k = i + 1
                while k < len(s) and s[k] != "]":
                    k += 2 if s[k] == "\\" else 1
                i = k + 1
                continue
            if c == q:
                q, prev = None, "a"
            i += 1
            continue
        if c == "/" and s[i + 1:i + 2] == "/":    # 줄 주석
            i = s.find("\n", i)
            continue
        if c == "/" and s[i + 1:i + 2] == "*":    # 덩어리 주석
            i = s.find("*/", i) + 2
            continue
        if c in "'\"`":
            q = c
        elif c == "/" and prev in "(,=:[!&|?{};+-*%<>~^" :
            q = "/"
        elif c in "([{":
            d += 1
        elif c in ")]}":
            d -= 1
            if kind == "f" and d == 0:
                return s[j:i + 1]
        elif c == ";" and d == 0 and kind == "v":
            return s[j:i + 1]
        if not c.isspace():
            prev = c if not (c.isalnum() or c in "_$") else "a"
        i += 1
    return None


def get_css(s):
    st = s[:s.find("</style>")]
    root = re.search(r":root\s*\{([^}]*)\}", st)
    out = [".es-fin{" + (root.group(1).strip() if root else "") + "color:var(--fg,#fff)}"]
    for m in re.finditer(r"([^{}]+)\{([^{}]*)\}", st):
        sel = re.sub(r"/\*.*?\*/", "", m.group(1), flags=re.S).strip()
        if not re.match(r"^\.fin(wrap|head|note|box|svg|legend)\b", sel) or "endlab" in sel:
            continue
        sels = ", ".join(".es-fin " + x.strip() for x in sel.split(","))
        out.append(sels + "{" + m.group(2).strip() + "}")
    out.append(EXTRA_CSS)
    return "\n".join(out)


def key_of(t, fin):
    t = t.strip()
    if ":" in t:
        m, c = t.split(":", 1)
        m = m.lower()
        c = c.upper() if m != "hk" else c.zfill(5)
        return f"{m}:{c}"
    if re.fullmatch(r"\d{3}[0-9A-Z]", t.upper()) and f"jp:{t.upper()}" in fin:
        return f"jp:{t.upper()}"
    if re.fullmatch(r"\d{1,5}\.HK", t.upper()):
        return "hk:" + t.split(".")[0].zfill(5)
    u = t.upper()
    for k in (f"us:{u}", f"us:{u.replace('.', '-')}", f"us:{u.replace('-', '.')}"):
        if k in fin:
            return k
    return f"us:{u}"


# 반응형(회원님 12/15 — "어닝사무라이랑 다르고 반응형이 아니다"): 가로 스크롤 없이 폭에 맞추고,
# 마우스를 올리면 그 분기 막대·점이 노랗게 + 값 상자(매출·영업이익률·YoY 같이), 범례를 누르면 켜고 끄기,
# 차트 바로 아래 양쪽 손잡이로 기간 조절. 사용법 문구는 넣지 않는다.
EXTRA_CSS = """
.es-fin{position:relative}
.es-fin .finbox{overflow:hidden!important}
.es-fin .finsvg{width:100%!important;min-width:0!important;max-width:none!important;touch-action:pan-y}
.es-fin .finlegend .lg{cursor:pointer;user-select:none}
.es-fin.off-rev .lg.rev,.es-fin.off-opm .lg.opm,.es-fin.off-yoy .lg.yoy{opacity:.35;text-decoration:line-through}
.es-fin.off-rev .fb,.es-fin.off-rev .vn.rev,.es-fin.off-rev .rev-e{display:none}
.es-fin.off-opm .fl.opm,.es-fin.off-opm .dot.opm,.es-fin.off-opm .vn.opm,.es-fin.off-opm .opm-e,.es-fin.off-opm .fx.opm{display:none}
.es-fin.off-yoy .fl.yoy,.es-fin.off-yoy .dot.yoy,.es-fin.off-yoy .vn.yoy,.es-fin.off-yoy .yoy-e{display:none}
.es-fin .es-tip{position:absolute;z-index:5;pointer-events:none;background:#1b232c;border:1px solid #FFCB05;padding:8px 12px;font-size:16px;font-weight:700;line-height:1.5;white-space:nowrap;color:#fff}
.es-fin .es-tip b{color:#FFCB05}
.es-fin .es-rg{position:relative;height:34px;margin:10px 62px 4px}
.es-fin .es-rg .tr{position:absolute;left:0;right:0;top:15px;height:4px;background:#2a3540}
.es-fin .es-rg .sel{position:absolute;top:15px;height:4px;background:#FFCB05}
.es-fin .es-rg input{position:absolute;left:0;top:0;width:100%;height:34px;margin:0;background:none;pointer-events:none;-webkit-appearance:none;appearance:none}
.es-fin .es-rg input::-webkit-slider-thumb{-webkit-appearance:none;pointer-events:auto;width:18px;height:28px;background:#FFCB05;border:2px solid #0f1419;cursor:ew-resize}
.es-fin .es-rg input::-moz-range-thumb{pointer-events:auto;width:16px;height:26px;background:#FFCB05;border:2px solid #0f1419;border-radius:0;cursor:ew-resize}
.es-fin .es-rg input::-webkit-slider-runnable-track{background:none}
.es-fin .es-rg input::-moz-range-track{background:none}
.es-fin .es-rgl{display:flex;justify-content:space-between;margin:0 62px;font-size:15px;font-weight:800;color:#FFCB05}
@media (max-width:600px){
 .es-fin .finhead{font-size:20px}.es-fin .finhead .dim{font-size:15px}
 .es-fin .finlegend{font-size:16px;gap:12px}.es-fin .finlegend .src{font-size:12px}
 .es-fin .finsvg .vn{font-size:20px!important}
 .es-fin .finsvg .fx{font-size:24px!important}
 .es-fin .es-rg,.es-fin .es-rgl{margin-left:6px;margin-right:6px}
 .es-fin .es-tip{font-size:14px}
}
"""

RUNTIME = r"""
(function(){
if(window.__esInit)return;window.__esInit=1;
var NS='http://www.w3.org/2000/svg';
function qi(l){return cmpQi(String(l).replace(/E$/,''));}
function geo(svg){var a=svg.querySelector('rect.axhit');if(!a)return null;var labs=a.getAttribute('data-labs').split(',');
 var L=+a.getAttribute('x'),w=+a.getAttribute('width');return{a:a,labs:labs,L:L,st:w/labs.length};}
function colOf(g,x){return Math.round((x-g.L-g.st/2)/g.st);}
function mark(w){
 var svgs=w.querySelectorAll('svg.finsvg');
 svgs.forEach(function(svg,si){
  svg.querySelectorAll('rect').forEach(function(r){var st=r.getAttribute('style')||'';if(/dasharray:5 3/.test(st))r.classList.add('rev-e');});
  svg.querySelectorAll('text.vn').forEach(function(t){var f=t.getAttribute('style')||'';
   if(si===0&&!t.classList.contains('rev')&&!t.classList.contains('opm'))t.classList.add('opm-e');
   if(si===0&&t.classList.contains('rev')&&/FFCB05/.test(f))t.classList.add('rev-e');
   if(si>0&&/FFCB05/.test(f))t.classList.add('yoy-e');});
  svg.querySelectorAll('circle:not(.dot)').forEach(function(c){c.classList.add(si===0?'opm-e':'yoy-e');});
  svg.querySelectorAll('line').forEach(function(l){var st=l.getAttribute('style')||'';if(/FFCB05/.test(st))l.classList.add(si===0?'opm-e':'yoy-e');});
 });
}
function unhl(w){w.querySelectorAll('.es-hl').forEach(function(e){e.remove();});
 w.querySelectorAll('[data-esf]').forEach(function(e){e.style.fill=e.getAttribute('data-esf');e.removeAttribute('data-esf');});
 w.querySelectorAll('[data-esr]').forEach(function(e){e.setAttribute('r',e.getAttribute('data-esr'));e.removeAttribute('data-esr');});
 var t=w.querySelector('.es-tip');if(t)t.style.display='none';w.__hi=-1;}
function hl(w,i,ev){
 if(w.__hi===i)return posTip(w,ev);unhl(w);w.__hi=i;
 var rows=[],unit=(w.querySelector('.finhead .dim')||{}).textContent||'';unit=unit.replace(/[()]|단위:\s*/g,'');
 var lab='';
 w.querySelectorAll('svg.finsvg').forEach(function(svg,si){
  var g=geo(svg);if(!g||i<0||i>=g.labs.length)return;lab=g.labs[i];
  var vb=svg.viewBox.baseVal,band=document.createElementNS(NS,'rect');
  band.setAttribute('class','es-hl');band.setAttribute('x',(g.L+g.st*i).toFixed(1));band.setAttribute('y',0);
  band.setAttribute('width',g.st.toFixed(1));band.setAttribute('height',vb.height);band.setAttribute('style','fill:rgba(255,203,5,.13);pointer-events:none');
  svg.insertBefore(band,svg.firstChild);
  svg.querySelectorAll('rect.fb').forEach(function(r){var x=+r.getAttribute('x')+(+r.getAttribute('width'))/2;
   if(colOf(g,x)===i){r.setAttribute('data-esf',r.style.fill||'');r.style.fill='#FFCB05';}});
  svg.querySelectorAll('circle').forEach(function(c){if(colOf(g,+c.getAttribute('cx'))===i){c.setAttribute('data-esr',c.getAttribute('r'));c.setAttribute('r',7);
   c.setAttribute('data-esf',c.style.fill||'');c.style.fill='#FFCB05';}});
  svg.querySelectorAll('text.vn').forEach(function(t){if(colOf(g,+t.getAttribute('x'))!==i||getComputedStyle(t).display==='none')return;
   var v=t.textContent;if(si===0){if(t.classList.contains('rev'))rows.unshift(['매출',v+' '+unit]);else rows.push(['영업이익률',v]);}else rows.push(['매출 YoY',v]);});
 });
 var tip=w.querySelector('.es-tip');if(!tip){tip=document.createElement('div');tip.className='es-tip';w.appendChild(tip);}
 tip.innerHTML='<b>'+lab+'</b>'+rows.map(function(r){return '<br>'+r[0]+' '+r[1];}).join('');tip.style.display='block';posTip(w,ev);
}
function posTip(w,ev){var t=w.querySelector('.es-tip');if(!t)return;var b=w.getBoundingClientRect();
 var x=ev.clientX-b.left+16,y=ev.clientY-b.top+16;if(x+t.offsetWidth>b.width)x=ev.clientX-b.left-t.offsetWidth-16;if(x<0)x=0;
 t.style.left=x+'px';t.style.top=y+'px';}
function onMove(ev){var svg=ev.target.closest&&ev.target.closest('.es-fin svg.finsvg');var w=svg&&svg.closest('.es-fin');
 document.querySelectorAll('.es-fin').forEach(function(o){if(o!==w&&o.__hi>=0)unhl(o);});if(!w)return;
 var g=geo(svg);if(!g)return;var r=g.a.getBoundingClientRect();var i=Math.floor((ev.clientX-r.left)/r.width*g.labs.length);
 if(i<0||i>=g.labs.length){unhl(w);return;}hl(w,i,ev);}
document.addEventListener('pointermove',onMove,{passive:true});
document.addEventListener('pointerdown',onMove,{passive:true});
document.addEventListener('click',function(e){var lg=e.target.closest&&e.target.closest('.es-fin .finlegend .lg');if(!lg)return;
 var w=lg.closest('.es-fin');['rev','opm','yoy'].forEach(function(k){if(lg.classList.contains(k))w.classList.toggle('off-'+k);});});
function draw(w){var f=w.__f,h;
 try{h=finChart(f,w.__rg||undefined);}catch(e){return;}
 if(f.nq&&f.nq[2]==='est')h=h.replace('>가이던스</text>','>추정</text>');
 w.querySelector('.es-body').innerHTML=h;mark(w);w.__hi=-1;}
function setup(w){
 var d=w.querySelector('script.es-data');if(!d)return;try{w.__f=JSON.parse(d.textContent);}catch(e){return;}
 var s=w.getAttribute('data-since');w.__rg=s?[cmpQi(s),1e9]:null;draw(w);
 var svg=w.querySelector('svg.finsvg'),g=svg&&geo(svg);if(!g)return;
 var labs=g.labs.filter(function(l){return !/E$/.test(l);});if(labs.length<3)return;
 var n=labs.length-1,box=document.createElement('div');box.className='es-rg';
 box.innerHTML='<div class="tr"></div><div class="sel"></div><input type="range" min="0" max="'+n+'" value="0"><input type="range" min="0" max="'+n+'" value="'+n+'">';
 var lb=document.createElement('div');lb.className='es-rgl';
 var first=w.querySelector('.finlegend');first.parentNode.insertBefore(box,first.nextSibling);box.parentNode.insertBefore(lb,box.nextSibling);
 var ins=box.querySelectorAll('input'),sel=box.querySelector('.sel');
 function paint(){var a=+ins[0].value,b=+ins[1].value;sel.style.left=(a/n*100)+'%';sel.style.width=((b-a)/n*100)+'%';
  lb.innerHTML='<span>'+labs[a]+'</span><span>'+labs[b]+'</span>';}
 function go(){var a=+ins[0].value,b=+ins[1].value;if(b-a<1){if(this===ins[0])ins[0].value=a=b-1;else ins[1].value=b=a+1;}
  paint();w.__rg=(a===0&&b===n)?null:[qi(labs[a]),qi(labs[b])];
  var keepRg=w.querySelector('.es-rg'),keepLb=w.querySelector('.es-rgl');draw(w);
  var lg=w.querySelector('.finlegend');lg.parentNode.insertBefore(keepRg,lg.nextSibling);keepRg.parentNode.insertBefore(keepLb,keepRg.nextSibling);}
 ins[0].addEventListener('input',go);ins[1].addEventListener('input',go);paint();
}
function init(){document.querySelectorAll('.es-fin').forEach(setup);}
if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',init);else init();
})();
"""

NODE = r"""
const fs = require('fs');
const [libPath, inPath] = process.argv.slice(2);
const lib = fs.readFileSync(libPath, 'utf8');
const job = JSON.parse(fs.readFileSync(inPath, 'utf8'));
let finChart, cmpQi;
try { [finChart, cmpQi] = new Function(lib + '\nreturn [finChart, cmpQi];')(); }
catch (e) { console.log(JSON.stringify({err: String(e)})); process.exit(0); }
const out = {};
const rg = job.since ? [cmpQi(job.since), 1e9] : undefined;
for (const [k, f] of Object.entries(job.fin)) {
  try { out[k] = {html: finChart(f, rg)}; }
  catch (e) { console.log(JSON.stringify({err: String(e), key: k})); process.exit(0); }
}
console.log(JSON.stringify({out}));
"""


# 회사 카드(회원님 12/19 — "그 회사 비즈니스랑 시총이랑 … 어닝사무라이에 있는 거 같이"):
# 사이트 상세창 맨 위의 사업 한 줄(bizLine) + 시가총액 상자·연간 표(fcstTable)를 사이트 함수 그대로 그린다.
NODE_CARD = r"""
const fs = require('fs');
const [libPath, inPath] = process.argv.slice(2);
const lib = fs.readFileSync(libPath, 'utf8');
const job = JSON.parse(fs.readFileSync(inPath, 'utf8'));
const D = job.D, LQ = job.LQ || {};
const ROWS = D.rows || [], NODATE = D.nodate || [];
const keyOf = r => r[9] + ':' + r[1];
const rowOfKey = k => ROWS.find(x => keyOf(x) === k) || NODATE.find(x => keyOf(x) === k);
let fns;
try { fns = new Function('D', 'LQ', 'ROWS', 'NODATE', 'keyOf', 'rowOfKey',
  lib + '\nreturn [bizLine, fcstTable];')(D, LQ, ROWS, NODATE, keyOf, rowOfKey); }
catch (e) { console.log(JSON.stringify({err: String(e)})); process.exit(0); }
const [bizLine, fcstTable] = fns;
const out = {};
for (const k of job.keys) {
  const i = k.indexOf(':'), m = k.slice(0, i), code = k.slice(i + 1);
  try { out[k] = {biz: bizLine(m, code), tab: fcstTable(m, code)}; }
  catch (e) { console.log(JSON.stringify({err: String(e), key: k})); process.exit(0); }
}
console.log(JSON.stringify({out}));
"""

# 브리프 본문 폭(1,060px)에 맞춰 표를 꽉 채우고, 폰(600px 이하)에서는 글씨를 줄여 한 화면에.
# 그래도 넘치면 es_bundle.html 의 스크립트가 사이트처럼 표를 줄인다(zoom) — 가로 스크롤 없음.
CARD_CSS = """
.es-card{margin:0 0 18px;line-height:1.5}
.es-card .biz{margin:0 0 12px}
.es-card .fcbox{display:block;max-width:none}
.es-card .fccap{margin:0 0 10px}
.es-card .fcwrap{display:block;overflow:hidden;margin:0}
.es-card .fctab{width:100%;margin:0}
.es-card .fctab th,.es-card .fctab td{font-size:17px}
.es-card .fctab thead th{font-size:13px}
.es-card .fctab thead th b{font-size:16px}
.es-card .fctab thead th:first-child{font-size:12px}
@media (max-width:600px){
 .es-card .biz{font-size:17px;padding:10px 12px}
 .es-card .fccap .capbox{font-size:13px;padding:5px 12px}
 .es-card .fccap b{font-size:20px}
 .es-card .fctab th,.es-card .fctab td{font-size:14px;padding:6px 4px}
 .es-card .fctab thead th{padding:7px 4px;font-size:11px}
 .es-card .fctab thead th b{font-size:13px}
 .es-card .fctab thead th:first-child{font-size:10px;white-space:normal;min-width:56px}
 .es-card .fctab tbody th{padding-left:8px}
}
"""

CARD_FIT = r"""
(function(){
function fit(){document.querySelectorAll('.es-card .fcwrap').forEach(function(b){var t=b.firstElementChild;if(!t)return;
 t.style.zoom='';var need=t.scrollWidth,have=b.clientWidth;if(need>have&&have>0)t.style.zoom=(have/need).toFixed(3);});}
if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',fit);else fit();
window.addEventListener('resize',fit);
})();
"""


def render(s, job, names, node_src=None, keep=None):
    """node 로 사이트 함수(names)를 돌린다. 모르는 이름이 나오면 사이트 스크립트에서 더 꺼낸다.
    keep: node 쪽에서 직접 넣어 주는 이름(사이트에서 꺼내지 않는다)."""
    names = list(names)
    keep = set(keep or ())
    lib = {}
    td = tempfile.mkdtemp(prefix="es_")
    open(os.path.join(td, "run.js"), "w").write(node_src or NODE)
    open(os.path.join(td, "in.json"), "w").write(json.dumps(job))
    for _ in range(40):
        for n in names:
            if n not in lib:
                code = grab_js(s, n)
                if code is None:
                    sys.exit(f"사이트 스크립트에서 {n} 을 못 찾았다")
                lib[n] = code
        open(os.path.join(td, "lib.js"), "w").write("\n".join(lib.values()))
        r = subprocess.run(["node", os.path.join(td, "run.js"), os.path.join(td, "lib.js"),
                            os.path.join(td, "in.json")], capture_output=True, text=True, timeout=120)
        try:
            res = json.loads(r.stdout.strip().splitlines()[-1])
        except Exception:
            sys.exit("node 실행 실패: " + (r.stderr or r.stdout)[-800:])
        if "out" in res:
            return res["out"], "\n".join(lib.values())
        m = re.search(r"ReferenceError: (\w+) is not defined", res["err"])
        if not m:
            m2 = re.search(r"Cannot access '(\w+)' before initialization", res["err"])
            if m2:   # 순서 문제 — 그 이름을 맨 앞으로
                n = m2.group(1)
                lib = {n: lib.pop(n), **lib}
                continue
            sys.exit("그림 만들기 실패: " + res["err"])
        if m.group(1) in keep or m.group(1) in names:
            sys.exit("그림 만들기 실패: " + res["err"])
        names.append(m.group(1))
    sys.exit("사이트 함수가 쓰는 이름이 너무 많다")


def load_payload(s):
    """사이트 index.html 의 데이터 덩어리(D) 전체."""
    m = re.search(r'<script[^>]*id="payload"[^>]*>', s)
    if m:
        try:
            return json.loads(s[m.end():s.find("</script>", m.end())])
        except Exception:
            pass
    i = s.find('"fin":{"')
    fin, _ = json.JSONDecoder().raw_decode(s, i + 6)
    return {"fin": fin}


def live_quotes(D, keys):
    """실시간 서버(사이트 상세창과 같은 곳)에서 지금 주가를 받는다 — 시총 상자·PER 이 사이트와 같은 값이 되게.
    안 닿으면 빈 채로 → 사이트처럼 빌드 때 시총(그날 환율)으로 그린다."""
    rt, out = (D.get("rt") or "").rstrip("/"), {}
    if not rt or os.environ.get("ES_NO_LIVE"):
        return out
    for k in keys:
        try:
            j = json.loads(urllib.request.urlopen(f"{rt}/api/co?key={k}", timeout=8).read())
            if (j.get("q") or {}).get("px"):
                out[k] = j["q"]
        except Exception:
            break                     # 한 번 막히면 나머지도 막힌다 — 기다리지 않는다
    return out


def get_card_css(s):
    """회사 카드(사업 한 줄 · 시가총액 상자 · 연간 표)에 쓰는 사이트 CSS 를 .es-card 아래로 옮긴다."""
    st = s[:s.find("</style>")]
    root = re.search(r":root\s*\{([^}]*)\}", st)
    out = [".es-card{" + (root.group(1).strip() if root else "") + "color:var(--fg,#fff)}"]
    for m in re.finditer(r"([^{}]+)\{([^{}]*)\}", st):
        sel = re.sub(r"/\*.*?\*/", "", m.group(1), flags=re.S).strip()
        if not re.match(r"^\.(biz|fc(wrap|tab|box|cap))\b", sel):
            continue
        sels = ", ".join(".es-card " + x.strip() for x in sel.split(","))
        out.append(sels + "{" + m.group(2).strip() + "}")
    out.append(CARD_CSS)
    return "\n".join(out)


def main():
    args = sys.argv[1:]
    out, since, patch = "es_out", None, {}
    if "--patch" in args:            # 예: --patch p.json → {"us:ADBE": {"nq": ["1Q27", 7325000000, "us"]}, "us:MTN": {"freq": "Q", "cur": "USD", "points": [[분기, 매출, 영업이익|null], …]}}
        i = args.index("--patch")    # 있는 회사는 덮어쓰고(가이던스가 사이트에 아직 안 올라온 때), 없는 회사는 그 자료로 같은 그림을 그린다
        patch = json.load(open(args[i + 1], encoding="utf-8"))
        del args[i:i + 2]
    if "--since" in args:            # 예: --since 1Q23 → 그 분기부터만(사이트의 기간 막대와 같다)
        i = args.index("--since")
        since = args[i + 1].upper()
        del args[i:i + 2]
    pxarg = ""
    if "--px" in args:               # 예: --px ORCL=192.4,6723=2105 → 시가총액·PER·PSR 을 이 주가로(현지 통화)
        i = args.index("--px")
        pxarg = args[i + 1]
        del args[i:i + 2]
    if "--out" in args:
        i = args.index("--out")
        out = args[i + 1]
        del args[i:i + 2]
    card = "--no-card" not in args   # 회사 카드(사업 한 줄·시총·연간 표) — 기본으로 차트 위에 붙인다
    args = [a for a in args if a != "--no-card"]
    if not args:
        sys.exit(__doc__)
    tick = [t for a in args for t in re.split(r"[,\s]+", a) if t]
    s, src = get_html()
    D = load_payload(s)
    fin = D.get("fin") or {}
    ann = D.get("ann") or {}
    pxs = {key_of(a, {**ann, **fin}): float(b) for a, b in (x.split("=", 1) for x in pxarg.split(",") if "=" in x)}
    for k, v in patch.items():
        if k in fin:
            fin[k] = {**fin[k], **v}
        elif v.get("points"):
            fin[k] = {"freq": "Q", "src": "co", **v}
    want = {key_of(t, {**ann, **fin}) for t in tick}
    for k, v in fin.items():          # 이웃 분기 매출·이익이 똑같으면 반기 숫자를 반씩 나눈 가짜 값이다 — 둘 다 뺀다
        if k not in want:
            continue
        pts = v.get("points") or []
        bad = {j for j in range(len(pts) - 1) if pts[j][1] is not None and pts[j][1:] == pts[j + 1][1:]}
        if bad:
            bad |= {j + 1 for j in bad}
            print(f"[경고] {k}: 같은 값 분기 {[pts[j][0] for j in sorted(bad)]} 뺌", file=sys.stderr)
            v["points"] = [x for j, x in enumerate(pts) if j not in bad]
    known = {**ann, **fin}
    keys, ckeys, miss = [], [], []     # keys: 차트 있는 회사, ckeys: 카드를 그릴 회사(차트 없어도 연간 표·사업 설명이 있으면)
    for t in tick:
        k = key_of(t, known)
        if k in fin:
            keys.append(k)
        if card and (k in ann or k in (D.get("descKo") or {})):
            ckeys.append(k)
        if k not in fin:
            miss.append(t)
    res, libjs = render(s, {"fin": {k: fin[k] for k in keys}, "since": since}, ["finChart", "cmpQi"]) if keys else ({}, "")
    for k in keys:                     # 직접 계산한 E칸(nq 출처 "est")은 「가이던스」가 아니라 「추정」
        if (fin[k].get("nq") or [None, None, None])[2] == "est":
            res[k]["html"] = res[k]["html"].replace(">가이던스</text>", ">추정</text>")
    cards, LQ = {}, {}
    if ckeys:
        LQ = live_quotes(D, ckeys)
        for k in ckeys:                # 실시간이 안 닿으면: --px 로 준 주가, 없으면 연간 표 자료의 주가(그날 종가)
            F = ann.get(k) or {}
            px = pxs.get(k) or (None if k in LQ else F.get("p"))
            if px and F.get("k") and F.get("m") and F.get("p"):
                LQ[k] = {"px": px, "fx": F["k"], "usd": D.get("usdKrw"), "t": "--px" if k in pxs else F.get("ts")}
        sub = {"usdKrw": D.get("usdKrw"),
               "rows": [r for r in D.get("rows") or [] if f"{r[9]}:{r[1]}" in ckeys],
               "nodate": [r for r in D.get("nodate") or [] if f"{r[9]}:{r[1]}" in ckeys]}
        for f in ("ann", "descKo", "desc", "fcst"):
            sub[f] = {k: (D.get(f) or {})[k] for k in ckeys if k in (D.get(f) or {})}
        out_c, _ = render(s, {"D": sub, "LQ": LQ, "keys": ckeys}, ["bizLine", "fcstTable"], NODE_CARD,
                          {"D", "LQ", "ROWS", "NODATE", "keyOf", "rowOfKey"})
        for k, v in out_c.items():
            if v["biz"] or v["tab"]:
                cards[k] = f'<div class="es-card">{v["biz"]}{v["tab"]}</div>'
    css = get_css(s) + ("\n" + get_card_css(s) if card else "")
    os.makedirs(out, exist_ok=True)
    open(os.path.join(out, "es_style.css"), "w").write(css)
    meta, page = {}, []
    for k in dict.fromkeys(keys + list(cards)):
        f = fin.get(k)
        pts = (f or {}).get("points") or []
        frag = ""
        if f:
            data = json.dumps(f, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
            frag = (f'<div class="es-fin" data-since="{since or ""}"><div class="es-body">{res[k]["html"]}</div>'
                    f'<script type="application/json" class="es-data">{data}</script></div>')
        cd = cards.get(k, "")
        meta[k] = {"html": frag, "card": cd or None, "latest": pts[-1][0] if pts else None,
                   "nq": (f or {}).get("nq"), "freq": (f or {}).get("freq"), "cur": (f or {}).get("cur"), "points": pts}
        open(os.path.join(out, k.replace(":", "_") + ".html"), "w").write(f"<style>{css}</style>\n{cd}{frag}\n")
        if cd:
            open(os.path.join(out, k.replace(":", "_") + "_card.html"), "w").write(f"<style>{css}</style>\n{cd}\n")
        if frag:
            open(os.path.join(out, k.replace(":", "_") + "_chart.html"), "w").write(f"<style>{css}</style>\n{frag}\n")
        page.append(f"<h2 style='color:#FFCB05'>{k}</h2>{cd}{frag}")
    bundle = "<script>\n" + libjs + "\n" + (RUNTIME if keys else "") + "\n" + (CARD_FIT if cards else "") + "\n</script>"
    open(os.path.join(out, "es_bundle.html"), "w").write(bundle)
    open(os.path.join(out, "es_charts.json"), "w").write(json.dumps(meta, ensure_ascii=False))
    open(os.path.join(out, "es_charts.html"), "w").write(
        "<!DOCTYPE html><html lang='ko'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        f"<style>body{{background:#0f1419;color:#fff;font-family:sans-serif;max-width:1060px;margin:0 auto;padding:20px}}{css}</style>"
        "</head><body>" + "\n".join(page) + bundle + "</body></html>")
    print(f"자료: {src}" + (f" · 카드 시총 기준: " + ", ".join(f"{k} {'실시간' if not str(v.get('t','')).startswith(('20','--')) else v.get('t')}" for k, v in LQ.items()) if ckeys else ""))
    for k in keys:
        m = meta[k]
        print(f"  {k}: 최신 {m['latest']} · E칸 {(m['nq'][0] + 'E ' + format(m['nq'][1], ',')) if m['nq'] else '없음'}"
              + (" · 카드" if k in cards else (" · 카드 없음" if card else "")))
    for k in cards:
        if k not in keys:
            print(f"  {k}: 카드만(차트 숫자 없음)")
    for t in miss:
        if key_of(t, known) not in cards:
            print(f"  {t}: 어닝사무라이에 실적 숫자 없음")
    print(f"→ {os.path.abspath(out)}  (반응형 스크립트 es_bundle.html 을 브리프 </body> 바로 앞에 한 번 붙일 것)")

if __name__ == "__main__":
    main()
