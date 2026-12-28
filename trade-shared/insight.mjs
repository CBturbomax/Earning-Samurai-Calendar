/* 화면 맨 위 「수출과 관련 종목」 — 종목 카드 · 품목 목록 · 고른 품목과 회사. 차트는 모두 tape.mjs 한 가지다.
   자료는 japan-exports/scripts/insight.py 가 만든다. 위쪽은 글자(HTML)만 만드는 함수, 맨 아래 mountInsight() 만 화면을 만진다. */
import {esc,pct,tone} from './chart.mjs?v=20261228f';
import {loadJson} from './load.mjs?v=20261228f';
import {saleName as named,corr,tapeOf,tapeBox,tapeSvg,headHtml,mountTapes} from './tape.mjs?v=20261228f';
const GOLD='#FFB020',SALES='#E0702F';
/** 회사 색 — 목록 순서(상관관계 높은 순)대로 고정. */
export const COLORS=[SALES,GOLD,'#8FD3C1','#B79CED','#E59BB8','#9fb0bd'];
const TONE={가속:'#ff5c5c',강세:'#ff8f6b',회복:'#FFB020',보합:'#c3ced7',둔화:'#6fb1ff',부진:'#4c9aff'};
export const shift=(m,n)=>{const t=+m.slice(0,4)*12+ +m.slice(5)-1+n;return `${Math.floor(t/12)}-${String(t%12+1).padStart(2,'0')}`};
export const gap=(a,b)=>(+b.slice(0,4)-+a.slice(0,4))*12+ +b.slice(5)-+a.slice(5);
/** 종목 네 갈래 — 수출입이 강한지 꺾였는지 × 주가가 석 달 동안 올랐는지. 회사마다 상관이 가장 높은 품목 하나로 가른다. */
export const ZONES=[['둘 다 좋음','#ff5c5c'],['주가만 약세',GOLD],['주의','#ff8a3d'],['둘 다 약세','#4c9aff']];
const STRONG=['가속','강세','회복'],WEAK=['둔화','부진'];
const newest=list=>list.map(d=>d.month).sort().at(-1);
/** 발표가 다른 품목보다 넉 달 넘게 늦은 나라(태국)는 지금 상황을 말해 주지 못하므로 네 칸·강한/꺾인 목록에서 뺀다. 상관 목록에는 달을 붙여 남긴다. */
export const fresh=list=>{const m=newest(list);return list.filter(d=>gap(d.month,m)<=4)};
export function zones(list,px,min=.7){
 const best=new Map(),out=[[],[],[],[]],every=[];
 for(const d of fresh(list))if(!d.raw)for(const c of d.cos)if(c.r>=min&&px[c.key]?.[2]!=null&&c.r>(best.get(c.key)?.c.r??0))best.set(c.key,{d,c});
 for(const {d,c} of best.values()){
  const good=STRONG.includes(d.sig)&&d.y3>=5,price=px[c.key][2],zone=!price||!good&&!WEAK.includes(d.sig)?-1:(good?0:2)+(price>0?0:1),row={d,c,price,zone,step:d.y3-d.was};
  every.push(row);if(zone>=0)out[zone].push(row);
 }
 // 강한 쪽은 더 좋아진 순, 꺾인 쪽은 더 많이 꺾인 순
 out.forEach((rows,i)=>rows.sort((a,b)=>i<2?b.step-a.step:a.step-b.step));
 // 전체는 수출입·매출·주가가 서로 가장 잘 맞는 순 — 주가까지 견줄 수 있는 종목이 먼저
 const score=({c})=>c.pi==null?c.r-2:(c.r+c.pi+(c.ps??c.pi))/3;
 return [every.sort((a,b)=>score(b)-score(a)),...out];
}
export const TABS=[['상관관계 높은 순',GOLD],...ZONES];
export const tabsHtml=(sets,on)=>TABS.map(([name,color],i)=>`<button type="button" data-tab="${i}" aria-pressed="${i===on}" style="--z:${color}">${name} <b>${sets[i].length}</b></button>`).join('');
/** 카드·상세가 함께 쓰는 차트 한 장. */
const chartHtml=(name,state,pair)=>`${headHtml(pair)}<div class="tpb" data-tape="${esc(name)}">${tapeSvg(state.z,state.box,state.span,`${pair.c.co} ${pair.d.name} ${pair.flow} · 매출 · 주가`)}</div>`;

const period=m=>{const y=+m.slice(0,4),b=+m.slice(5),a=(b+9)%12+1;return a>b?`${y-1}년 ${a}월~${y}년 ${b}월`:`${y}년 ${a}~${b}월`};
/** 목록 두 묶음 — 잘 나가는 품목(증가율 큰 순), 꺾인 품목(둔화 먼저, 많이 꺾인 순). */
export function groups(all,show){
 const list=fresh(all);
 const slow={둔화:0,부진:1};
 return [list.filter(d=>d.sig==='가속'||d.sig==='강세').slice(0,show),list.filter(d=>d.sig in slow).sort((a,b)=>slow[a.sig]-slow[b.sig]||(a.y3-a.was)-(b.y3-b.was)).slice(0,show)];
}
export function listHtml(list,on,show){
 const row=d=>`<button type="button" data-item="${esc(d.id)}" aria-pressed="${d.id===on}"><b>${esc(d.name)}</b><i class="${tone(d.y3)}">${pct(d.y3)}</i><em style="color:${TONE[d.sig]}">${d.sig}</em></button>`,[good,bad]=groups(list,show);
 return (good.length?`<h4 class="up">강한 품목</h4>${good.map(row).join('')}`:'')+(bad.length?`<h4 class="dn">꺾인 품목</h4>${bad.map(row).join('')}`:'');
}
/** 목록·지도에는 큰 품목만 선다. 더 잘게 나눈 것(kin)은 그 품목 안의 표에서 고른다. */
export const leads=list=>list.filter(d=>!d.kin);
export const family=(list,d)=>{const id=d.kin||d.id;return list.filter(x=>x.id===id||x.kin===id)};
/** 세부 품목 × 회사 매출 상관 — 어느 품목이 어느 회사를 대변하는지. 한 칸에 숫자 하나. */
export function matrixHtml(rows,on,co){
 const cols=[];for(const d of rows)for(const c of d.cos)if(!cols.some(x=>x.key===c.key))cols.push(c);
 return `<table class="ikm"><thead><tr><th></th>${cols.map(c=>`<th>${esc(c.co)}</th>`).join('')}</tr></thead><tbody>${rows.map(d=>`<tr class="${d.id===on?'on':''}"><th><button type="button" data-item="${esc(d.id)}" aria-pressed="${d.id===on}">${esc(d.name)} <i class="${tone(d.y3)}">${pct(d.y3)}</i></button></th>${cols.map(k=>{const c=d.cos.find(c=>c.key===k.key);return c?`<td><button type="button" data-item="${esc(d.id)}" data-co="${esc(c.key)}" aria-pressed="${d.id===on&&c.key===co}" style="background:rgba(255,176,32,${(Math.max(0,c.r-.3)*.75).toFixed(2)})">${corr(c.r)}</button></td>`:'<td></td>'}).join('')}</tr>`).join('')}</tbody></table>`;
}
/** 어느 매출인지 늘 이름을 붙인다: 전사 매출 · 화장품부문 매출 · 유럽 매출. */
export const saleName=c=>esc(named(c));
/** 전사·사업부·지역 — 같은 회사를 어느 매출로 견주는지 고르는 단추. */
export const basesHtml=(c,on)=>!c.by?'':[c,...c.by].map((b,i)=>`<button type="button" data-by="${i}" aria-pressed="${i===on}">${saleName(b)} <strong>${corr(b.r)}</strong></button>`).join('');
export function companiesHtml(d,on){
 return d.cos.map((c,i)=>`<button type="button" data-co="${esc(c.key)}" aria-pressed="${c.key===on}" class="${c.r<.6?'low':''}"><b>${esc(c.co)}</b><em>${saleName(c)}</em><strong>${corr(c.r)}</strong><u><s style="width:${Math.max(0,Math.round(c.r*100))}%;background:${COLORS[i%COLORS.length]}"></s></u></button>`).join('');
}
/** 품목 하나만 봐도 매출이 보이는 회사 — 회사마다 가장 잘 맞는 품목·사업부 하나, 상관 0.8 이상을 높은 순으로. */
export function bestPairs(list){
 const best=new Map();
 for(const d of list)for(const c of d.cos)if(c.r>=.8&&c.r>(best.get(c.key)?.c.r??0))best.set(c.key,{d,c});
 return [...best.values()].sort((a,b)=>b.c.r-a.c.r);
}
/** 중소형(연 매출 기준, insight.py 의 SMALL)을 먼저 — 덜 알려졌지만 통계로 매출이 보이는 회사를 따로 모은다. */
export function bestHtml(list,on,co,show){
 const all=bestPairs(list),now=new Set(fresh(list)),cell=({d,c})=>`<button type="button" data-item="${esc(d.id)}" data-co="${esc(c.key)}" aria-pressed="${d.id===on&&c.key===co}"><b>${esc(c.co)}</b><strong>${corr(c.r)}</strong><small>${esc(d.name)} · ${saleName(c)}${now.has(d)?'':` · ${+d.month.slice(5)}월`}</small><i class="${tone(d.y3)}">${pct(d.y3)}</i></button>`;
 return [['중소형주',all.filter(p=>p.c.small)],['대형주',all.filter(p=>!p.c.small)]].filter(([,rows])=>rows.length).map(([name,rows])=>`<h4>${name}</h4><div class="ibg">${rows.slice(0,show).map(cell).join('')}</div>`).join('');
}
export function frameHtml(list,flow){
 return `<div class="ih"><h2>${flow}과 관련 종목</h2><i>${period(newest(list))} YoY</i></div>`+
  `<div class="izt" role="group" aria-label="종목 갈래"></div><div class="iz"></div><div class="izm"></div><div class="ig">`+
  `<div class="ils" role="group" aria-label="품목"></div>`+
  `<div class="ibx"><h3 class="ict"></h3><div class="ico" role="group" aria-label="회사 매출과의 상관관계"></div><div class="ikw"></div><div class="iby" role="group" aria-label="견줄 매출"></div><div class="ibc"></div></div>`+
  `<div class="ibp"><h3>매출 상관관계 높은 종목 <small>회사마다 가장 잘 맞는 품목 · 오른쪽은 품목 YoY</small></h3><div class="ibl" role="group" aria-label="매출 상관관계 높은 종목"></div></div></div>`;
}

/** market() 이 지금 화면(jp·ex·im…)을 알려 준다. */
export async function mountInsight(el,{path,market,words,rates='../data/fx_q.json'}){
 let data=null,list=[],on='',co='',by=0,tab=0,more=0;const tapes=new Map();
 const $=s=>el.querySelector(s),word=()=>words[market()],flow=()=>word().split(' ').at(-1),item=()=>list.find(d=>d.id===on),pick=()=>{const d=item(),c=d.cos.find(c=>c.key===co)||d.cos[0];return {m:market(),d,c:{...c,...(by?c.by?.[by-1]:null)},flow:flow()}};
 // 같은 짝을 다시 그릴 때는 끌어서 고른 기간을 지킨다
 const chart=(name,pair,node)=>{const id=[pair.m,pair.d.id,pair.c.key,pair.c.sales].join('|'),old=tapes.get(name),state=old?.id===id?old:{id,z:tapeOf(pair,data),span:null,past:[]};state.box=tapeBox(Math.floor(node.clientWidth)-(name==='pick'?0:innerWidth<=600?28:46),innerWidth);tapes.set(name,state);return chartHtml(name,state,pair)};
 const cards=()=>{const sets=zones(list,data.px);if(!sets[tab].length)tab=0;const show=3*(more+1),node=$('.iz');$('.izt').innerHTML=tabsHtml(sets,tab);
  node.innerHTML=sets[tab].slice(0,show).map(({d,c},i)=>`<article class="tk">${chart('card'+i,{m:market(),d,c,flow:flow()},node)}</article>`).join('')||'<p class="izo">해당 종목 없음</p>';
  $('.izm').innerHTML=sets[tab].length>show?`<button type="button" data-more>더 보기 <b>${sets[tab].length-show}</b></button>`:''};
 const detail=()=>{const p=pick(),{d,c}=p,kin=family(list,d),many=kin.length>1;
  $('.ict').innerHTML=`${esc(d.name)}<span class="tag" style="background:${TONE[d.sig]}">${d.sig}</span>`;
  $('.ico').innerHTML=many?'<span>세부 품목 × 회사 매출 상관관계</span>':`<span>매출 상관관계</span>${companiesHtml(d,c.key)}`;$('.ikw').innerHTML=many?matrixHtml(kin,on,c.key):'';
  $('.iby').innerHTML=basesHtml(d.cos.find(x=>x.key===c.key),by);$('.ibc').innerHTML=chart('pick',p,$('.ibc'));
  const top=bestHtml(list,on,c.key,innerWidth<=960?12:30);$('.ibl').innerHTML=top;$('.ibp').hidden=!top};
 const all=()=>{
  if(!list.length){el.innerHTML='';el.hidden=true;return}
  el.hidden=false;if(!$('.ig'))el.innerHTML=frameHtml(list,word());
  $('.ils').innerHTML=listHtml(leads(list),item().kin||on,innerWidth<=960?5:9);detail();
 };
 const turn=()=>{tab=more=0;tapes.clear();list=data?.[market()]||[];on=(groups(leads(list),1)[0][0]||list[0])?.id||'';co=item()?.cos[0].key||'';by=0;el.innerHTML='';all();if(list.length)cards()};
 const choose=(id,key)=>{const next=id?list.find(d=>d.id===id):item();if(!next||next.id===on&&(!key||key===co))return;const moved=next.id!==on;on=next.id;co=key||next.cos[0].key;by=0;
  const f=el.querySelector('button:focus'),back=f?(f.dataset.item?`${f.closest('.ikw')?'.ikw':f.closest('.ibl')?'.ibl':'.ils'} [data-item="${f.dataset.item}"]${f.dataset.co?`[data-co="${f.dataset.co}"]`:''}`:`.ico [data-co="${f.dataset.co}"]`):'';moved?all():detail();if(back)el.querySelector(back)?.focus({preventScroll:true})};
 el.addEventListener('click',e=>{const t=e.target.closest('[data-tab],[data-more],[data-item],[data-co],[data-by]');if(!t)return;if(t.dataset.tab!=null||t.dataset.more!=null){const next=t.dataset.tab;if(next!=null){tab=+next;more=0}else more++;cards();if(next!=null)$(`[data-tab="${tab}"]`)?.focus({preventScroll:true});return}if(t.dataset.by){by=+t.dataset.by;detail();return el.querySelector(`.iby [data-by="${by}"]`)?.focus({preventScroll:true})}choose(t.dataset.item,t.dataset.co);if(t.closest?.('.ibl'))$('.ibx').scrollIntoView({behavior:'smooth',block:'start'})});
 mountTapes(el,node=>tapes.get(node.dataset.tape));
 addEventListener('hashchange',()=>data&&turn());
 addEventListener('resize',(()=>{let t=0,w=innerWidth;return ()=>{if(innerWidth===w||!list.length)return;w=innerWidth;clearTimeout(t);t=setTimeout(()=>{all();cards()},120)}})());
 try{const [doc,fx]=await Promise.all([loadJson(path,d=>d?.px&&Array.isArray(d[market()])&&['jp','ji','ex','im','ee','ei','sx','si'].every(k=>(d[k]||[]).every(i=>i.cos?.length))),loadJson(rates,d=>d?.rates?.JPY)]);data={...doc,fx:fx.rates}}
 catch{el.innerHTML='<p class="warn" role="status">관련 종목 자료를 불러오지 못했습니다. 새로고침해 주세요.</p>';return}
 turn();
}
