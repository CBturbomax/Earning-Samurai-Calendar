/* 수출입 한 화면 — 회사마다 가장 잘 맞는 수출입을 그 회사 매출·주가와 한 차트(trade-shared/tape.mjs)에 겹친다.
   무엇을 먼저 보일지(ev 순서)와 갈래(state·lead)는 japan-exports/scripts/insight.py 의 verdicts() 가 정한다. */
import {esc,pct,tone} from '../trade-shared/chart.mjs?v=20261228h';
import {loadJson} from '../trade-shared/load.mjs?v=20261228h';
import {FLOW,wordOf,tapeOf,tapeBox,tapeSvg,headHtml,mountTapes} from '../trade-shared/tape.mjs?v=20261228h';
import {placeHtml} from './flags.mjs?v=20261228h';
import {strongRows,strongHtml} from './strong.mjs?v=20261228h';
import {turnRows,turnsHtml} from './turns.mjs?v=20261228h';
export const STATES=[[3,'모두 강함','#ff5c5c'],[1,'엇갈림','#FFB020'],[0,'모두 꺾임','#4c9aff'],[9,'매출에 선행','#8FD3C1']];
/** 시장이 이미 다 아는 AI·반도체 하드웨어와, 시세를 따라가는 원자재는 처음 화면에서 뺀다. */
export const SECTORS=['소비재','의료·바이오','자동차','산업재'],APART=['에너지·원자재','AI·반도체'];
export const inSector=(row,sec)=>sec?row.sec===sec:SECTORS.includes(row.sec);
export const inState=(row,s)=>s===9?!!row.lead:row.state===s;
/** 회사 한 곳의 on 번째 수출입. */
export function pairOf(row,data,on=0){const [m,id]=row.ev[on]||row.ev[0],d=data[m].find(d=>d.id===id),c=d.cos.find(c=>c.key===row.key);return {m,d,c:{...c,co:row.co},flow:wordOf(m,d)}}
export function cardHtml(row,data,on,box,state={}){
 const pair=pairOf(row,data,on),z=state.z||tapeOf(pair,data);
 const chips=row.ev.length>1?`<div class="tkf" role="group" aria-label="${esc(row.co)} 관련 수출입">${row.ev.map(([m,id],i)=>{const d=data[m].find(d=>d.id===id),r=d.route;return `<button type="button" data-line="${i}" aria-pressed="${i===on}">${r?`${placeHtml(r[0],14,true)}<u>→</u>${placeHtml(r[1],14,true)}`:''}<b>${esc(r?.[2]||d.name)}</b><strong class="${tone(d.y3)}">${pct(d.y3)}</strong></button>`}).join('')}</div>`:'';
 return `<article class="tk" data-key="${esc(row.key)}">${headHtml(pair)}<div class="tpb" data-tape="${esc(row.key)}">${tapeSvg(z,box,state.span,`${row.co} ${pair.d.route?.[2]||pair.d.name} ${pair.flow} · 매출 · 주가`)}</div>${chips}</article>`;
}
export const tabsHtml=(rows,on,sec)=>STATES.map(([s,n,color])=>`<button type="button" data-state="${s}" aria-pressed="${s===on}" style="--z:${color}">${n} <b>${rows.filter(r=>inState(r,s)&&inSector(r,sec)).length}</b></button>`).join('');
export const sectorsHtml=on=>['',...SECTORS,...APART].map(s=>`<button type="button" data-sec="${s}" aria-pressed="${s===on}">${s||'AI·원자재 제외'}</button>`).join('');
export const find=(rows,text)=>{const q=text.trim().toLowerCase().replace(/\s/g,'');return q?rows.filter(r=>r.co.toLowerCase().replace(/\s/g,'').includes(q)||r.key.slice(3).toLowerCase()===q):null};
export async function mountPicks(el,{path,rates,input}){
 let data,turns=[],strong=[],open=null,grow={},state=3,sec='',more=0,deck=[];const chosen=new Map(),tapes=new Map(),$=s=>el.querySelector(s);
 try{const [doc,fx]=await Promise.all([loadJson(path,d=>Array.isArray(d?.co)&&d.co.length&&d.px&&d.amt),loadJson(rates,d=>d?.rates?.JPY)]);data={...doc,fx:fx.rates};turns=turnRows(data);strong=strongRows(data)}catch{el.innerHTML='<p class="warn" role="status">자료를 불러오지 못했습니다. 새로고침해 주세요.</p>';return}
 const last=Object.keys(FLOW).flatMap(m=>(data[m]||[]).map(d=>d.month)).sort().at(-1);
 el.innerHTML=`<div class="ih"><h1>수출입으로 본 종목</h1><i>${+last.slice(0,4)}년 ${+last.slice(5)}월까지</i></div><div class="pse" role="group" aria-label="업종"></div><div class="tnw"></div><div class="izt" role="group" aria-label="판정"></div><div class="tks0"></div><div class="izm"></div>`;
 const list=$('.tks0'),box=()=>tapeBox(list.clientWidth-(innerWidth<=600?28:46),innerWidth);
 const card=row=>{const on=chosen.get(row.key)||0,t=tapes.get(row.key),keep=t?.on===on?t:{on,z:tapeOf(pairOf(row,data,on),data),span:null,past:[]};keep.box=box();tapes.set(row.key,keep);return cardHtml(row,data,on,keep.box,keep)};
 const top=()=>{const seen=a=>input?.value.trim()?[]:a.filter(t=>inSector(t,sec)),shown=seen(turns),best=seen(strong),big=open&&{at:open.at,html:card(data.co.find(r=>r.key===open.key))};$('.tnw').innerHTML=strongHtml(best,data,grow.s||0,big)+turnsHtml(shown,innerWidth<=600,grow,big,innerWidth<=1000)+(shown.length||best.length?'<h2 class="tnh">종목별 차트</h2>':'')};
 const draw=()=>{const found=find(data.co,input?.value||''),rows=found||data.co.filter(r=>inState(r,state)&&inSector(r,sec)),show=5*(more+1);deck=rows.slice(0,show);
  $('.izt').innerHTML=tabsHtml(data.co,found?null:state,sec);$('.pse').innerHTML=sectorsHtml(found?null:sec);
  list.innerHTML=deck.map(card).join('')||'<p class="izo">해당 종목 없음</p>';
  $('.izm').innerHTML=rows.length>show?`<button type="button" data-more>더 보기 <b>${rows.length-show}</b></button>`:''};
 const again=(old,focus)=>{const hold=document.createElement('div');hold.innerHTML=card(data.co.find(r=>r.key===old.dataset.key));const next=hold.firstElementChild;old.replaceWith(next);next.querySelector(`[data-line="${focus}"]`)?.focus({preventScroll:true})};
 // 맨 위 그림에서 회사를 누르면 그 자리 아래에 큰 차트가 열리고, 다시 누르면 닫힌다
 const pick=t=>{const {open:key,at}=t.dataset,same=open?.key===key&&open.at===at;open=same?null:{key,at};if(!same){chosen.set(key,Math.max(0,data.co.find(r=>r.key===key).ev.findIndex(e=>e[1]===(at[0]==='s'?strong:turns).find(r=>r.key===key).ev[1])));tapes.delete(key)}top();if(open)$(`[data-slot="${at}"]`).scrollIntoView({block:'nearest',behavior:'smooth'})};
 el.addEventListener('click',e=>{const t=e.target.closest('[data-state],[data-sec],[data-more],[data-line],[data-open],[data-grow]');if(!t)return;
  if(t.dataset.open!=null)return pick(t);
  if(t.dataset.grow!=null){grow[t.dataset.grow]=(grow[t.dataset.grow]||0)+(t.dataset.grow==='s'?1:2);return top()}
  if(t.dataset.line!=null){const own=t.closest('[data-key]');chosen.set(own.dataset.key,+t.dataset.line);return again(own,t.dataset.line)}
  if(t.dataset.more!=null)more++;else{if(input)input.value='';more=0;if(t.dataset.state!=null)state=+t.dataset.state;else{sec=t.dataset.sec;open=null;grow={}}top()}
  draw();if(t.dataset.state!=null)$(`[data-state="${state}"]`)?.focus({preventScroll:true});else if(t.dataset.sec!=null)$(`[data-sec="${sec}"]`)?.focus({preventScroll:true})});
 el.addEventListener('keydown',e=>{const t=(e.key==='Enter'||e.key===' ')&&e.target.closest('[data-open]');if(t&&e.target===t){e.preventDefault();pick(t)}});
 mountTapes(el,node=>tapes.get(node.dataset.tape));
 input?.addEventListener('input',()=>{more=0;top();draw()});
 addEventListener('resize',(()=>{let t=0,w=innerWidth;return ()=>{if(innerWidth===w)return;w=innerWidth;clearTimeout(t);t=setTimeout(()=>{top();draw()},120)}})());
 top();draw();
}
