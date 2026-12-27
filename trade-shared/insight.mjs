/* 화면 맨 위 「수출과 관련 종목」 — 품목 목록 · 월별 금액/전년비/주가 · 회사별 매출 상관 · 수출×주가 방향 지도.
   자료는 japan-exports/scripts/insight.py 가 만든다. 위쪽은 글자(HTML)만 만드는 함수, 맨 아래 mountInsight() 만 화면을 만진다. */
import {esc,pct,tone,amount,textWidth,place,gutter,frame,bars,growth,dateAxis,open as openSvg,yearLines} from './chart.mjs?v=20261227b';
import {loadJson} from './load.mjs?v=20261227b';
const ITEM='#5B9BD5',GOLD='#FFB020',SALES='#E0702F';
/** 회사 색 — 목록 순서(상관 높은 순)대로 고정. */
export const COLORS=[SALES,GOLD,'#8FD3C1','#B79CED','#E59BB8','#9fb0bd'];
/** 상관을 읽는 말. */
export const grade=r=>r>=.8?'높음':r>=.6?'보통':'낮음';
const TONE={가속:'#ff5c5c',강세:'#ff8f6b',회복:'#FFB020',보합:'#c3ced7',둔화:'#6fb1ff',부진:'#4c9aff'};
const order=q=>+q.slice(2)*4+ +q[0];
const hit=(a,b)=>a[0]<b[2]&&a[2]>b[0]&&a[1]<b[3]&&a[3]>b[1];
const over=(a,b)=>Math.max(0,Math.min(a[2],b[2])-Math.max(a[0],b[0]))*Math.max(0,Math.min(a[3],b[3])-Math.max(a[1],b[1]));

export const quartersOf=d=>[...new Set([...Object.keys(d.item),...Object.keys(d.comp),d.now[0]])].sort((a,b)=>order(a)-order(b));
/** 처음 보이는 분기 — 숫자가 서로 닿지 않을 만큼만. 끌어서 고르면 그대로 따른다. */
export const shownQuarters=(d,range,width)=>{const all=quartersOf(d);return range==='full'?all:range?all.filter(q=>order(q)>=order(range[0])&&order(q)<=order(range[1])):all.slice(-Math.max(6,Math.floor((width-44)/(width<520?34:39))))};
const itemAt=(d,q)=>d.item[q]??(q===d.now[0]?d.now[1]:null);

/** 품목 전년비(파랑)와 매출 전년비(주황). 진행 중인 분기는 속 빈 점. */
export function linesSvg(d,{quarters,width,height,flow,color:SALES=COLORS[0]}){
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

const shift=(m,n)=>{const t=+m.slice(0,4)*12+ +m.slice(5)-1+n;return `${Math.floor(t/12)}-${String(t%12+1).padStart(2,'0')}`};
const gap=(a,b)=>(+b.slice(0,4)-+a.slice(0,4))*12+ +b.slice(5)-+a.slice(5);
/** 통계의 마지막 달 뒤로 주가만 있는 달도 붙인다(막대는 비워 둔다). */
export const monthsOfItem=(d,px)=>{const first=shift(d.month,1-d.v.length),ends=d.cos.map(c=>px[c.key]).filter(Boolean).map(p=>shift(p[0],p[1].length-1)),last=[d.month,...ends].sort().at(-1);return Array.from({length:gap(first,last)+1},(_,i)=>shift(first,i))};
const valueAt=(d,list,m)=>list[gap(shift(d.month,1-d.v.length),m)]??null;
const priceAt=(p,m)=>p?p[1][gap(p[0],m)]??null:null;
const priceText=v=>v==null?'':v>=100?Math.round(v).toLocaleString('ko-KR'):v.toFixed(1);

/** 관련 회사 주가 — 보이는 첫 달을 같은 높이에 놓는다. 고른 회사만 굵게, 달마다 값. */
export function priceSvg(d,px,{months,width,height,left,on}){
 const rows=d.cos.map((c,i)=>({c,color:COLORS[i%COLORS.length],v:months.map(m=>priceAt(px[c.key],m))})).filter(r=>r.v.some(v=>v!=null)).map(r=>{const base=r.v.find(v=>v!=null);return {...r,s:r.v.map(v=>v==null?null:Math.log(v/base))}});
 if(!rows.length)return '<p class="none">주가 자료가 아직 없습니다.</p>';
 const f=frame(months,width,left),size=f.small?12:14,all=rows.flatMap(r=>r.s).filter(v=>v!=null),hi=Math.max(...all),lo=Math.min(...all),pick=rows.find(r=>r.c.key===on),rest=rows.filter(r=>r!==pick);
 let pad,bottom,list=[],spots=new Map();const y=v=>pad+(hi-v)/(hi-lo||1)*(bottom-pad*2);
 for(let more=0;more<4;more++){
  pad=size*2+8+more*(size+1);bottom=height+more*2*(size+1)-50;
  list=pick?pick.s.map((v,i)=>({v,i})).filter(p=>p.v!=null).sort((a,b)=>b.i-a.i).map(({v,i})=>{const a=pick.s[i-1]??v,b=pick.s[i+1]??v,w=textWidth(priceText(pick.v[i]),size);return {i,x:Math.min(width-w/2-1,Math.max(left+w/2-2,f.x(i))),w,up:y(v)-9,down:y(v)+size+7,dir:v>=(a+b)/2?-1:1,both:true}}):[];
  spots=place(list,{size,top:2,bottom:bottom-2,tiers:3+more});if(spots.size===list.length)break;
 }
 const line=r=>{const p=r.s.map((v,i)=>v==null?null:`${f.x(i).toFixed(1)},${y(v).toFixed(1)}`).filter(Boolean);return `<polyline fill="none" stroke="${r.color}" stroke-width="${r===pick?3.4:1.8}" stroke-linejoin="round"${r===pick?'':' opacity=".75"'} points="${p.join(' ')}"/>`};
 return openSvg(width,bottom+50,f,months.length,`${d.name} 관련 회사 주가`)+yearLines(months,f,8,bottom)+rest.map(line).join('')+(pick?line(pick)+pick.s.map((v,i)=>v==null?'':`<circle cx="${f.x(i).toFixed(1)}" cy="${y(v).toFixed(1)}" r="3.4" fill="${pick.color}"/>`).join(''):'')+
  list.map(l=>`<text class="gro${spots.has(l.i)?'':' vh'}" data-i="${l.i}" x="${l.x.toFixed(1)}" y="${(spots.get(l.i)??l.up).toFixed(1)}" text-anchor="middle" font-size="${size}">${priceText(pick.v[l.i])}</text>`).join('')+dateAxis(months,f,bottom,width)+'</svg>';
}

/** 가로 = 주가 3개월 등락, 세로 = 품목 증가율이 석 달 전보다 얼마나 달라졌나. 품목마다 상관이 가장 높은 회사 하나(겹치면 다음 회사). */
export function mapRows(list,px){
 const used=new Set(),out=[];
 for(const d of [...list].sort((a,b)=>b.cos[0].r-a.cos[0].r)){
  const c=d.cos.find(c=>c.r>=.6&&px[c.key]?.[2]!=null&&!used.has(c.key));if(!c)continue;
  used.add(c.key);out.push({d,c,dx:px[c.key][2],dy:d.y3-d.was});
 }
 return out;
}
export function mapSvg(list,px,on,{width,height,flow}){
 const rows=mapRows(list,px),narrow=width<620,size=narrow?13:15.5,cx=width/2,cy=height/2,root=v=>Math.sign(v)*Math.sqrt(Math.abs(v)),X=root(Math.max(20,...rows.map(p=>Math.abs(p.dx)))),Y=root(Math.max(10,...rows.map(p=>Math.abs(p.dy))));
 const put=rows.map(p=>({...p,x:cx+root(p.dx)/X*(cx-(narrow?26:80)),y:cy-root(p.dy)/Y*(cy-(narrow?44:48))})),taken=put.map(p=>[p.x-7,p.y-7,p.x+7,p.y+7]),names=new Map();
 for(const p of [...put].sort((a,b)=>(b.d.id===on)-(a.d.id===on)||b.c.r-a.c.r)){
  const t=p.c.co+(narrow?'':' '+p.c.r.toFixed(2)),w=textWidth(t,size)+(narrow?2:6),h=size*.8;
  const e=p.d.id===on?15:11;for(const [dx,dy] of [[e,h/2],[-e-w,h/2],[-w/2,-e],[-w/2,e+h],[10,-8],[10,8+h],[-10-w,-8],[-10-w,8+h],[-w/2+26,-12],[-w/2-26,-12],[-w/2+26,12+h],[-w/2-26,12+h],[12,-22],[12,22+h],[-12-w,-22],[-12-w,22+h]]){
   const b=[p.x+dx,p.y+dy-h,p.x+dx+w,p.y+dy+3];
   if(b[0]<3||b[2]>width-3||b[1]<32||b[3]>height-32||taken.some(o=>hit(b,o)))continue;
   taken.push(b);names.set(p.d.id,[p.x+dx,p.y+dy]);break;
  }
 }
 const tint=p=>p.dy>=0?(p.dx<0?GOLD:'#ff5c5c'):(p.dx<0?'#4c9aff':'#c3ced7'),fs=narrow?14.5:18,corner=(x,y,a,t,c)=>`<text x="${x}" y="${y}" text-anchor="${a}" font-size="${fs}" class="cn" style="fill:${c}">${t}</text>`,box=(x,y,c)=>`<rect x="${x}" y="${y}" width="${cx-2}" height="${cy-2}" fill="${c}" opacity=".1"/>`,f=flow.split(' ').at(-1);
 return `<svg class="im" viewBox="0 0 ${width} ${height}" width="${width}" height="${height}" role="group" aria-label="${flow} 방향과 주가 방향">`+
  box(0,0,GOLD)+box(cx+2,0,'#ff5c5c')+box(0,cy+2,'#4c9aff')+box(cx+2,cy+2,'#93a4b1')+
  corner(12,24,'start',f+'↑ 주가↓',GOLD)+corner(width-12,24,'end',f+'↑ 주가↑','#ff5c5c')+corner(12,height-12,'start',f+'↓ 주가↓','#4c9aff')+corner(width-12,height-12,'end',f+'↓ 주가↑','#c3ced7')+
  put.map(p=>{const at=names.get(p.d.id);return `<g data-item="${esc(p.d.id)}" data-co="${esc(p.c.key)}" class="${p.d.id===on?'on':''}"><title>${esc(p.d.name)} ${flow} ${pct(p.d.was)} → ${pct(p.d.y3)} · ${esc(p.c.co)} 주가 ${pct(p.dx)} · 매출 상관 ${p.c.r.toFixed(2)}</title><circle cx="${p.x.toFixed(1)}" cy="${p.y.toFixed(1)}" r="16" fill="transparent"/><circle class="dot" cx="${p.x.toFixed(1)}" cy="${p.y.toFixed(1)}" r="${p.d.id===on?9:6.5}" style="fill:${tint(p)}"/>${at?`<text x="${at[0].toFixed(1)}" y="${at[1].toFixed(1)}" font-size="${size}">${esc(p.c.co)}${narrow?'':`<tspan class="r" dx="5">${p.c.r.toFixed(2)}</tspan>`}</text>`:''}</g>`}).join('')+'</svg>';
}

const period=m=>{const y=+m.slice(0,4),b=+m.slice(5),a=(b+9)%12+1;return a>b?`${y-1}년 ${a}월~${y}년 ${b}월`:`${y}년 ${a}~${b}월`};
/** 목록 두 묶음 — 잘 나가는 품목(증가율 큰 순), 꺾인 품목(둔화 먼저, 많이 꺾인 순). */
export function groups(list,show){
 const slow={둔화:0,부진:1};
 return [list.filter(d=>d.sig==='가속'||d.sig==='강세').slice(0,show),list.filter(d=>d.sig in slow).sort((a,b)=>slow[a.sig]-slow[b.sig]||(a.y3-a.was)-(b.y3-b.was)).slice(0,show)];
}
export function listHtml(list,on,show){
 const row=d=>`<button type="button" data-item="${esc(d.id)}" aria-pressed="${d.id===on}"><b>${esc(d.name)}</b><i class="${tone(d.y3)}">${pct(d.y3)}</i><em style="color:${TONE[d.sig]}">${d.sig}</em></button>`,[good,bad]=groups(list,show);
 return (good.length?`<h4 class="up">강한 품목</h4>${good.map(row).join('')}`:'')+(bad.length?`<h4 class="dn">꺾인 품목</h4>${bad.map(row).join('')}`:'');
}
export function companiesHtml(d,on){
 return d.cos.map((c,i)=>`<button type="button" data-co="${esc(c.key)}" aria-pressed="${c.key===on}" class="${c.r<.6?'low':''}"><b>${esc(c.co)}</b><strong>${c.r.toFixed(2)}</strong><small>${grade(c.r)}</small><u><s style="width:${Math.max(0,Math.round(c.r*100))}%;background:${COLORS[i%COLORS.length]}"></s></u></button>`).join('');
}
export function nowHtml(d,q,flow,color=COLORS[0]){
 const v=itemAt(d,q),c=d.comp[q];
 return `<span class="a">${flow} YoY <b>${v==null?'':pct(v)}</b></span><span class="b" style="color:${color}">${d.sales?esc(d.sales)+' ':''}매출 YoY <b>${c==null?'':pct(c)}</b></span><em>${q}</em>`;
}
export function frameHtml(list,flow){
 const f=flow.split(' ').at(-1);
 return `<div class="ih"><h2>${flow}과 관련 종목</h2><i>${period(list[0].month)} YoY</i></div><div class="ig"><div class="ils" role="group" aria-label="품목"></div>`+
  `<div class="ibx"><div class="itt"><h3 class="ict"></h3><p class="ird" aria-live="polite"></p></div><div class="ico" role="group" aria-label="회사 매출과의 상관"></div>`+
  `<div class="i2"><div class="imo"><h4>${f} 금액 <small class="un"></small></h4><div class="ip p1"></div><h4>${f} YoY <small>(%)</small></h4><div class="ip p2"></div><h4>주가 <span class="ilp"></span></h4><div class="ip p3"></div></div>`+
  `<div class="ic"><h4 class="ich"></h4><p class="isc"></p><p class="ilg" aria-live="polite"></p><div class="ip"></div></div></div></div>`+
  `<div class="ia"><h3>${f} 방향 × 주가 방향 <small>3개월 전 대비 · 숫자는 매출 상관</small></h3><div class="ip"></div></div></div>`;
}

/** flow() 가 지금 화면(jp·ex·im)을 알려 준다. units = 화면별 금액 단위 이름(자료는 100만으로 나눈다). */
export async function mountInsight(el,{path,market,words,units}){
 let data=null,list=[],on='',co='',range=null,hist=[],span=null,past=[],drag=null;
 const $=s=>el.querySelector(s),word=()=>words[market()],item=()=>list.find(d=>d.id===on),pick=()=>{const d=item(),i=Math.max(0,d.cos.findIndex(c=>c.key===co));return {...d,...d.cos[i],color:COLORS[i%COLORS.length]}};
 const wide=s=>Math.floor($(s).clientWidth),shown=()=>shownQuarters(pick(),range,wide('.ic .ip'));
 const months=()=>{const all=monthsOfItem(item(),data.px);return span==='full'?all:span?all.filter(m=>m>=span[0]&&m<=span[1]):all.slice(-(wide('.p1')<520?13:25))};
 const legend=q=>{const d=pick();$('.ilg').innerHTML=nowHtml(d,q||(range&&range!=='full'?shown().at(-1):d.now[0]),word().split(' ').at(-1),d.color)};
 const read=m=>{const d=pick(),v=valueAt(d,d.v,m),g=valueAt(d,d.g,m),p=priceAt(data.px[d.key],m);$('.ird').innerHTML=`<em>${+m.slice(0,4)}년 ${+m.slice(5)}월</em>`+(v==null?'':`<b>${amount(v/1e6)}</b><small>${units[market()]}</small><i class="${tone(g)}">${pct(g)}</i>`)+(p==null?'':`<span style="color:${d.color}">${esc(d.co)} ${priceText(p)}</span>`)};
 const monthly=()=>{const d=pick(),ms=months(),w=wide('.p1'),values=ms.map(m=>{const v=valueAt(d,d.v,m);return v==null?null:v/1e6}),left=gutter(values,w),small=w<520;
  $('.p1').innerHTML=bars({months:ms,values,left,width:w,height:small?220:240,latest:d.month,label:`${d.name} 월별 금액`});
  $('.p2').innerHTML=growth({months:ms,values:ms.map(m=>valueAt(d,d.g,m)),left,width:w,height:210,color:ITEM,label:`${d.name} 월별 전년비`});
  $('.p3').innerHTML=priceSvg(d,data.px,{months:ms,width:w,height:230,left,on:d.key});read(d.month)};
 const quarterly=()=>{const d=pick(),w=wide('.ic .ip'),tall=w<520?300:innerWidth>1500?600:440;$('.ic .ip').innerHTML=linesSvg(d,{quarters:shown(),width:w,height:tall,flow:word(),color:d.color});legend()};
 const detail=()=>{const d=pick(),f=word().split(' ').at(-1);
  $('.ict').innerHTML=`${esc(d.name)} <span class="tag" style="background:${TONE[d.sig]}">${d.sig}</span>`;$('.un').textContent=`(${units[market()]})`;
  $('.ico').innerHTML=`<span>매출 상관</span>${companiesHtml(d,d.key)}`;
  $('.ich').innerHTML=`${f}과 <a href="../?co=${encodeURIComponent(d.key)}">${esc(d.co)}</a> 매출`;
  $('.isc').innerHTML=`<b style="color:${d.color}">상관 ${d.r.toFixed(2)}</b><span>${grade(d.r)}</span><span>${d.n}개 분기 중 ${d.same}개 같은 방향</span>${d.lag?'<span>매출은 한 분기 뒤</span>':''}`;
  $('.ilp').innerHTML=d.cos.map((c,i)=>{const p=data.px[c.key];return p?`<span style="color:${COLORS[i%COLORS.length]}">${esc(c.co)}${p[2]==null?'':' '+pct(p[2])}</span>`:''}).join('')+'<small>3개월 등락</small>';
  monthly();quarterly()};
 const all=()=>{
  if(!list.length){el.innerHTML='';el.hidden=true;return}
  el.hidden=false;if(!$('.ig'))el.innerHTML=frameHtml(list,word());
  $('.ils').innerHTML=listHtml(list,on,innerWidth<=960?5:9);detail();
  const w=wide('.ia .ip');$('.ia .ip').innerHTML=mapSvg(list,data.px,on,{width:w,height:w<620?520:560,flow:word()});
 };
 const turn=()=>{list=data?.[market()]||[];on=(groups(list,1)[0][0]||list[0])?.id||'';co=item()?.cos[0].key||'';range=span=null;hist=[];past=[];el.innerHTML='';all()};
 const choose=(id,key)=>{const next=id?list.find(d=>d.id===id):item();if(!next||next.id===on&&(!key||key===co))return;const moved=next.id!==on;on=next.id;co=key||next.cos[0].key;if(moved){range=span=null;hist=[];past=[]}
  const f=el.querySelector('button:focus'),back=f?(f.dataset.item?`.ils [data-item="${f.dataset.item}"]`:`.ico [data-co="${f.dataset.co}"]`):'';moved?all():detail();if(back)el.querySelector(back)?.focus({preventScroll:true})};
 el.addEventListener('click',e=>{const t=e.target.closest('[data-item],[data-co]');if(t)choose(t.dataset.item,t.dataset.co)});
 const col=(e,svg)=>{const r=svg.getBoundingClientRect(),s=svg.dataset;return Math.max(0,Math.min(s.n-1,Math.floor((e.clientX-r.left-s.left)/s.step)))};
 const mates=svg=>svg.closest('.imo')?[...el.querySelectorAll('.imo svg')]:[svg];
 const band=(svg,a,b,back)=>{for(const one of mates(svg)){const s=one.dataset,r=one.querySelector('.band');r.setAttribute('x',a==null?0:+s.left+s.step*Math.min(a,b));r.setAttribute('width',a==null?0:s.step*(Math.abs(b-a)+1));r.classList.toggle('back',!!back);one.querySelectorAll('text[data-i]').forEach(t=>t.classList.toggle('on',a!=null&&a===b&&+t.dataset.i===a))}};
 let lit=null;const off=()=>{if(!lit)return;const svg=lit.svg;lit=null;if(!el.contains(svg))return;band(svg);svg.closest('.imo')?read(item().month):legend()};
 el.addEventListener('pointerdown',e=>{const hitbox=e.target.closest?.('.ibx .axhit');if(!hitbox)return;const svg=hitbox.ownerSVGElement,i=col(e,svg);drag={a:i,b:i,svg};hitbox.setPointerCapture?.(e.pointerId);band(svg,i,i)});
 el.addEventListener('pointermove',e=>{
  if(drag){drag.b=col(e,drag.svg);return band(drag.svg,drag.a,drag.b,drag.b<drag.a)}
  const svg=e.target.closest?.('.ibx svg');if(!svg)return off();
  const i=col(e,svg);if(lit?.svg===svg&&lit.i===i)return;if(lit&&lit.svg!==svg)off();lit={svg,i};band(svg,i,i);svg.closest('.imo')?read(months()[i]):legend(shown()[i]);
 });
 el.addEventListener('pointerleave',()=>drag||off());
 // 어닝사무라이와 같은 손짓: 왼→오 확대, 오→왼 한 단계 전(없으면 전체), 두 번 누르면 전체
 el.addEventListener('pointerup',()=>{if(!drag)return;const {a,b,svg}=drag,month=!!svg.closest('.imo'),q=month?months():shown(),log=month?past:hist;drag=lit=null;
  let next;if(b<a)next=log.length?log.pop():'full';else if(b-a>=2){log.push(month?span:range);next=[q[a],q[b]]}else return band(svg);
  if(month){span=next;monthly()}else{range=next;quarterly()}});
 el.addEventListener('pointercancel',()=>{if(drag){band(drag.svg);drag=null}});
 el.addEventListener('dblclick',e=>{const h=e.target.closest?.('.ibx .axhit');if(!h)return;if(h.closest('.imo')){span='full';past=[];monthly()}else{range='full';hist=[];quarterly()}});
 addEventListener('hashchange',()=>data&&turn());
 addEventListener('resize',(()=>{let t=0,w=innerWidth;return ()=>{if(innerWidth===w||!list.length)return;w=innerWidth;clearTimeout(t);t=setTimeout(all,120)}})());
 try{data=await loadJson(path,d=>d?.px&&['jp','ex','im'].every(k=>Array.isArray(d[k])&&d[k].every(i=>i.cos?.length)))}
 catch{el.innerHTML='<p class="warn" role="status">관련 종목 자료를 불러오지 못했습니다. 새로고침해 주세요.</p>';return}
 turn();document.fonts?.ready?.then(()=>list.length&&all());
}
