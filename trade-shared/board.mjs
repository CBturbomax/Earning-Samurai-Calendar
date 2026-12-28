/* 일본 수출 · 미국 수출입 화면 — 목록 카드, 검색, 상세 창. 두 페이지는 자료(source.mjs)와 설정(app.js)만 다르다.
   위쪽은 글자(HTML)만 만드는 함수라 화면 없이 시험하고, 맨 아래 mount() 만 화면을 만진다. */
import {lists,sorted,search,childrenOf,parentOf} from './items.mjs?v=20261228b';
import {standing} from './highlights.mjs?v=20261228b';
import {esc,pct,tone,amount,textWidth,spark,bars,growth,gutter,season,yearTable,windowMonths} from './chart.mjs?v=20261228b';
import {change,priorYear} from '../japan-exports/metrics.mjs?v=20261228b';
const WORLD='WORLD';
export const monthName=m=>`${m.slice(0,4)}년 ${+m.slice(5)}월`;

/* ── 단위 ─────────────────────────────────────────── */
const KIND={NO:'개',KG:'kg',L:'L',ST:'세트',TH:'천 개'};
const COUNT=[[1e8,'억 '],[1e6,'백만 '],[1e4,'만 '],[1e3,'천 '],[1,'']],WEIGHT=[[1e7,'만 톤'],[1e6,'천 톤'],[1e3,'톤'],[1,'kg']],YEN=[[1e8,'억 엔'],[1e4,'만 엔'],[1e3,'천 엔'],[1,'엔']];
const fit=(peak,scales)=>scales.find(([k])=>peak/k>=100)||scales.at(-1);
/** 이 품목·지표를 어떤 단위로 읽을지. 원자료 값은 바꾸지 않고 나누는 수만 정한다. */
export function reader(rows,metric,{money,unit}){
 const raw=metric==='quantity'?r=>r?.quantity==null?null:unit==='TH'?r.quantity*1000:r.quantity:metric==='price'?r=>r?.quantity>0?r.value*1000/r.quantity:null:r=>r?.value??null;
 const peak=Math.max(0,...Object.values(rows).map(raw).filter(Number.isFinite));
 let scale,name;
 if(metric==='quantity'){const kind=unit==='TH'?'개':KIND[unit]||unit;[scale,name]=fit(peak,unit==='KG'?WEIGHT:COUNT);if(unit!=='KG')name=(name+kind).trim()}
 else if(metric==='price'){[scale,name]=fit(peak,YEN);name+='/'+(KIND[unit]||unit)}
 else [scale,name]=money.find(([k])=>peak/k>=1)||money.at(-1);
 const read=m=>{const v=raw(rows[m]);return v==null?null:v/scale};
 return {read,unit:name,ratio:m=>change(raw(rows[m]),raw(rows[priorYear(m)]))};
}

/* ── 목록 ─────────────────────────────────────────── */
/** 최신월을 그 전 59개월의 최고와 견준 말. */
export function standText(s){
 if(!s.complete||s.over==null)return '';
 if(!s.record)return `최고치의 <b>${Math.floor(100+s.over)}%</b>`;
 return Math.round(s.over)?`직전 최고 대비 <b class="${tone(s.over)}">${pct(s.over)}</b>`:'직전 최고와 비슷';
}
export function cardHtml(item,scale,latest=item.latest){
 const s=item.stand,months=windowMonths(item.latest,60);
 return `<button type="button" class="zc" data-open="${esc(item.id)}"><span class="t"><b title="${esc(item.name)}">${esc(item.name)}</b><i class="${tone(s.yoy)}">${pct(s.yoy)}</i></span>`+
  `<span class="s"><b>${amount(s.now==null?null:s.now/scale)}</b><span>${standText(s)}</span>${item.latest<latest?`<span>${+item.latest.slice(5)}월</span>`:''}</span>${spark(months.map(m=>item.rows[m]?.value))}<span class="co">${esc(item.companies)}</span></button>`;
}
export function gridHtml(items,{scale,show,more=false,empty,latest}){
 if(!items.length)return empty?`<p class="none">${esc(empty)}</p>`:'';
 const cut=more?items:items.slice(0,show);
 return `<div class="zg">${cut.map(i=>cardHtml(i,scale,latest)).join('')}</div>${items.length>cut.length?`<button type="button" class="zm" data-more>나머지 ${items.length-cut.length}개<i></i></button>`:''}`;
}
const seg=(name,label,list,on)=>`<span class="zs" role="group" aria-label="${label}">${list.map(([k,t])=>`<button type="button" data-${name}="${esc(k)}" aria-pressed="${k===on}">${t}</button>`).join('')}</span>`;

/** 화면 한 장 — 제목 줄, (주요 품목일 때) 분류·나라, 카드, 자료 기준. */
export function pageHtml(cfg,data,S){
 const title=cfg.flows[S.flow];
 if(!data)return `<div class="zt"><h1>${title}</h1><i>불러오는 중…</i></div><div class="zg" aria-hidden="true">${'<span class="zc wait"></span>'.repeat(12)}</div>`;
 const all=lists(data.items,{flow:S.flow,floor:cfg.floor}),fav=all.main.filter(i=>S.favorites.has(i.id)),pools={...all,fav};
 const tab=pools[S.tab]?S.tab:'record',mainish=tab==='main'||tab==='fav',[scale,unit]=cfg.money[0];
 let items=pools[tab],busy=false,failed='';
 if(mainish){
  if(tab==='main'&&S.group!=='전체')items=items.filter(i=>i.group===S.group);
  if(S.country!==WORLD){
   const rows=data.byCountry?.[S.country];
   if(rows==='error')failed='나라별 자료를 받지 못했습니다. 잠시 후 다시 골라 주세요.';
   else if(!rows)busy=true;
   else items=items.filter(i=>rows[i.id]).map(i=>({...i,rows:rows[i.id],stand:standing(rows[i.id],i.latest)}));
  }
 }
 const latest=items.map(i=>i.latest).sort().at(-1)||data.latest[S.flow]||'',nation=mainish&&S.country!==WORLD?data.countries.find(([c])=>c===S.country)?.[1]:'';
 const tab3=(k,lost)=>[k,`${cfg.tabs[k]} <b>${lost?'—':all[k].length}</b>`],tabs=[tab3('record',data.lost.hits),tab3('near',data.lost.hits),tab3('main',data.lost.mains),...(fav.length||tab==='fav'?[['fav',`관심 <b>${fav.length}</b>`]]:[])];
 const filters=mainish&&(cfg.groups||data.countries?.length)?`<div class="zf">${tab==='main'&&cfg.groups?seg('group','분류',[['전체','전체'],...cfg.groups.map(g=>[g,g])],S.group):''}${data.countries?.length?`<label class="zsel"><select data-country aria-label="${cfg.words[S.flow]} 대상국"><option value="${WORLD}">세계 전체</option>${data.countries.map(([c,n])=>`<option value="${esc(c)}"${c===S.country?' selected':''}>${esc(n)}</option>`).join('')}</select></label>`:''}</div>`:'';
 const lost=tab==='record'||tab==='near'?data.lost.hits:data.lost.mains;      // 못 받은 자료는 위의 경고가 말한다 — 「0개 · 없습니다」로 보이면 안 된다
 const empty=lost?'':failed||(tab==='fav'?'품목을 열고 별을 누르면 여기에 모입니다.':tab==='main'?'해당하는 품목이 없습니다.':`이번 달 ${cfg.tabs[tab]} 품목이 없습니다.`);
 return `<div class="zt"><h1>${title}</h1><i>${latest?monthName(latest)+' · ':''}${nation?esc(nation)+' · ':''}단위: ${unit}</i><span class="ctl">${seg('sort','정렬',[['value','금액순'],['growth','증가율순']],S.sort)}${seg('tab','목록',tabs,tab)}</span></div>`+
  data.warnings.map(w=>`<p class="warn" role="status">${esc(w)}</p>`).join('')+filters+
  (busy?`<div class="zg" aria-hidden="true">${'<span class="zc wait"></span>'.repeat(12)}</div>`:gridHtml(failed?[]:sorted(items,S.sort),{scale,show:cfg.show||12,more:S.more,empty,latest}))+
  `<details class="rules"><summary>자료 · 계산 기준</summary>${data.rules}</details>`;
}

/* ── 검색 ─────────────────────────────────────────── */
export function foundHtml(cfg,items,query,on=0){
 const found=search(items,query);
 if(!found.length)return `<div class="fqnone">찾는 품목이 없습니다. ${esc(cfg.tabs.record)}·${esc(cfg.tabs.near)}·${esc(cfg.tabs.main)} 안에서 찾습니다.</div>`;
 const many=Object.keys(cfg.flows).length>1;
 return found.map((i,n)=>{const r=reader({now:{value:i.stand.now}},'value',cfg);return `<div class="fqi${n===on?' on':''}" role="option" aria-selected="${n===on}" data-open="${esc(i.id)}"><b>${esc(i.name)}</b><small>${many?cfg.words[i.flow]:esc(cfg.codeName+' '+i.codes[0])}</small><em>${esc(i.companies)}</em><span>${amount(r.read('now'))} ${r.unit}</span><i class="${tone(i.stand.yoy)}">${pct(i.stand.yoy)}</i></div>`}).join('');
}

/* ── 상세 창 ──────────────────────────────────────── */
export const METRICS=[['value','금액'],['quantity','수량'],['price','단가']];
const metricName=(cfg,item,metric)=>metric==='quantity'?cfg.words[item.flow]+'수량':metric==='price'?'평균 단가':cfg.words[item.flow]+'금액';
/** 그림에 넣을 달. 처음에는 값 글자가 세 줄 넘게 쌓이지 않을 만큼만 — PC 는 5년 전체, 폰은 한두 해. 끌어서 고르면 그대로 따른다. */
export function monthsOf(item,range,read,width){
 const all=windowMonths(item.latest,60);
 if(range)return range==='full'?all:all.filter(m=>m>=range[0]&&m<=range[1]);
 const wide=n=>Math.max(...all.slice(-n).map(m=>textWidth(amount(read(m)),width<700?12.5:15)));
 return all.slice(-([60,48,36,24,18].find(n=>wide(n)<=2.8*(width-gutter(all.map(read),width)-10)/n)||13));
}
export function readoutHtml(cfg,item,rows,metric,month,nation=''){
 const r=reader(rows,metric,{money:cfg.money,unit:item.unit}),g=r.ratio(month);
 return `<span class="rm">${monthName(month)}${nation?' · '+esc(nation):''}</span><b>${amount(r.read(month))}</b><span class="ru">${r.unit}</span><i class="${tone(g)}">${pct(g)}</i>`;
}
export function detailHtml(cfg,data,item,S){
 const world=item.rows[item.latest]?.value,share=(item.share||[]).filter(([c])=>data.countries.some(([k])=>k===c)),top=share.slice(0,S.narrow?5:10);
 if(S.country!==WORLD&&!top.some(([c])=>c===S.country))top.push(share.find(([c])=>c===S.country)||[S.country,0]);
 const name=c=>data.countries.find(([k])=>k===c)?.[1]||'',part=v=>world>0?v/world*100:0,rest=100-top.reduce((a,[,v])=>a+part(v),0),show=v=>v>0&&v<.5?'1% 미만':Math.round(v)+'%';
 const up=parentOf(data.items,item),kids=childrenOf(data.items,item),chip=(c,t)=>`<button type="button" data-nation="${esc(c)}" aria-pressed="${c===S.country}">${t}</button>`;
 const fav=S.favorites.has(item.id),info=[];
 if(item.companies)info.push(['관련 회사',`<b>${esc(item.companies)}</b>`]);
 if(up)info.push(['상위 품목',`<button type="button" class="lk" data-open="${esc(up.id)}">${esc(up.name)}</button>`]);
 if(item.note)info.push(['범위',esc(item.note)]);
 if(item.original&&!item.note)info.push(['공식 이름',`<span lang="en">${esc(item.original)}</span>`]);
 return `<header class="mh"><h2 id="mdName">${esc(item.name)}</h2><span class="cd">${esc(cfg.codeName)} ${esc(item.codes.join(' · '))}</span><span class="mb">${item.main?`<button type="button" data-fav aria-pressed="${fav}">${fav?'★':'☆'} 관심</button>`:''}<button type="button" data-csv>CSV</button><button type="button" data-close>닫기</button></span></header>`+
  `<div class="mi"><div class="mr"><p class="ro" id="mdNow" aria-live="polite"></p><span class="ctl">${item.unit?seg('metric','지표',METRICS,S.metric):''}${seg('view','보기',[['month','월별'],['year','연도별']],S.view)}</span></div>`+
  (share.length?`<div class="nations" role="group" aria-label="${cfg.words[item.flow]} 대상국">${chip(WORLD,'세계 전체')}${top.map(([c,v])=>chip(c,`${esc(name(c))} <b>${show(part(v))}</b>`)).join('')}${rest>=.5?`<span>그 밖 <b>${show(rest)}</b></span>`:''}</div>`:'')+
  `<div id="mdPlot"></div>`+
  (kids.length?`<h3>세부 품목</h3><div class="kids">${kids.map(k=>{const r=reader(k.rows,'value',{money:cfg.money});return `<button type="button" data-open="${esc(k.id)}"><b>${esc(k.name)}</b><small>${esc(k.codes[0])}</small><em>${k.stand.record?esc(cfg.tabs.record):esc(cfg.tabs.near)}</em><span>${amount(r.read(k.latest))} ${r.unit}</span><i class="${tone(k.stand.yoy)}">${pct(k.stand.yoy)}</i></button>`}).join('')}</div>`:'')+
  (info.length?`<dl class="info">${info.map(([k,v])=>`<dt>${k}</dt><dd>${v}</dd>`).join('')}</dl>`:'')+`</div>`;
}
/** 그림과 표. width 는 진짜 화면 너비(글자가 줄어들지 않게). */
export function plotHtml(cfg,item,rows,S,width){
 const r=reader(rows,S.metric,{money:cfg.money,unit:item.unit}),name=metricName(cfg,item,S.metric),narrow=width<700,title=(t,u)=>`<h3>${t}${u?` <small>단위: ${u}</small>`:''}</h3>`;
 const table=yearTable({latest:item.latest,read:r.read,ratio:r.ratio,narrow});
 if(S.view==='year')return title(name,r.unit)+season({latest:item.latest,read:r.read,width,height:narrow?320:440,label:`${item.name} ${name} 연도별`})+table;
 const months=monthsOf(item,S.range,r.read,width),values=months.map(r.read),left=gutter(values,width);
 return title(name,r.unit)+bars({months,values,left,width,height:narrow?280:360,latest:item.latest,label:`${item.name} ${name} 월별`})+
  title('전년 같은 달 대비','')+growth({months,values:months.map(r.ratio),left,width,height:narrow?210:250,label:`${item.name} ${name} 전년비`})+table;
}
export function csvText(cfg,item,rows,nation){
 const q=c=>'"'+String(c??'').replaceAll('"','""')+'"',head=['월','품목',cfg.codeName,cfg.csv.place,`금액(${cfg.csv.unit})`,'전년비(%)',...(item.unit?['수량','수량 단위','단가(엔/단위)']:[])];
 return '\ufeff'+[head,...Object.keys(rows).sort().filter(m=>m<=item.latest).map(m=>{const r=rows[m];return [m,item.name,item.codes.join('+'),nation||'세계 전체',r.value,change(r.value,rows[priorYear(m)]?.value),...(item.unit?[r.quantity,r.unit,r.quantity>0?r.value*1000/r.quantity:'']:[])]})].map(r=>r.map(q).join(',')).join('\r\n');
}

/* ── 화면 ─────────────────────────────────────────── */
export async function mount(cfg){
 const $=s=>document.querySelector(s),board=$('#board'),input=$('#q'),drop=$('#qlist'),md=$('#md'),box=$('#mdBox');
 const S={flow:cfg.flow(),tab:'record',sort:'value',group:'전체',country:WORLD,more:false,favorites:new Set()};
 try{S.favorites=new Set(JSON.parse(localStorage.getItem(cfg.store)||'[]'))}catch{}
 let data=null,item=null,D=null,pick=0,from='';
 const behind=[...document.body.children].filter(x=>x!==md);
 if(history.state?.trade)history.replaceState(null,'');                 // 상세를 연 채 새로고침한 경우

 const redraw=()=>{
  // 다시 그려도 누르던 단추에 초점을 남긴다(키보드).
  const at=board.contains(document.activeElement)?document.activeElement.closest('button,select'):null,key=at&&[...at.attributes].find(a=>a.name.startsWith('data-'));
  board.innerHTML=pageHtml(cfg,data,S);
  if(key)board.querySelector(`[${key.name}${key.value?`="${CSS.escape(key.value)}"`:''}]`)?.focus({preventScroll:true});
  document.title=cfg.flows[S.flow]+' · 어닝사무라이';
  document.querySelectorAll('.samurai-nav a[data-flow]').forEach(a=>a.dataset.flow===S.flow?a.setAttribute('aria-current','page'):a.removeAttribute('aria-current'));
 };
 const needCountry=async code=>{
  if(code===WORLD||typeof data.byCountry?.[code]==='object')return;
  data.byCountry||={};delete data.byCountry[code];
  try{data.byCountry[code]=await cfg.country(code,data)}catch{data.byCountry[code]='error'}
 };

 /* 상세 창 */
 const rowsNow=()=>D.country===WORLD?item.rows:data.byCountry?.[D.country]?.[item.id];
 const nation=()=>D.country===WORLD?'':data.countries.find(([c])=>c===D.country)?.[1]||'';
 const shown=()=>monthsOf(item,D.range,reader(rowsNow(),D.metric,{money:cfg.money,unit:item.unit}).read,Math.floor($('#mdPlot').clientWidth));
 const readout=m=>{const rows=rowsNow(),el=$('#mdNow');if(el&&rows)el.innerHTML=readoutHtml(cfg,item,rows,D.metric,m||item.latest,nation())};
 const plot=()=>{
  const el=$('#mdPlot'),state=D.country===WORLD?null:data.byCountry?.[D.country];
  if(state==='error')el.innerHTML='<p class="none">나라별 자료를 받지 못했습니다. 잠시 후 다시 눌러 주세요.</p>';
  else if(state===undefined)el.innerHTML='<p class="none">불러오는 중…</p>';
  else if(!rowsNow())el.innerHTML=`<p class="none">${esc(nation())}로 나간 금액이 없습니다.</p>`;
  else el.innerHTML=plotHtml(cfg,item,rowsNow(),D,Math.floor(el.clientWidth));
  $('#mdNow').innerHTML='';readout();
 };
 const show=()=>{box.innerHTML=detailHtml(cfg,data,item,{...D,favorites:S.favorites,narrow:innerWidth<=700});plot()};
 const openItem=id=>{
  const next=data?.items.find(i=>i.id===id);if(!next)return;
  const fresh=!item;item=next;if(fresh)from=id;
  const mainish=S.tab==='main'||S.tab==='fav';
  D={metric:'value',view:'month',range:null,hist:[],country:fresh&&mainish&&next.share?S.country:WORLD};
  md.hidden=false;behind.forEach(x=>x.inert=true);document.documentElement.classList.add('lock');show();box.scrollTop=0;box.focus({preventScroll:true});
  fresh?history.pushState({trade:id},''):history.replaceState({trade:id},'');
 };
 const hide=()=>{if(!item)return;item=null;md.hidden=true;box.innerHTML='';behind.forEach(x=>x.inert=false);document.documentElement.classList.remove('lock');redraw();board.querySelector(`[data-open="${CSS.escape(from)}"]`)?.focus({preventScroll:true})};
 const close=()=>history.state?.trade?history.back():hide();          // 폰의 뒤로 가기로도 닫힌다
 addEventListener('popstate',hide);
 addEventListener('resize',(()=>{let t=0,w=innerWidth;return ()=>{if(innerWidth===w)return;w=innerWidth;clearTimeout(t);t=setTimeout(()=>item&&plot(),120)}})());

 board.addEventListener('click',e=>{
  const b=e.target.closest('button');if(!b)return;const d=b.dataset;
  if(d.open)return openItem(d.open);
  if('more' in d)S.more=true;else if(d.sort)S.sort=d.sort;else if(d.tab){S.tab=d.tab;S.more=false}else if(d.group){S.group=d.group;S.more=false}else return;
  redraw();
 });
 board.addEventListener('change',async e=>{
  if(!e.target.matches('[data-country]'))return;
  const code=S.country=e.target.value;S.more=false;redraw();await needCountry(code);if(S.country===code)redraw();
 });
 md.addEventListener('click',async e=>{
  if(e.target===md)return close();
  const b=e.target.closest('button');if(!b||!item)return;const d=b.dataset;
  if('close' in d)return close();
  if(d.open)return openItem(d.open);
  if('fav' in d){S.favorites.has(item.id)?S.favorites.delete(item.id):S.favorites.add(item.id);try{localStorage.setItem(cfg.store,JSON.stringify([...S.favorites]))}catch{}b.setAttribute('aria-pressed',S.favorites.has(item.id));b.textContent=(S.favorites.has(item.id)?'★':'☆')+' 관심';return}
  if('csv' in d){const rows=rowsNow();if(!rows)return;const url=URL.createObjectURL(new Blob([csvText(cfg,item,rows,nation())],{type:'text/csv;charset=utf-8'})),a=document.createElement('a');a.href=url;a.download=[cfg.flows[item.flow].replace(/\s/g,''),item.name,nation(),item.latest].filter(Boolean).join('_')+'.csv';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);return}
  const press=(name,v)=>box.querySelectorAll(`[data-${name}]`).forEach(x=>x.setAttribute('aria-pressed',x.dataset[name]===v));
  if(d.metric){D.metric=d.metric;press('metric',d.metric);return plot()}
  if(d.view){D.view=d.view;press('view',d.view);return plot()}
  if(d.nation){const code=D.country=d.nation,was=item;press('nation',code);plot();await needCountry(code);if(item===was&&D.country===code)plot()}
 });
 addEventListener('keydown',e=>{if(e.key==='Escape'&&item){e.preventDefault();close()}});

 /* 그림 위에 올리면 그 달을 두 그림에서 같이 짚고, 맨 위 숫자가 그 달로 바뀐다. */
 const mark=i=>box.querySelectorAll('svg.plot').forEach(svg=>{
  const band=svg.querySelector('.band'),step=+svg.dataset.step;band.setAttribute('x',+svg.dataset.left+step*(i??0));band.setAttribute('width',i==null?0:step);
  svg.querySelectorAll('.on').forEach(x=>x.classList.remove('on'));if(i!=null)svg.querySelectorAll(`[data-i="${i}"]`).forEach(x=>x.classList.add('on'));
 });
 const column=e=>{const svg=e.target.closest?.('svg.plot');if(!svg)return null;const r=svg.getBoundingClientRect(),i=Math.floor((e.clientX-r.left-svg.dataset.left)/svg.dataset.step);return i>=0&&i<+svg.dataset.n?i:null};
 let last=null,drag=null;
 const hover=e=>{
  if(!item||drag)return;const i=column(e);if(i===last)return;last=i;mark(i);
  if(D.view==='month'){const rows=rowsNow();if(rows)readout(i==null?null:shown()[i])}
  else if(i!=null){const m=item.latest.slice(0,5)+String(i+1).padStart(2,'0');readout(rowsNow()?.[m]?.value==null?`${+m.slice(0,4)-1}${m.slice(4)}`:m)}
  else readout();
 };
 md.addEventListener('pointermove',hover);
 /* 날짜 줄 끌기(어닝사무라이와 같은 손짓): 왼→오 확대, 오→왼 한 단계 전(없으면 5년 전체), 두 번 누르면 5년 전체. */
 md.addEventListener('pointerdown',e=>{
  const axis=e.target.closest?.('.axhit');if(!axis)return hover(e);
  const i=column(e);if(i==null)return;drag={a:i,b:i};axis.setPointerCapture?.(e.pointerId);paint();
 });
 const paint=()=>box.querySelectorAll('svg.plot .band').forEach(b=>{const s=b.ownerSVGElement.dataset,a=Math.min(drag.a,drag.b),z=Math.max(drag.a,drag.b);b.setAttribute('x',+s.left+s.step*a);b.setAttribute('width',s.step*(z-a+1));b.classList.toggle('back',drag.b<drag.a)});
 md.addEventListener('pointermove',e=>{if(!drag)return;const svg=box.querySelector('svg.plot'),r=svg.getBoundingClientRect(),i=Math.max(0,Math.min(svg.dataset.n-1,Math.floor((e.clientX-r.left-svg.dataset.left)/svg.dataset.step)));if(i!==drag.b){drag.b=i;paint()}});
 const drop1=()=>{
  if(!drag)return;const {a,b}=drag;drag=null;last=null;const months=shown();
  if(b<a)D.range=D.hist.length?D.hist.pop():'full';
  else if(b-a>=2){D.hist.push(D.range);D.range=[months[a],months[b]]}
  else return mark(null);
  plot();
 };
 md.addEventListener('pointerup',drop1);
 md.addEventListener('pointercancel',()=>{drag=null;mark(null)});
 md.addEventListener('dblclick',e=>{if(e.target.closest?.('.axhit')){D.range='full';D.hist=[];plot()}});

 /* 검색 */
 const shut=()=>{drop.hidden=true;input.setAttribute('aria-expanded','false')};
 const find=()=>{const q=input.value.trim();if(!q||!data)return shut();drop.innerHTML=foundHtml(cfg,data.items,q,pick);drop.hidden=false;input.setAttribute('aria-expanded','true')};
 const go=el=>{if(!el)return;const id=el.dataset.open,next=data.items.find(i=>i.id===id);shut();input.value='';input.blur();if(next.flow!==S.flow){history.pushState(null,'','#'+next.flow);turn()}openItem(id)};
 input.addEventListener('input',()=>{pick=0;find()});input.addEventListener('focus',find);
 input.addEventListener('keydown',e=>{
  const rows=[...drop.querySelectorAll('[data-open]')];
  if(e.key==='Escape')return shut();
  if(drop.hidden||!rows.length)return;
  if(e.key==='Enter'&&!e.isComposing){e.preventDefault();go(rows[pick])}
  else if(e.key==='ArrowDown'||e.key==='ArrowUp'){e.preventDefault();pick=(pick+(e.key==='ArrowDown'?1:-1)+rows.length)%rows.length;find();drop.querySelector('.on')?.scrollIntoView({block:'nearest'})}
 });
 drop.addEventListener('pointerdown',e=>e.preventDefault());                                   // 누르는 동안 검색칸이 초점을 잃지 않게
 drop.addEventListener('click',e=>go(e.target.closest('[data-open]')));
 document.addEventListener('pointerdown',e=>{if(!e.target.closest('.find'))shut()});

 const turn=()=>{const flow=cfg.flow();if(flow===S.flow)return;S.flow=flow;S.more=false;S.group='전체';if(S.tab==='fav')S.tab='record';redraw();scrollTo(0,0)};   // 수출 ↔ 수입
 addEventListener('hashchange',turn);
 redraw();data=await cfg.load();redraw();find();
}
