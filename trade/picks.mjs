/* 수출입 한 화면 — 회사마다 가장 잘 맞는 수출입을 그 회사 매출·주가와 견준다. 「규모」(금액을 매출과 같은 눈금에)와 「YoY」.
   PC 는 한 줄에 한 회사로 두 그림을 나란히, 폰은 위아래로 붙인다. 무엇을 먼저 보일지(ev 순서)와 갈래(state·lead)는 japan-exports/scripts/insight.py 의 verdicts() 가 정한다. */
import {esc,pct,tone,amount} from '../trade-shared/chart.mjs?v=20261228c';
import {loadJson} from '../trade-shared/load.mjs?v=20261228c';
import {shift} from '../trade-shared/insight.mjs?v=20261228c';
import {flag,nation,tick,placeHtml} from './flags.mjs?v=20261228c';
export const FLOW={jp:'수출',ex:'수출',ee:'수출',sx:'수출',kx:'수출',ji:'수입',im:'수입',ei:'수입',si:'수입'};
const CUR={jp:'JPY',ji:'JPY',ee:'EUR',ei:'EUR'};   // 나머지는 달러
export const STATES=[[3,'모두 강함','#ff5c5c'],[1,'엇갈림','#FFB020'],[0,'모두 꺾임','#4c9aff'],[9,'매출에 선행','#8FD3C1']];
/** 시장이 이미 다 아는 AI·반도체 하드웨어와, 시세를 따라가는 원자재는 처음 화면에서 뺀다. */
export const SECTORS=['소비재','의료·바이오','자동차','산업재'],APART=['에너지·원자재','AI·반도체'];
export const inSector=(row,sec)=>sec?row.sec===sec:SECTORS.includes(row.sec);
export const inState=(row,s)=>s===9?!!row.lead:row.state===s;
const qi=q=>+q.slice(2)*4+ +q[0]-1,ql=t=>`${t%4+1}Q${String(Math.floor(t/4)).padStart(2,'0')}`,mi=m=>(+m.slice(0,4)-2000)*12+ +m.slice(5)-1;
const ITEM='#5B9BD5',NAME='#7fb8f0',SALES='#E0702F',MUTE='#9fb0bd',COUNT=16;

/** 1 USD = 몇 통화인지. 없는 분기는 null — 어림하지 않는다. */
const rate=(fx,cur,t)=>cur==='USD'?1:fx?.[cur]?.[`${2000+Math.floor(t/4)}-${String(t%4*3+3).padStart(2,'0')}`]??null;
/** 화면의 말 — 어디에서 보낸 것인지 알면 수출, 여러 나라에서 들어온 것이면 수입. */
export const wordOf=(m,d)=>d.route?/^(전 세계|유럽 밖)$/.test(d.route[0])?'수입':'수출':FLOW[m];
/** 회사 한 곳 × 품목 한 줄. 분기마다 [분기, 품목 금액(회사 통화, 100만), 매출, 품목 YoY, 매출 YoY, 분기 말 주가, 주가 YoY]. */
export function flowOf(row,data,on=0){
 const [m,id]=row.ev[on]||row.ev[0],d=data[m].find(d=>d.id===id),c=d.cos.find(c=>c.key===row.key),a=data.amt[row.key]||{},sale=a[c.sales],p=data.px[row.key];
 const last=mi(d.month),raw=new Map(d.v.map((v,i)=>[last-d.v.length+1+i,v])),price=t=>p?p[1][t*3+2-mi(p[0])]??null:null,unit=m==='jp'||m==='ji'?1e3:1;
 const goods=t=>{const v=[0,1,2].map(k=>raw.get(t*3+k)),r=[rate(data.fx,CUR[m]||'USD',t),rate(data.fx,a.cur,t)];return v.some(x=>x==null)||r.includes(null)?null:(v[0]+v[1]+v[2])*unit/1e6/r[0]*r[1]};
 const end=Math.floor(Math.max(last,p?mi(p[0])+p[1].length-1:0)/3),rows=Array.from({length:COUNT},(_,i)=>{const t=end-COUNT+1+i,q=ql(t),now=price(t),old=price(t-4);
  return {t,q,item:goods(t),sales:sale?.[1][t-qi(sale[0])]??null,iy:d.item[q]??null,sy:c.comp[q]??null,px:now,py:now==null||!old?null:Math.round((now/old-1)*100)}});
 // 분기가 덜 찼으면 최근 석 달의 YoY 를 그 달 자리에 잇는다
 const part=(last+1)%3,tail=part?{at:Math.floor(last/3)-1+part/3,v:d.y3}:null;
 const both=[];for(let t=end;t>end-COUNT&&both.length<4;t--){const r=rows[t-end+COUNT-1];if(r.item!=null&&r.sales!=null)both.push(r)}
 const sum=k=>both.reduce((s,r)=>s+r[k],0),cover=both.length===4&&sum('sales')>0?sum('item')/sum('sales'):null;
 const line=p?p[1].map((v,i)=>[(mi(p[0])+i)/3-1/6-.5+1/3,v]).filter(([x,v])=>v>0&&x>=rows[0].t-.45):[];   // 달 말의 자리 — 분기 말은 막대 오른쪽 끝
 return {m,d,c,cur:a.cur||'',flow:wordOf(m,d),rows,tail,cover,line};
}
const money=(v,cur)=>cur==='JPY'?`${amount(v/1e3)} bil JPY`:cur==='KRW'?`${amount(v/100)}억원`:`${amount(v)} mil ${cur}`;
const priceText=v=>v>=100?Math.round(v).toLocaleString('ko-KR'):v.toFixed(1);
/** 회사가 길게 적는 사업부 이름은 줄인다. 어느 매출인지는 늘 적는다. */
export const saleName=c=>`${(c.sales||'전사').replace(/부문$|사업부$| 사업$|비즈니스$/,'').replace(/^EMEA\((.+)\)$/,'$1').replace('크리에이션 관련 기기&서비스','크리에이션 기기')} 매출`;
export const corr=r=>r>=.95?r.toFixed(2):r.toFixed(1);
export const share=v=>v==null?'':v>=2?`${amount(v)}배`:v<.01?'1% 미만':`${Math.round(v*100)}%`;

const n1=v=>(+v).toFixed(1),line=(pts,color,w)=>pts.length>1?`<polyline fill="none" stroke="${color}" stroke-width="${w}" stroke-linejoin="round" stroke-linecap="round" points="${pts.map(p=>p.map(n1).join(',')).join(' ')}"/>`:'',dot=(p,r,color)=>`<circle cx="${n1(p[0])}" cy="${n1(p[1])}" r="${r}" fill="${color}"/>`;
/** 선 끝 이름들이 서로 닿지 않게 벌린다. y 는 묶음의 한가운데, n 은 줄 수(없으면 한 줄). */
export function spread(list,gap,top,bottom){
 const a=list.toSorted((p,q)=>p.y-q.y),half=x=>(x.n||1)*gap/2,need=i=>half(a[i-1])+half(a[i]);
 for(let k=0;k<60;k++)for(let i=1;i<a.length;i++){const d=need(i)-(a[i].y-a[i-1].y);if(d>0){a[i].y+=d/2;a[i-1].y-=d/2}}
 for(let i=0;i<a.length;i++)a[i].y=Math.max(a[i].y,i?a[i-1].y+need(i):top+half(a[i])-gap/2);
 for(let i=a.length-1;i>=0;i--)a[i].y=Math.min(a[i].y,i<a.length-1?a[i+1].y-need(i+1):bottom-half(a[i])+gap/2);
 return a;
}
/** 글자 폭 어림(글자 크기 1 기준). */
const wide=t=>[...t].reduce((a,c)=>a+(/[가-힣]/.test(c)?.92:/[ ,.·()]/.test(c)?.32:/[A-Z&%+]/.test(c)?.74:.62),0);
/** 어느 매출인지를 선 옆에 그대로 적는다 — 한 줄에 안 들어가면 낱말에서 끊어 두 줄로. */
export function saleLines(c,room,size){
 const t=saleName(c);if(wide(t)*size<=room)return [t];
 const parts=t.split(/(?<=[ ·&(])/),cuts=parts.slice(1).map((_,i)=>[parts.slice(0,i+1).join('').trim(),parts.slice(i+1).join('').trim()]);
 return cuts.toSorted((a,b)=>Math.max(...a.map(wide))-Math.max(...b.map(wide)))[0]||[t];
}
/** 두 그림이 함께 쓰는 자리 — 가로는 늘 분기. */
export function stage(f,kind,{width,height,small,axis}){
 const size=small?17:19,left=kind==='yoy'?(small?46:52):small?46:4,right=small?106:136,top=8,bottom=height-(axis?28:8),step=(width-left-right)/COUNT,x=t=>left+(t-f.rows[0].t+.5)*step;
 let y,hi=0,lo=0;
 if(kind==='size'){hi=Math.max(...f.rows.flatMap(r=>[r.item||0,r.sales||0]))||1;y=v=>bottom-v/hi*(bottom-top)*.95}
 else{const cap=v=>Math.max(-60,Math.min(300,v)),v=[...f.rows.flatMap(r=>[r.iy,r.sy]),f.tail?.v].filter(v=>v!=null).map(cap);hi=Math.max(10,...v);lo=Math.min(0,...v);y=v=>top+6+(hi-cap(v))/(hi-lo)*(bottom-top-14)}
 const ps=f.line.map(p=>p[1]),a=Math.min(...ps),b=Math.max(...ps),floor=kind==='size'?bottom-(bottom-top)*.22:bottom-8,py=v=>floor-(b>a?Math.log(v/a)/Math.log(b/a):.5)*(floor-top-4);
 return {kind,width,height,size,left,right,top,bottom,step,x,y,py,hi,lo,axis,small};
}
/** 선·막대 끝의 이름. at 을 주면 그 분기의 값. */
export function labels(f,s,at){
 const r=at==null?null:f.rows[at],yoy=s.kind==='yoy',lastOf=k=>f.rows.findLast(r=>r[k]!=null),list=[],X=s.width-s.right+(s.small?6:9),room=s.right-(s.small?8:11),add=(text,y,color)=>{const t=[text].flat();list.push({t,n:t.length,y:y+s.size*.36,color})},name=saleLines(f.c,room,s.size);
 if(!r){
  const i=lastOf(yoy?'iy':'item'),l=lastOf(yoy?'sy':'sales'),p=f.line.at(-1);
  if(p)add('주가',s.py(p[1]),'#fff');
  if(l)add(yoy?[...name,pct(l.sy)]:name,yoy?s.y(l.sy):s.y(l.sales)+(i&&i.item>l.sales?s.size*.4:0),SALES);
  if(i||f.tail&&yoy){const v=yoy?f.tail?.v??i.iy:i.item;add(yoy?`${f.flow} ${pct(v)}`:f.flow,s.y(v),NAME)}
 }else{
  const iy=r.iy??(f.tail&&Math.ceil(f.tail.at)===r.t?f.tail.v:null);
  if(yoy){if(r.py!=null)add(`주가 ${pct(r.py)}`,s.py(r.px),'#fff');if(r.sy!=null)add([...name,pct(r.sy)],s.y(r.sy),SALES);if(iy!=null)add(`${f.flow} ${pct(iy)}`,s.y(iy),NAME)}
  else{if(r.px!=null)add(priceText(r.px),s.py(r.px),'#fff');if(r.sales!=null)add([...name,money(r.sales,f.cur)],s.y(r.sales),SALES);if(r.item!=null)add(money(r.item,f.cur),s.y(r.item),NAME)}
 }
 return spread(list,s.size+4,s.top+s.size*.8,s.bottom).map(l=>l.t.map((t,k)=>`<text x="${X}" y="${n1(l.y+(k-(l.n-1)/2)*(s.size+4))}" font-size="${n1(Math.min(s.size,room/wide(t)))}" class="v" style="fill:${l.color}">${esc(t)}</text>`).join('')).join('')+
  (r?`<line x1="${n1(s.x(r.t))}" x2="${n1(s.x(r.t))}" y1="${s.top}" y2="${s.bottom}" stroke="#FFB020" stroke-width="1.500"/>`+(s.axis?`<rect x="${n1(s.x(r.t)-36)}" y="${s.bottom+4}" width="72" height="22" fill="#18212a"/><text x="${n1(s.x(r.t))}" y="${s.bottom+20}" text-anchor="middle" font-size="16" class="v" style="fill:#FFB020">${r.q}</text>`:''):'');
}
const open=(f,s,name)=>`<svg class="il" viewBox="0 0 ${s.width} ${s.height}" width="${s.width}" height="${s.height}" data-kind="${s.kind}" data-left="${n1(s.left)}" data-step="${s.step.toFixed(3)}" role="img" aria-label="${esc(name)}">`;
const axisOf=(f,s)=>s.axis?f.rows.filter(r=>r.t%4===0).map(r=>`<text x="${n1(s.x(r.t))}" y="${s.bottom+20}" text-anchor="middle" font-size="${s.small?14:15}" class="q" style="fill:${MUTE}">${r.q}</text>`).join(''):'';
/** 규모 — 매출 막대 안에 수출입 막대를 같은 눈금으로. 주가는 그 위에 겹친다(로그 눈금). */
export function sizeSvg(f,s,name){
 const li=f.rows.findLastIndex(r=>r.item!=null),ls=f.rows.findLastIndex(r=>r.sales!=null),gap=s.small?2:4,inset=s.small?2.5:5,bar=(v,t,w,color,o)=>`<rect x="${n1(s.x(t)-w/2)}" y="${n1(s.y(v))}" width="${n1(w)}" height="${n1(Math.max(1,s.bottom-s.y(v)))}" fill="${color}"${o===1?'':` opacity="${o}"`}/>`,w=s.step-gap;
 const pts=f.line.map(([t,v])=>[s.x(t),s.py(v)]);
 return open(f,s,name)+f.rows.map((r,i)=>(r.sales==null?'':bar(r.sales,r.t,w,SALES,i===ls?1:.6))+(r.item==null?'':bar(r.item,r.t,w-inset*2,ITEM,i===li?1:.88))).join('')+
  line(pts,'#18212a',s.small?6.5:8)+line(pts,'#fff',s.small?2.6:3.2)+(pts.length?dot(pts.at(-1),s.small?4:5,'#fff'):'')+axisOf(f,s)+`<g class="lb">${labels(f,s)}</g></svg>`;
}
/** YoY — 수출입과 매출의 전년비를 한 눈금에. 주가는 흐름만 가늘게. */
export function yoySvg(f,s,name){
 const span=s.hi-s.lo,by=span>400?200:span>170?100:span>60?40:span>25?20:10,marks=[];for(let k=Math.ceil(s.lo/by)*by;k<=s.hi;k+=by)marks.push(k);
 const own=k=>f.rows.filter(r=>r[k]!=null).map(r=>[s.x(r.t),s.y(r[k])]),goods=own('iy');if(f.tail)goods.push([s.x(f.tail.at),s.y(f.tail.v)]);
 const draw=(p,c)=>line(p,c,s.small?3.6:4.4)+(p.length?dot(p.at(-1),s.small?5.5:6.5,c):'');
 return open(f,s,name)+marks.map(k=>`<line x1="${s.left}" x2="${s.width-s.right}" y1="${n1(s.y(k))}" y2="${n1(s.y(k))}" stroke="${k?'#26333e':'#5a6b78'}"/><text x="${s.left-6}" y="${n1(s.y(k)+5)}" text-anchor="end" font-size="${s.small?12.5:13.5}" class="q" style="fill:#8b9aa6">${k?pct(k):0}</text>`).join('')+
  line(f.line.map(([t,v])=>[s.x(t),s.py(v)]),'#fff',s.small?1.9:2.3)+draw(own('sy'),SALES)+draw(goods,ITEM)+axisOf(f,s)+`<g class="lb">${labels(f,s)}</g></svg>`;
}
/** 그림 두 장의 크기. mode: row(나란히) · stack(위아래). */
export const stages=(f,box)=>[stage(f,'size',{width:box.width,height:box.size,small:box.small,axis:!box.stack}),stage(f,'yoy',{width:box.width,height:box.yoy,small:box.small,axis:true})];
export function cardHtml(row,data,on,box,badge=false){
 const f=flowOf(row,data,on),{d,c,flow}=f,[a,b]=stages(f,box),state=STATES.find(s=>s[0]===row.state),name=d.route?.[2]||d.name,title=`${row.co} ${name} ${flow}`;
 const chips=row.ev.length>1?`<div class="tkf" role="group" aria-label="${esc(row.co)} 관련 수출입">${row.ev.map(([m,id],i)=>{const d=data[m].find(d=>d.id===id),r=d.route;return `<button type="button" data-line="${i}" aria-pressed="${i===on}">${r?`${placeHtml(r[0],14,true)}<u>→</u>${placeHtml(r[1],14,true)}`:''}<b>${esc(r?.[2]||d.name)}</b><strong class="${tone(d.y3)}">${pct(d.y3)}</strong></button>`}).join('')}</div>`:'';
 return `<article class="tk" data-key="${esc(row.key)}"><div class="tki"><header>${flag(nation(row.key),22)}<a href="../?co=${encodeURIComponent(row.key)}">${esc(row.co)}</a><small>${esc(tick(row.key))}</small>${badge&&state?`<em style="--z:${state[2]}">${state[1]}</em>`:''}</header>`+
  `<p class="tkr">${d.route?`${placeHtml(d.route[0],19)}<u>→</u>${placeHtml(d.route[1],19)}`:''}<b>${esc(name)}</b></p>`+
  `<p class="tkn${+corr(c.r)>=.7?'':' lo'}"><b>${corr(c.r)}</b><span>상관</span></p>${row.lead&&c.lead?'<p class="tkl">매출보다 1개 분기 선행</p>':''}`+
  (f.cover==null?'':`<p class="tks"><b>${share(f.cover)}</b><span>${esc(saleName(c))} 대비 ${flow}</span></p>`)+`</div>`+
  `<div class="tkc">${sizeSvg(f,a,`${title} 규모`)}</div><div class="tkc">${yoySvg(f,b,`${title} YoY`)}</div>${chips}</article>`;
}
export const tabsHtml=(rows,on,sec)=>STATES.map(([s,n,color])=>`<button type="button" data-state="${s}" aria-pressed="${s===on}" style="--z:${color}">${n} <b>${rows.filter(r=>inState(r,s)&&inSector(r,sec)).length}</b></button>`).join('');
export const sectorsHtml=(rows,on,state)=>['',...SECTORS,...APART].map(s=>`<button type="button" data-sec="${s}" aria-pressed="${s===on}">${s||'AI·원자재 제외'} <b>${rows.filter(r=>inState(r,state)&&inSector(r,s)).length}</b></button>`).join('');
export const find=(rows,text)=>{const q=text.trim().toLowerCase().replace(/\s/g,'');return q?rows.filter(r=>r.co.toLowerCase().replace(/\s/g,'').includes(q)||r.key.slice(3).toLowerCase()===q):null};
/** 폰(600px 이하)은 위아래, 그 위로는 나란히. INFO 는 board.css 의 .tk 첫 칸과 같다. */
export const INFO=300,boxOf=(width,screen)=>screen<=600?{stack:true,small:true,width:width-26,size:190,yoy:215}:screen<=1100?{small:true,width:Math.floor((width-42-16)/2),size:250,yoy:250}:{width:Math.floor((width-42-INFO-40)/2),size:270,yoy:270};

export async function mountPicks(el,{path,rates,input}){
 let data,state=3,sec='',more=0,deck=[];const chosen=new Map(),$=s=>el.querySelector(s);
 try{const [doc,fx]=await Promise.all([loadJson(path,d=>Array.isArray(d?.co)&&d.co.length&&d.px&&d.amt),loadJson(rates,d=>d?.rates?.JPY).catch(()=>null)]);data={...doc,fx:fx?.rates}}catch{el.innerHTML='<p class="warn" role="status">자료를 불러오지 못했습니다. 새로고침해 주세요.</p>';return}
 const last=Object.keys(FLOW).flatMap(m=>(data[m]||[]).map(d=>d.month)).sort().at(-1);
 el.innerHTML=`<div class="ih"><h1>수출입으로 본 종목</h1><i>${+last.slice(0,4)}년 ${+last.slice(5)}월까지</i></div><div class="izt" role="group" aria-label="판정"></div><div class="pse" role="group" aria-label="업종"></div><div class="tkh" aria-hidden="true"><b>규모</b><b>YoY</b></div><div class="tks0"></div><div class="izm"></div>`;
 const list=$('.tks0'),box=()=>boxOf(list.clientWidth,innerWidth),hits=()=>find(data.co,input?.value||'');
 const draw=()=>{const found=hits(),rows=found||data.co.filter(r=>inState(r,state)&&inSector(r,sec)),size=box(),show=(size.stack?5:8)*(more+1);deck=rows.slice(0,show);
  $('.izt').innerHTML=tabsHtml(data.co,found?null:state,sec);$('.pse').innerHTML=sectorsHtml(data.co,found?null:sec,state);$('.tkh').hidden=!rows.length;
  list.innerHTML=deck.map(r=>cardHtml(r,data,chosen.get(r.key)||0,size,!!found||state===9)).join('')||'<p class="izo">해당 종목 없음</p>';
  $('.izm').innerHTML=rows.length>show?`<button type="button" data-more>더 보기 <b>${rows.length-show}</b></button>`:''};
 const again=(key,focus)=>{const card=[...list.children].find(c=>c.dataset.key===key),hold=document.createElement('div');hold.innerHTML=cardHtml(deck.find(r=>r.key===key),data,chosen.get(key)||0,box(),!!hits()||state===9);const next=hold.firstElementChild;card.replaceWith(next);next.querySelector(`[data-line="${focus}"]`)?.focus({preventScroll:true})};
 el.addEventListener('click',e=>{const t=e.target.closest('[data-state],[data-sec],[data-more],[data-line]');if(!t)return;
  if(t.dataset.line!=null){const key=t.closest('[data-key]').dataset.key;chosen.set(key,+t.dataset.line);return again(key,t.dataset.line)}
  if(t.dataset.more!=null)more++;else{if(input)input.value='';more=0;if(t.dataset.state!=null)state=+t.dataset.state;else sec=t.dataset.sec}
  draw();if(t.dataset.state!=null)$(`[data-state="${state}"]`)?.focus({preventScroll:true});else if(t.dataset.sec!=null)$(`[data-sec="${sec}"]`)?.focus({preventScroll:true})});
 // 한 그림에서 짚은 분기를 두 그림에 함께 보인다
 let held=null;const point=(card,at)=>{const row=deck.find(r=>r.key===card.dataset.key);if(!row)return;const f=flowOf(row,data,chosen.get(row.key)||0);stages(f,box()).forEach(s=>{card.querySelector(`svg[data-kind="${s.kind}"] .lb`).innerHTML=labels(f,s,at)})};
 const drop=()=>{if(held&&el.contains(held.card))point(held.card);held=null};
 const over=e=>{const svg=e.target.closest?.('svg[data-kind]');if(!svg)return drop();const s=svg.dataset,card=svg.closest('[data-key]'),at=Math.max(0,Math.min(COUNT-1,Math.floor((e.clientX-svg.getBoundingClientRect().left-s.left)/s.step)));if(held?.card===card&&held.at===at)return;if(held&&held.card!==card)drop();held={card,at};point(card,at)};
 el.addEventListener('pointermove',over);el.addEventListener('pointerdown',over);el.addEventListener('pointerleave',drop);
 input?.addEventListener('input',()=>{more=0;draw()});
 addEventListener('resize',(()=>{let t=0,w=innerWidth;return ()=>{if(innerWidth===w)return;w=innerWidth;clearTimeout(t);t=setTimeout(draw,120)}})());
 draw();
}
