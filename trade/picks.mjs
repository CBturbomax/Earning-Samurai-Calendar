/* 수출입 한 화면 — 회사마다 관련된 나라·품목·매출·영업이익을 한 카드에 모아, 모두 같은 쪽을 가리키는 종목부터 보여 준다.
   판정(co)은 japan-exports/scripts/insight.py 의 verdicts() 가 한다. 여기서는 그리기만 한다. */
import {esc,pct,tone} from '../trade-shared/chart.mjs?v=20261227g';
import {loadJson} from '../trade-shared/load.mjs?v=20261227g';
import {trio,trioSvg,trioNow,routeHtml,linksHtml,shift} from '../trade-shared/insight.mjs?v=20261227g';
export const FLOW={jp:'수출',ex:'수출',ee:'수출',sx:'수출',kx:'수출',ji:'수입',im:'수입',ei:'수입',si:'수입'};
export const UNIT={jp:'bil JPY',ji:'bil JPY',ee:'mil EUR',ei:'mil EUR',ex:'mil USD',im:'mil USD',sx:'mil USD',si:'mil USD',kx:'mil USD'};
export const STATES=[[3,'모두 강함','#ff5c5c'],[1,'엇갈림','#FFB020'],[0,'모두 꺾임','#4c9aff']];
/** 시장이 이미 다 아는 AI·반도체 하드웨어와, 시세를 따라가는 원자재는 처음 화면에서 뺀다. */
export const SECTORS=['소비재','의료·바이오','자동차','산업재'],APART=['에너지·원자재','AI·반도체'];
export const inSector=(row,sec)=>sec?row.sec===sec:SECTORS.includes(row.sec);
const qi=q=>+q.slice(2)*4+ +q[0]-1,ql=t=>`${t%4+1}Q${String(Math.floor(t/4)).padStart(2,'0')}`;

/** 회사 한 곳의 지표 줄 — 품목들(석 달 합 YoY, 달마다) · 견준 매출 · 영업이익(분기 YoY). */
export function linesOf(row,data,on=0){
 const found=row.ev.map(([m,id,mark])=>{const d=data[m].find(d=>d.id===id);return {m,d,mark,c:d.cos.find(c=>c.key===row.key)}}),{c}=found[on]||found[0];
 const items=found.map(({m,d,mark})=>{const sum=i=>{const s=d.v.slice(i-2,i+1);return i<2||s.some(v=>v==null)?null:s[0]+s[1]+s[2]};
  return {kind:'item',m,id:d.id,mark,name:d.route?.[2]||d.name,route:d.route,v:d.y3,to:d.to||[],bars:d.v.map((_,i)=>{const a=sum(i),b=sum(i-12);return [shift(d.month,i+1-d.v.length),a==null||!b?null:Math.round((a/b-1)*100)]}).slice(-24)}});
 const quarters=Object.keys(c.comp).sort((a,b)=>qi(a)-qi(b)),op=data.amt[row.key]?.op;
 const sale={kind:'sales',name:c.sales?`${c.sales} 매출`:'전사 매출',v:c.comp[quarters.at(-1)],when:quarters.at(-1),bars:quarters.slice(-8).map(q=>[q,c.comp[q]])};
 const profit=op&&{kind:'op',name:'영업이익',bars:op[1].map((v,i)=>[ql(qi(op[0])+i),v==null||!(op[1][i-4]>0)?null:Math.round((v/op[1][i-4]-1)*100),v]).slice(-8)};
 if(profit){const [q,v,raw]=profit.bars.at(-1),old=op[1].at(-5);profit.v=v;profit.when=q;if(v==null&&raw!=null&&old!=null)profit.text=raw>0?'흑자 전환':raw>old?'적자 축소':'적자'}
 return {found,items,rest:[sale,...(profit?[profit]:[])]};
}
/** 작은 막대 — 위 빨강 증가, 아래 파랑 감소. 큰 값은 눌러 그린다(제곱근). */
export function stripSvg(bars,width=150,height=34){
 const vals=bars.map(b=>b[1]),f=v=>Math.sign(v)*Math.sqrt(Math.min(200,Math.abs(v))),up=Math.max(0,...vals.filter(v=>v!=null).map(f)),dn=Math.min(0,...vals.filter(v=>v!=null).map(f)),y=v=>(up-v)/(up-dn||1)*(height-2)+1,step=width/bars.length,zero=y(0);
 return `<svg viewBox="0 0 ${width} ${height}" width="${width}" height="${height}" aria-hidden="true"><line x1="0" x2="${width}" y1="${zero.toFixed(1)}" y2="${zero.toFixed(1)}" stroke="#4a5a67"/>${bars.map(([,v],i)=>v==null?'':`<rect x="${(i*step+.6).toFixed(1)}" width="${(step-1.2).toFixed(1)}" y="${Math.min(zero,y(f(v))).toFixed(1)}" height="${Math.max(1,Math.abs(y(f(v))-zero)).toFixed(1)}" fill="${v>=0?'#ff5c5c':'#4c9aff'}"${i===bars.length-1?'':' opacity=".62"'}/>`).join('')}</svg>`;
}
const MAX=5;
export function cardHtml(row,data,on,{width,height},badge=true){
 const {found,items,rest}=linesOf(row,data,on),{m,d,c}=found[on],t=trio(d,c,data),price=data.px[row.key]?.[2]??null,state=STATES.find(s=>s[0]===row.state),flow=FLOW[m];
 const line=(l,i)=>`<${l.kind==='item'?`button type="button" data-line="${i}" aria-pressed="${i===on}"`:'div'} class="pl"><span>${l.kind==='item'?`${routeHtml(l)} <b>${esc(l.name)}</b>`:`<b>${esc(l.name)}</b> <small>${l.when}</small>`}</span>${stripSvg(l.bars)}<strong class="${l.text?'':tone(l.v)}">${l.text||pct(l.v)}</strong></${l.kind==='item'?'button':'div'}>`+
  (l.to?.length?`<p class="pt">${l.to.map(([n,v])=>`<span>${n} <b class="${tone(v)}">${pct(v)}</b></span>`).join('')}</p>`:'');
 return `<article data-key="${esc(row.key)}"><header><a href="../?co=${encodeURIComponent(row.key)}">${esc(row.co)}</a><small>${esc(row.sec)}</small>${badge?`<em style="--z:${state[2]}">${state[1]}</em>`:''}</header><div class="izv">${trioNow({d,c,price},t,flow,UNIT[m])}</div>`+
  `${trioSvg(t,{width,height,flow,label:`${row.co} ${d.name} ${flow} · 매출 · 주가`})}<div class="izr">${linksHtml(c,flow)}</div><div class="pls">${items.slice(0,MAX).map(line).join('')}${rest.map(line).join('')}</div></article>`;
}
export const tabsHtml=(rows,on,sec)=>STATES.map(([s,n,color])=>`<button type="button" data-state="${s}" aria-pressed="${s===on}" style="--z:${color}">${n} <b>${rows.filter(r=>r.state===s&&inSector(r,sec)).length}</b></button>`).join('');
export const sectorsHtml=(rows,on,state)=>['',...SECTORS,...APART].map(s=>`<button type="button" data-sec="${s}" aria-pressed="${s===on}">${s||'AI·원자재 제외'} <b>${rows.filter(r=>r.state===state&&inSector(r,s)).length}</b></button>`).join('');
export const find=(rows,text)=>{const q=text.trim().toLowerCase().replace(/\s/g,'');return q?rows.filter(r=>r.co.toLowerCase().replace(/\s/g,'').includes(q)||r.key.slice(3).toLowerCase()===q):null};

export async function mountPicks(el,{path,input}){
 let data,state=3,sec='',more=0,deck=[];const line=new Map(),$=s=>el.querySelector(s);
 try{data=await loadJson(path,d=>Array.isArray(d?.co)&&d.co.length&&d.px&&d.amt)}catch{el.innerHTML='<p class="warn" role="status">자료를 불러오지 못했습니다. 새로고침해 주세요.</p>';return}
 const months=Object.keys(FLOW).flatMap(m=>(data[m]||[]).map(d=>d.month)).sort(),last=months.at(-1);
 el.innerHTML=`<div class="ih"><h1>수출입으로 본 종목</h1><i>${+last.slice(0,4)}년 ${+last.slice(5)}월까지 · 3개월 YoY</i></div><div class="izt" role="group" aria-label="판정"></div><div class="pse" role="group" aria-label="업종"></div><div class="iz"></div><div class="izm"></div>`;
 const size=()=>{const w=$('.iz').clientWidth,n=innerWidth>=1120?3:innerWidth>=760?2:1;return {n,width:Math.floor((w-(n-1)*18)/n)-36,height:n===1?230:250}};
 const draw=()=>{const hits=find(data.co,input?.value||''),rows=hits||data.co.filter(r=>r.state===state&&inSector(r,sec)),box=size(),show=(box.n===1?4:box.n*3)*(more+1);deck=rows.slice(0,show);
  $('.izt').innerHTML=tabsHtml(data.co,hits?null:state,sec);$('.pse').innerHTML=sectorsHtml(data.co,hits?null:sec,state);
  $('.iz').innerHTML=deck.map(r=>cardHtml(r,data,line.get(r.key)||0,box,!!hits)).join('')||'<p class="izo">해당 종목 없음</p>';
  $('.izm').innerHTML=rows.length>show?`<button type="button" data-more>더 보기 <b>${rows.length-show}</b></button>`:''};
 const again=(key,focus)=>{const card=$(`[data-key="${key}"]`),box=document.createElement('div');box.innerHTML=cardHtml(deck.find(r=>r.key===key),data,line.get(key)||0,size(),!!find(data.co,input?.value||''));card.replaceWith(box.firstElementChild);if(focus!=null)$(`[data-key="${key}"] [data-line="${focus}"]`)?.focus({preventScroll:true})};
 el.addEventListener('click',e=>{const t=e.target.closest('[data-state],[data-sec],[data-more],[data-line]');if(!t)return;
  if(t.dataset.line!=null){const key=t.closest('[data-key]').dataset.key;line.set(key,+t.dataset.line);return again(key,t.dataset.line)}
  if(t.dataset.more!=null)more++;else{if(input)input.value='';more=0;if(t.dataset.state!=null)state=+t.dataset.state;else sec=t.dataset.sec}
  draw();if(t.dataset.state!=null)$(`[data-state="${state}"]`)?.focus({preventScroll:true});else if(t.dataset.sec!=null)$(`[data-sec="${sec}"]`)?.focus({preventScroll:true})});
 let held=null;const point=(card,at)=>{const row=deck.find(r=>r.key===card.dataset.key),{found}=linesOf(row,data),{m,d,c}=found[line.get(row.key)||0],t=trio(d,c,data),cur=card.querySelector('.cur'),s=cur.ownerSVGElement.dataset,price=data.px[row.key]?.[2]??null;
  card.querySelector('.izv').innerHTML=trioNow({d,c,price},t,FLOW[m],UNIT[m],at);cur.setAttribute('visibility',at==null?'hidden':'visible');if(at!=null){const x=+s.left+at*s.step;cur.setAttribute('x1',x);cur.setAttribute('x2',x)}};
 const drop=()=>{if(held&&el.contains(held.card))point(held.card);held=null};
 el.addEventListener('pointermove',e=>{const svg=e.target.closest?.('.iz svg[data-n]');if(!svg)return drop();const s=svg.dataset,card=svg.closest('[data-key]'),at=Math.max(0,Math.min(s.n-1,Math.round((e.clientX-svg.getBoundingClientRect().left-s.left)/s.step)));if(held?.card===card&&held.at===at)return;if(held&&held.card!==card)drop();held={card,at};point(card,at)});
 el.addEventListener('pointerleave',drop);
 input?.addEventListener('input',()=>{more=0;draw()});
 addEventListener('resize',(()=>{let t=0,w=innerWidth;return ()=>{if(innerWidth===w)return;w=innerWidth;clearTimeout(t);t=setTimeout(draw,120)}})());
 draw();document.fonts?.ready?.then(draw);
}
