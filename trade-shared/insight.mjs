/* 화면 맨 위 「주목 종목」 — 품목 목록 · 품목과 회사 매출의 전년비 선 · 증가율×상관 지도. 셋이 같은 종목을 같이 짚는다.
   자료는 japan-exports/scripts/insight.py 가 만든다. 위쪽은 글자(HTML)만 만드는 함수, 맨 아래 mountInsight() 만 화면을 만진다. */
import {esc,pct,tone,textWidth} from './chart.mjs?v=20261227';
import {loadJson} from './load.mjs?v=20261227';
const ITEM='#5B9BD5',SALES='#E0702F',GOLD='#FFB020';
const order=q=>+q.slice(2)*4+ +q[0];
const hit=(a,b)=>a[0]<b[2]&&a[2]>b[0]&&a[1]<b[3]&&a[3]>b[1];
const over=(a,b)=>Math.max(0,Math.min(a[2],b[2])-Math.max(a[0],b[0]))*Math.max(0,Math.min(a[3],b[3])-Math.max(a[1],b[1]));

export const quartersOf=d=>[...new Set([...Object.keys(d.item),...Object.keys(d.comp),d.now[0]])].sort((a,b)=>order(a)-order(b));
/** 처음 보이는 분기 — 숫자가 서로 닿지 않을 만큼만. 끌어서 고르면 그대로 따른다. */
export const shownQuarters=(d,range,width)=>{const all=quartersOf(d);return range==='full'?all:range?all.filter(q=>order(q)>=order(range[0])&&order(q)<=order(range[1])):all.slice(-Math.max(6,Math.floor((width-44)/(width<520?34:39))))};
const itemAt=(d,q)=>d.item[q]??(q===d.now[0]?d.now[1]:null);

/** 품목 전년비(파랑)와 매출 전년비(주황). 진행 중인 분기는 속 빈 점. */
export function linesSvg(d,{quarters,width,height,flow}){
 const n=quarters.length,narrow=width<520,size=n>18?13:narrow?14.5:16,left=26,right=26,step=n>1?(width-left-right)/(n-1):0,open=d.item[d.now[0]]==null?d.now[0]:'';
 const sets=[[SALES,q=>d.comp[q]??null],[ITEM,q=>itemAt(d,q)]],vals=quarters.flatMap(q=>sets.map(s=>s[1](q))).filter(v=>v!=null);
 const hi=Math.max(0,...vals),lo=Math.min(0,...vals),top=30,bottom=height-54,x=i=>n>1?left+i*step:width/2,y=v=>top+(hi-v)/(hi-lo||1)*(bottom-top);
 const pts=sets.flatMap(([color,read])=>quarters.map((q,i)=>({color,q,i,v:read(q)})).filter(p=>p.v!=null).map(p=>({...p,x:x(p.i),y:y(p.v)})));
 const dots=pts.map(p=>[p.x-5,p.y-5,p.x+5,p.y+5]),segs=[];
 for(const [color] of sets){const own=pts.filter(p=>p.color===color);own.slice(1).forEach((p,k)=>{const a=own[k];for(let t=0;t<=10;t++){const X=a.x+(p.x-a.x)*t/10,Y=a.y+(p.y-a.y)*t/10;segs.push([X-1.5,Y-1.5,X+1.5,Y+1.5])}})}
 const boxes=[],texts=pts.map(p=>{
  const s=String(p.v),w=textWidth(s,size),mate=pts.find(o=>o.i===p.i&&o!==p),up=!mate||p.v>mate.v||p.v===mate.v&&p.color===SALES;let best=null;
  for(const k of up?[-10,14+size*.62,-26,30+size*.62,-42]:[10+size*.72,-10,26+size*.72,-26,42+size*.72]){
   const Y=p.y+k,b=[p.x-w/2,Y-size*.76,p.x+w/2,Y+1];
   if(b[1]<2||b[3]>height-26)continue;
   const cost=boxes.reduce((a,o)=>a+over(b,o)*20,0)+dots.reduce((a,o)=>a+over(b,o)*3,0)+segs.filter(o=>hit(b,o)).length*2+Math.abs(k)*.25;
   if(!best||cost<best.cost)best={cost,Y,b};
  }
  best||={Y:p.y-10,b:[0,0,0,0]};boxes.push(best.b);
  return `<text x="${p.x.toFixed(1)}" y="${best.Y.toFixed(1)}" text-anchor="middle" font-size="${size}" class="v" style="fill:${p.color}">${s}</text>`;
 });
 const path=color=>{const own=pts.filter(p=>p.color===color),solid=own.filter(p=>p.q!==open),end=color===ITEM&&open&&own.at(-1)?.q===open?own.slice(-2):[];
  const line=(a,dash='')=>a.length>1?`<polyline fill="none" stroke="${color}" stroke-width="3" stroke-linejoin="round"${dash} points="${a.map(p=>p.x.toFixed(1)+','+p.y.toFixed(1)).join(' ')}"/>`:'';
  return line(solid)+line(end,' stroke-dasharray="5 5"')};
 const each=n*30>width?2:1,axis=narrow||n>18?12.5:14;
 return `<svg class="il" viewBox="0 0 ${width} ${height}" width="${width}" height="${height}" data-left="${(left-step/2).toFixed(2)}" data-step="${step.toFixed(3)}" data-n="${n}" role="img" aria-label="${esc(d.name)} ${flow}과 ${esc(d.co)} 매출 전년비">`+
  `<rect class="band" y="8" height="${height-30}" width="0"/><line x1="0" x2="${width}" y1="${y(0)}" y2="${y(0)}" stroke="#3a4a57"/>${path(SALES)}${path(ITEM)}`+
  pts.map(p=>`<circle cx="${p.x.toFixed(1)}" cy="${p.y.toFixed(1)}" r="${p.q===open?6:4.5}" fill="${p.q===open?'#18212a':p.color}" stroke="${p.color}" stroke-width="${p.q===open?3:0}"/>`).join('')+texts.join('')+
  quarters.map((q,i)=>(n-1-i)%each?'':`<text x="${x(i).toFixed(1)}" y="${height-7}" text-anchor="middle" font-size="${axis}" class="q"${q===open?` style="fill:${GOLD}"`:''}>${q}</text>`).join('')+
  `<rect class="axhit" x="0" y="${height-30}" width="${width}" height="30"/></svg>`;
}

/** 가로 = 매출과의 상관, 세로 = 최근 석 달 증가율. 오른쪽 위가 「주목」. */
export function mapSvg(list,on,{width,height,flow}){
 const rows=list.filter(d=>d.y3>=2),narrow=width<520,size=narrow?13.5:15.5,L=48,R=width-10,T=12,B=height-30,root=v=>Math.sqrt(Math.max(0,v)),max=Math.max(30,...rows.map(d=>d.y3))*1.12;
 const x=r=>L+14+(Math.max(.58,r)-.58)/.42*(R-L-34),y=v=>T+(root(max)-root(v))/(root(max)-root(1.8))*(B-T-8);
 const put=rows.map(d=>({d,x:x(d.r),y:y(d.y3)})),taken=put.map(p=>[p.x-7,p.y-7,p.x+7,p.y+7]),names=new Map();
 for(const p of [...put].sort((a,b)=>(b.d.key===on)-(a.d.key===on)||b.d.y3*b.d.r-a.d.y3*a.d.r)){
  const w=textWidth(p.d.co,size)+3,h=size*.8;
  for(const [dx,dy] of [[11,h/2],[-11-w,h/2],[-w/2,-11],[-w/2,11+h],[10,-8],[10,8+h],[-10-w,-8],[-10-w,8+h],[-w/2+26,-12],[-w/2-26,-12],[-w/2+26,12+h],[-w/2-26,12+h]]){
   const b=[p.x+dx,p.y+dy-h,p.x+dx+w,p.y+dy+3];
   if(b[0]<L||b[2]>width-2||b[1]<2||b[3]>B+4||taken.some(o=>hit(b,o)))continue;
   taken.push(b);names.set(p.d.key,[p.x+dx,p.y+dy]);break;
  }
 }
 const hot=d=>d.r>=.8&&d.y3>=20;
 return `<svg class="im" viewBox="0 0 ${width} ${height}" width="${width}" height="${height}" role="group" aria-label="${flow} 증가율과 매출 상관">`+
  `<rect x="${x(.8)-12}" y="${T-8}" width="${R-x(.8)+16}" height="${y(20)-T+16}" fill="#C93B50" opacity=".16"/>`+
  [5,10,20,50,100,200].filter(v=>v<max).map(v=>`<line x1="${L}" x2="${R+4}" y1="${y(v)}" y2="${y(v)}" stroke="#2d3a45"/><text x="${L-6}" y="${y(v)+5}" text-anchor="end" font-size="13.5" class="q">${v}%</text>`).join('')+
  [.6,.7,.8,.9].map(v=>`<text x="${x(v)}" y="${height-7}" text-anchor="middle" font-size="13.5" class="q">${v}</text>`).join('')+`<text x="${R+4}" y="${height-7}" text-anchor="end" font-size="13.5" class="q">상관</text>`+
  put.map(p=>{const at=names.get(p.d.key),me=p.d.key===on;return `<g data-k="${esc(p.d.key)}" class="${me?'on':hot(p.d)?'hot':''}"><title>${esc(p.d.name)} ${flow} ${pct(p.d.y3)} → ${esc(p.d.co)} · 상관 ${p.d.r.toFixed(2)}</title><circle cx="${p.x.toFixed(1)}" cy="${p.y.toFixed(1)}" r="17" fill="transparent"/><circle class="dot" cx="${p.x.toFixed(1)}" cy="${p.y.toFixed(1)}" r="${me?8:6}"/>${at?`<text x="${at[0].toFixed(1)}" y="${at[1].toFixed(1)}" font-size="${size}">${esc(p.d.co)}</text>`:''}</g>`}).join('')+'</svg>';
}

const period=m=>{const y=+m.slice(0,4),b=+m.slice(5),a=(b+9)%12+1;return a>b?`${y-1}년 ${a}월~${y}년 ${b}월`:`${y}년 ${a}~${b}월`};
export function listHtml(list,on,show){
 return list.filter(d=>d.y3>0).slice(0,show).map(d=>`<button type="button" data-k="${esc(d.key)}" aria-pressed="${d.key===on}"><b>${esc(d.name)}</b><span>${esc(d.co)}</span><i class="${tone(d.y3)}">${pct(d.y3)}</i></button>`).join('');
}
export function nowHtml(d,q,flow){
 const v=itemAt(d,q),c=d.comp[q];
 return `<span class="a">${flow} YoY <b>${v==null?'':pct(v)}</b></span><span class="b">${d.sales?esc(d.sales)+' ':''}매출 YoY <b>${c==null?'':pct(c)}</b></span><em>${q}</em>`;
}
export function frameHtml(list,flow){
 return `<div class="ih"><h2>${flow} 호조 → 주목 종목</h2><i>${period(list[0].month)} YoY</i></div><div class="ig"><div class="ils" role="group" aria-label="품목"></div>`+
  `<div class="ic"><h3 class="ict"></h3><p class="ilg" aria-live="polite"></p><div class="ip"></div></div><div class="ia"><h3>${flow} 증가율 × 매출 상관</h3><div class="ip"></div></div></div>`;
}

/** flow() 가 지금 화면(jp·ex·im)을 알려 준다. */
export async function mountInsight(el,{path,market,words}){
 let data=null,list=[],on='',range=null,hist=[],drag=null;
 const $=s=>el.querySelector(s),word=()=>words[market()],pick=()=>list.find(d=>d.key===on);
 const wide=()=>Math.floor($('.ic .ip').clientWidth),shown=()=>shownQuarters(pick(),range,wide());
 const legend=q=>{$('.ilg').innerHTML=nowHtml(pick(),q||(range&&range!=='full'?shown().at(-1):pick().now[0]),word())};
 const chart=()=>{const d=pick(),w=wide(),tall=w<520?300:400;
  $('.ict').innerHTML=`${esc(d.name)} → <a href="../?co=${encodeURIComponent(d.key)}">${esc(d.co)}</a>${d.lag?'<small>매출은 한 분기 뒤</small>':''}`;
  $('.ic .ip').innerHTML=linesSvg(d,{quarters:shown(),width:w,height:tall,flow:word()});legend()};
 const all=()=>{
  if(!list.length){el.innerHTML='';el.hidden=true;return}
  el.hidden=false;if(!$('.ig'))el.innerHTML=frameHtml(list,word());
  $('.ils').innerHTML=listHtml(list,on,innerWidth<=700?8:10);chart();
  const box=$('.ia .ip'),w=Math.floor(box.clientWidth);box.innerHTML=mapSvg(list,on,{width:w,height:w<520?430:w>900?360:442,flow:word()});
 };
 const turn=()=>{list=data?.[market()]||[];on=list[0]?.key||'';range=null;hist=[];el.innerHTML='';all()};
 const choose=k=>{if(!k||k===on||!list.some(d=>d.key===k))return;on=k;range=null;hist=[];const focus=el.querySelector('.ils :focus');all();if(focus)el.querySelector(`.ils [data-k="${k}"]`)?.focus({preventScroll:true})};
 el.addEventListener('click',e=>choose(e.target.closest('[data-k]')?.dataset.k));
 const col=(e,svg)=>{const r=svg.getBoundingClientRect(),s=svg.dataset;return Math.max(0,Math.min(s.n-1,Math.floor((e.clientX-r.left-s.left)/s.step)))};
 const band=(svg,a,b,back)=>{const s=svg.dataset,r=svg.querySelector('.band');r.setAttribute('x',a==null?0:+s.left+s.step*Math.min(a,b));r.setAttribute('width',a==null?0:s.step*(Math.abs(b-a)+1));r.classList.toggle('back',!!back)};
 el.addEventListener('pointerdown',e=>{const hitbox=e.target.closest?.('.il .axhit');if(!hitbox)return;const svg=hitbox.ownerSVGElement,i=col(e,svg);drag={a:i,b:i,svg};hitbox.setPointerCapture?.(e.pointerId);band(svg,i,i)});
 el.addEventListener('pointermove',e=>{
  if(drag){drag.b=col(e,drag.svg);return band(drag.svg,drag.a,drag.b,drag.b<drag.a)}
  const svg=e.target.closest?.('.il'),old=$('.il');if(!svg){if(old&&old.dataset.at){delete old.dataset.at;band(old);legend()}return}
  const i=col(e,svg);if(svg.dataset.at===String(i))return;svg.dataset.at=i;band(svg,i,i);legend(shown()[i]);
 });
 el.addEventListener('pointerleave',()=>{const svg=$('.il');if(svg&&!drag){delete svg.dataset.at;band(svg);legend()}});
 // 어닝사무라이와 같은 손짓: 왼→오 확대, 오→왼 한 단계 전(없으면 전체), 두 번 누르면 전체
 el.addEventListener('pointerup',()=>{if(!drag)return;const {a,b,svg}=drag,q=shown();drag=null;if(b<a)range=hist.length?hist.pop():'full';else if(b-a>=2){hist.push(range);range=[q[a],q[b]]}else return band(svg);chart()});
 el.addEventListener('pointercancel',()=>{if(drag){band(drag.svg);drag=null}});
 el.addEventListener('dblclick',e=>{if(e.target.closest?.('.il .axhit')){range='full';hist=[];chart()}});
 addEventListener('hashchange',()=>data&&turn());
 addEventListener('resize',(()=>{let t=0,w=innerWidth;return ()=>{if(innerWidth===w||!list.length)return;w=innerWidth;clearTimeout(t);t=setTimeout(all,120)}})());
 try{data=await loadJson(path,d=>['jp','ex','im'].every(k=>Array.isArray(d?.[k])))}
 catch{el.innerHTML='<p class="warn" role="status">주목 종목 자료를 불러오지 못했습니다. 새로고침해 주세요.</p>';return}
 turn();document.fonts?.ready?.then(()=>list.length&&all());
}
