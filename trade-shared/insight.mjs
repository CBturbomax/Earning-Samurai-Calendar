/* 화면 맨 위 「수출과 관련 종목」 — 품목 목록 · 월별 금액/전년비/주가 · 회사별 매출 상관 · 수출 증가율×주가 지도.
   자료는 japan-exports/scripts/insight.py 가 만든다. 위쪽은 글자(HTML)만 만드는 함수, 맨 아래 mountInsight() 만 화면을 만진다. */
import {esc,pct,tone,amount,textWidth,place,gutter,frame,bars,growth,dateAxis,open as openSvg,yearLines} from './chart.mjs?v=20261228a';
import {loadJson} from './load.mjs?v=20261228a';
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

export const shift=(m,n)=>{const t=+m.slice(0,4)*12+ +m.slice(5)-1+n;return `${Math.floor(t/12)}-${String(t%12+1).padStart(2,'0')}`};
export const gap=(a,b)=>(+b.slice(0,4)-+a.slice(0,4))*12+ +b.slice(5)-+a.slice(5);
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
const LINE={item:ITEM,sales:SALES,price:'#fff'};
const cash=(v,cur)=>cur==='JPY'?`${amount(v/1e3)} bil JPY`:cur==='KRW'?`${amount(v/100)}억원`:`${amount(v)} mil ${cur}`;
/** 카드 한 장의 세 줄: 품목(최근 석 달 합) · 매출(분기) · 주가(월말). 셋이 다 있는 첫해의 평균을 100 으로 놓는다. */
export function trio(d,c,{px,amt}){
 const first=shift(d.month,1-d.v.length),p=px[c.key]||[first,[]],a=amt?.[c.key],sale=a?.[c.sales],last=[d.month,shift(p[0],p[1].length-1)].sort().at(-1);
 const start=p[1].length<24?first:[first,p[0]].sort().at(-1),all=Array.from({length:gap(start,last)+1},(_,i)=>shift(start,i));
 const item=all.map(m=>{const v=[0,1,2].map(k=>valueAt(d,d.v,shift(m,-k)));return v.some(x=>x==null)?null:v[0]+v[1]+v[2]});
 const sales=all.map(m=>{if(!sale||+m.slice(5)%3)return null;return sale[1][order(`${+m.slice(5)/3}Q${m.slice(2,4)}`)-order(sale[0])]??null});
 const from=Math.max(0,all.findIndex((_,i)=>item[i]!=null)),cut=x=>x.slice(from),months=cut(all),raw={item:cut(item),sales:cut(sales),price:cut(all.map(m=>priceAt(p,m)))};
 const index=v=>{const f=v.slice(0,12).filter(x=>x>0),b=f.reduce((x,y)=>x+y,0)/f.length;return f.length?v.map(x=>x>0?x/b*100:null):v.map(()=>null)};
 return {months,raw,cur:a?.cur||'',index:Object.fromEntries(Object.entries(raw).map(([k,v])=>[k,index(v)]))};
}
/** 세 줄을 한 눈금(로그)에 겹치고, 품목과 주가가 벌어진 폭을 옅게 칠한다. */
export function trioSvg(t,{width,height,flow,label}){
 const n=t.months.length,left=4,right=Object.values(t.index).some(v=>Math.round(v.findLast(z=>z!=null)??0)>999)?92:78,top=14,bottom=height-28,every=Object.values(t.index).flat().filter(v=>v>0).map(Math.log),lo=Math.min(...every),hi=Math.max(...every);
 const x=i=>left+i*(width-left-right)/Math.max(1,n-1),y=v=>top+(hi-Math.log(v))/(hi-lo||1)*(bottom-top),at=k=>t.index[k].map((v,i)=>v==null?null:[x(i),y(v)]).filter(Boolean);
 const xy=p=>p.map(v=>v.toFixed(1)).join(','),both=t.months.map((_,i)=>i).filter(i=>t.index.item[i]!=null&&t.index.price[i]!=null);
 // 같은 쪽이 앞선 달끼리 한 덩어리로 칠한다(달마다 나누면 이음매가 보인다)
 const a=t.index.item,b=t.index.price,runs=[];both.slice(1).forEach((i,k)=>{const h=both[k],up=a[i]+a[h]>=b[i]+b[h],now=runs.at(-1);if(now?.up===up&&now.at.at(-1)===h)now.at.push(i);else runs.push({up,at:[h,i]})});
 const fill=runs.map(r=>`<polygon points="${[...r.at.map(i=>xy([x(i),y(a[i])])),...r.at.toReversed().map(i=>xy([x(i),y(b[i])]))].join(' ')}" fill="${r.up?ITEM:'#fff'}"/>`).join('');
 const names={item:flow,sales:'매출',price:'주가'},ends=Object.keys(names).map(k=>({k,p:at(k).at(-1),v:t.index[k].findLast(v=>v!=null)})).filter(e=>e.p).map(e=>({...e,y:e.p[1]+6})).sort((a,b)=>a.y-b.y);
 for(let i=1;i<ends.length;i++)ends[i].y=Math.max(ends[i].y,ends[i-1].y+20);
 for(let i=ends.length-1,m=bottom+6;i>=0;i--,m-=20)ends[i].y=Math.min(ends[i].y,m);
 const years=[...new Set(t.months.map(m=>m.slice(0,4)))].map(Y=>{const own=t.months.map((m,i)=>[m,i]).filter(([m])=>m.startsWith(Y)).map(([,i])=>i),a=own[0],b=own.at(-1),mid=(x(a)+x(b))/2;return (a?`<line x1="${x(a-.5).toFixed(1)}" x2="${x(a-.5).toFixed(1)}" y1="6" y2="${bottom+6}" stroke="#2c3944"/>`:'')+(x(b)-x(a)>34?`<text x="${mid.toFixed(1)}" y="${height-5}" text-anchor="middle" font-size="15" class="q">${Y}</text>`:'')}).join('');
 return `<svg class="il" viewBox="0 0 ${width} ${height}" width="${width}" height="${height}" data-left="${left}" data-step="${((width-left-right)/Math.max(1,n-1)).toFixed(4)}" data-n="${n}" role="img" aria-label="${esc(label)}">${years}<g opacity=".17">${fill}</g>`+
  ['price','item','sales'].map(k=>`<polyline fill="none" stroke="${LINE[k]}" stroke-width="${k==='price'?2.5:3.5}" stroke-linejoin="round" stroke-linecap="round" points="${at(k).map(xy).join(' ')}"/>`).join('')+
  at('sales').map(p=>`<circle cx="${p[0].toFixed(1)}" cy="${p[1].toFixed(1)}" r="4" fill="${SALES}"/>`).join('')+
  ends.map(e=>`<text x="${width-right+10}" y="${e.y.toFixed(1)}" font-size="17" class="v" style="fill:${LINE[e.k]}">${names[e.k]} ${Math.round(e.v)}</text>`).join('')+`<line class="cur" y1="6" y2="${bottom+6}" stroke="${GOLD}" stroke-width="1.5" visibility="hidden"/></svg>`;
}
export const routeHtml=d=>d.route?`<span class="irt">${esc(d.route[0])} <i>→</i> ${esc(d.route[1])}</span>`:'';
/** 세 가지 상관 — 높을수록 이 통계로 그 회사를 읽을 수 있다. */
export const linksHtml=(c,flow)=>[[`${flow}·매출`,c.r],[`${flow}·주가`,c.pi],['매출·주가',c.ps]].filter(([,v])=>v!=null).map(([name,v])=>`<span class="${v>=.6?'hi':''}">${name} <b>${v.toFixed(2)}</b><u><s style="width:${Math.max(0,Math.round(v*100))}%"></s></u></span>`).join('');
/** 카드 머리의 숫자 셋. at 을 주면 그 달의 실제 값. */
export function trioNow({d,c,price},t,flow,unit,at){
 if(at!=null){const m=t.months[at],q=t.raw.sales.map((v,i)=>[v,i]).filter(([v,i])=>v!=null&&i<=at).at(-1),v=t.raw.item[at],p=t.raw.price[at];
  return `<span class="a">${flow} <small>${+m.slice(0,4)}년 ${+m.slice(5)}월까지 3개월</small><b>${v==null?'–':`${amount(v/1e6)} ${unit}`}</b></span><span class="b">${saleName(c)} <small>${q?`${+t.months[q[1]].slice(5)/3}Q${t.months[q[1]].slice(2,4)}`:''}</small><b>${q?cash(q[0],t.cur):'–'}</b></span><span class="c">주가 <small>월말</small><b>${priceText(p)||'–'}</b></span>`}
 const q=Object.keys(c.comp).sort((a,b)=>order(a)-order(b)).at(-1);
 return `<span class="a">${flow} <small>최근 3개월 YoY</small><b>${pct(d.y3)}</b></span><span class="b">${saleName(c)} <small>${q} YoY</small><b>${pct(c.comp[q])}</b></span><span class="c">주가 <small>3개월 등락</small><b>${pct(price)}</b></span>`;
}
export const TABS=[['상관 높은 순',GOLD],...ZONES];
export const tabsHtml=(sets,on)=>TABS.map(([name,color],i)=>`<button type="button" data-tab="${i}" aria-pressed="${i===on}" style="--z:${color}">${name} <b>${sets[i].length}</b></button>`).join('');
/** 종목 카드 — 회사 · 어디에서 어디로 · 세 줄 · 상관 셋. */
export function cardsHtml(rows,data,on,co,{flow,unit,width,height}){
 return rows.map((row,i)=>{const {d,c,zone}=row,t=trio(d,c,data),z=ZONES[zone];
  return `<article data-item="${esc(d.id)}" data-co="${esc(c.key)}" data-card="${i}" class="${d.id===on&&c.key===co?'on':''}"><header><button type="button" data-item="${esc(d.id)}" data-co="${esc(c.key)}" aria-pressed="${d.id===on&&c.key===co}">${esc(c.co)}</button>${z?`<em style="--z:${z[1]}">${z[0]}</em>`:''}<p>${routeHtml(d)}<strong>${esc(d.route?.[2]||d.name)}</strong></p></header><div class="izv">${trioNow(row,t,flow,unit)}</div>${trioSvg(t,{width,height,flow,label:`${c.co} ${d.name} ${flow} · 매출 · 주가`})}<div class="izr">${linksHtml(c,flow)}</div></article>`}).join('')||'<p class="izo">해당 종목 없음</p>';
}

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
 return `<table class="ikm"><thead><tr><th></th>${cols.map(c=>`<th>${esc(c.co)}</th>`).join('')}</tr></thead><tbody>${rows.map(d=>`<tr class="${d.id===on?'on':''}"><th><button type="button" data-item="${esc(d.id)}" aria-pressed="${d.id===on}">${esc(d.name)} <i class="${tone(d.y3)}">${pct(d.y3)}</i></button></th>${cols.map(k=>{const c=d.cos.find(c=>c.key===k.key);return c?`<td><button type="button" data-item="${esc(d.id)}" data-co="${esc(c.key)}" aria-pressed="${d.id===on&&c.key===co}" style="background:rgba(255,176,32,${(Math.max(0,c.r-.3)*.75).toFixed(2)})">${c.r.toFixed(2)}</button></td>`:'<td></td>'}).join('')}</tr>`).join('')}</tbody></table>`;
}
/** 어느 매출인지 늘 이름을 붙인다: 전사 매출 · 화장품부문 매출 · 유럽 매출. */
export const saleName=c=>`${esc(c.sales||'전사')} 매출`;
/** 전사·사업부·지역 — 같은 회사를 어느 매출로 견주는지 고르는 단추. */
export const basesHtml=(c,on)=>!c.by?'':[c,...c.by].map((b,i)=>`<button type="button" data-by="${i}" aria-pressed="${i===on}">${saleName(b)} <strong>${b.r.toFixed(2)}</strong></button>`).join('');
export function companiesHtml(d,on){
 return d.cos.map((c,i)=>`<button type="button" data-co="${esc(c.key)}" aria-pressed="${c.key===on}" class="${c.r<.6?'low':''}"><b>${esc(c.co)}</b><em>${saleName(c)}</em><strong>${c.r.toFixed(2)}</strong><small>${grade(c.r)}</small><u><s style="width:${Math.max(0,Math.round(c.r*100))}%;background:${COLORS[i%COLORS.length]}"></s></u></button>`).join('');
}
/** 품목 하나만 봐도 매출이 보이는 회사 — 회사마다 가장 잘 맞는 품목·사업부 하나, 상관 0.8 이상을 높은 순으로. */
export function bestPairs(list){
 const best=new Map();
 for(const d of list)for(const c of d.cos)if(c.r>=.8&&c.r>(best.get(c.key)?.c.r??0))best.set(c.key,{d,c});
 return [...best.values()].sort((a,b)=>b.c.r-a.c.r);
}
/** 중소형(연 매출 기준, insight.py 의 SMALL)을 먼저 — 덜 알려졌지만 통계로 매출이 보이는 회사를 따로 모은다. */
export function bestHtml(list,on,co,show){
 const all=bestPairs(list),now=new Set(fresh(list)),cell=({d,c})=>`<button type="button" data-item="${esc(d.id)}" data-co="${esc(c.key)}" aria-pressed="${d.id===on&&c.key===co}"><b>${esc(c.co)}</b><strong>${c.r.toFixed(2)}</strong><small>${esc(d.name)} · ${saleName(c)}${now.has(d)?'':` · ${+d.month.slice(5)}월`}</small><i class="${tone(d.y3)}">${pct(d.y3)}</i></button>`;
 return [['중소형주',all.filter(p=>p.c.small)],['대형주',all.filter(p=>!p.c.small)]].filter(([,rows])=>rows.length).map(([name,rows])=>`<h4>${name}</h4><div class="ibg">${rows.slice(0,show).map(cell).join('')}</div>`).join('');
}
export function nowHtml(d,q,flow,color=COLORS[0]){
 const v=itemAt(d,q),c=d.comp[q];
 return `<span class="a">${flow} YoY <b>${v==null?'':pct(v)}</b></span><span class="b" style="color:${color}">${saleName(d)} YoY <b>${c==null?'':pct(c)}</b></span><em>${q}</em>`;
}
export function frameHtml(list,flow){
 const f=flow.split(' ').at(-1);
 return `<div class="ih"><h2>${flow}과 관련 종목</h2><i>${period(newest(list))} YoY</i></div><div class="ig">`+
  `<div class="ia"><h3>종목별 ${f} · 매출 · 주가 <small>첫해 평균 = 100 · 매출 상관 0.7 이상</small></h3><div class="izt" role="group" aria-label="종목 갈래"></div><div class="iz"></div><div class="izm"></div></div>`+
  `<div class="ils" role="group" aria-label="품목"></div>`+
  `<div class="ibx"><div class="itt"><h3 class="ict"></h3><p class="ird" aria-live="polite"></p></div><div class="ico" role="group" aria-label="회사 매출과의 상관"></div><div class="ikw"></div>`+
  `<div class="i2"><div class="imo"><h4>${f} 금액 <small class="un"></small></h4><div class="ip p1"></div><h4>${f} YoY <small>(%)</small></h4><div class="ip p2"></div><h4>주가 <span class="ilp"></span></h4><div class="ip p3"></div></div>`+
  `<div class="ic"><h4 class="ich"></h4><div class="iby" role="group" aria-label="견줄 매출"></div><p class="isc"></p><p class="ilg" aria-live="polite"></p><div class="ip"></div></div></div></div>`+
  `<div class="ibp"><h3>매출 상관 높은 종목 <small>회사마다 가장 잘 맞는 품목 · 오른쪽은 품목 YoY</small></h3><div class="ibl" role="group" aria-label="매출 상관 높은 종목"></div></div></div>`;
}

/** flow() 가 지금 화면(jp·ex·im)을 알려 준다. units = 화면별 금액 단위 이름(자료는 100만으로 나눈다). */
export async function mountInsight(el,{path,market,words,units}){
 let data=null,list=[],on='',co='',by=0,range=null,hist=[],span=null,past=[],drag=null,tab=0,more=0,deck=[];
 const $=s=>el.querySelector(s),word=()=>words[market()],item=()=>list.find(d=>d.id===on),pick=()=>{const d=item(),i=Math.max(0,d.cos.findIndex(c=>c.key===co));return {...d,...d.cos[i],...(by?d.cos[i].by?.[by-1]:null),color:COLORS[i%COLORS.length]}};
 const wide=s=>Math.floor($(s).clientWidth),shown=()=>shownQuarters(pick(),range,wide('.ic .ip'));
 const months=()=>{const all=monthsOfItem(item(),data.px);return span==='full'?all:span?all.filter(m=>m>=span[0]&&m<=span[1]):all.slice(-(wide('.p1')<520?13:25))};
 const legend=q=>{const d=pick();$('.ilg').innerHTML=nowHtml(d,q||(range&&range!=='full'?shown().at(-1):d.now[0]),word().split(' ').at(-1),d.color)};
 const read=m=>{const d=pick(),v=valueAt(d,d.v,m),g=valueAt(d,d.g,m),p=priceAt(data.px[d.key],m);$('.ird').innerHTML=`<em>${+m.slice(0,4)}년 ${+m.slice(5)}월</em>`+(v==null?'':`<b>${amount(v/1e6)}</b><small>${units[market()]}</small><i class="${tone(g)}">${pct(g)}</i>`)+(p==null?'':`<span style="color:${d.color}">${esc(d.co)} ${priceText(p)}</span>`)};
 const monthly=()=>{const d=pick(),ms=months(),w=wide('.p1'),values=ms.map(m=>{const v=valueAt(d,d.v,m);return v==null?null:v/1e6}),left=gutter(values,w),small=w<520;
  $('.p1').innerHTML=bars({months:ms,values,left,width:w,height:small?220:240,latest:d.month,label:`${d.name} 월별 금액`});
  $('.p2').innerHTML=growth({months:ms,values:ms.map(m=>valueAt(d,d.g,m)),left,width:w,height:210,color:ITEM,label:`${d.name} 월별 전년비`});
  $('.p3').innerHTML=priceSvg(d,data.px,{months:ms,width:w,height:230,left,on:d.key});read(d.month)};
 const quarterly=()=>{const d=pick(),w=wide('.ic .ip'),tall=w<520?300:innerWidth>1500?600:440;$('.ic .ip').innerHTML=linesSvg(d,{quarters:shown(),width:w,height:tall,flow:word(),color:d.color});legend()};
 const cards=()=>{const sets=zones(list,data.px);if(!sets[tab].length)tab=0;const w=$('.iz').clientWidth,n=innerWidth>=1120?3:innerWidth>=760?2:1,step=n===1?3:n*2,show=step*(more+1),box=Math.floor((w-(n-1)*18)/n);
  deck=sets[tab].slice(0,show);$('.izt').innerHTML=tabsHtml(sets,tab);
  $('.iz').innerHTML=cardsHtml(deck,data,on,co,{flow:word().split(' ').at(-1),unit:units[market()],width:box-36,height:n===1?260:300});$('.izm').innerHTML=sets[tab].length>show?`<button type="button" data-more>더 보기 <b>${sets[tab].length-show}</b></button>`:''};
 const detail=()=>{const d=pick(),f=word().split(' ').at(-1);
  $('.ict').innerHTML=`${esc(d.name)} ${routeHtml(d)} <span class="tag" style="background:${TONE[d.sig]}">${d.sig}</span>`;$('.un').textContent=`(${units[market()]})`;
  const kin=family(list,d),many=kin.length>1;$('.ico').innerHTML=many?'<span>세부 품목 × 회사 매출 상관</span>':`<span>매출 상관</span>${companiesHtml(d,d.key)}`;$('.ikw').innerHTML=many?matrixHtml(kin,on,d.key):'';
  $('.ich').innerHTML=`${f}과 <a href="../?co=${encodeURIComponent(d.key)}">${esc(d.co)}</a> ${saleName(d)}`;
  $('.isc').innerHTML=`<b style="color:${d.color}">상관 ${d.r.toFixed(2)}</b><span>${grade(d.r)}</span><span>${d.n}개 분기 중 ${d.same}개 같은 방향</span>${d.lag?'<span>매출은 한 분기 뒤</span>':''}`+[[`${f}·주가`,d.pi],['매출·주가',d.ps]].filter(x=>x[1]!=null).map(([n,v])=>`<span>${n} 상관 <strong>${v.toFixed(2)}</strong></span>`).join('');$('.iby').innerHTML=basesHtml(d.cos.find(c=>c.key===d.key),by);
  $('.ilp').innerHTML=d.cos.map((c,i)=>{const p=data.px[c.key];return p?`<span style="color:${COLORS[i%COLORS.length]}">${esc(c.co)}${p[2]==null?'':' '+pct(p[2])}</span>`:''}).join('')+'<small>3개월 등락</small>';
  const top=bestHtml(list,on,d.key,innerWidth<=960?12:30);$('.ibl').innerHTML=top;$('.ibp').hidden=!top;
  cards();
  monthly();quarterly()};
 const all=()=>{
  if(!list.length){el.innerHTML='';el.hidden=true;return}
  el.hidden=false;if(!$('.ig'))el.innerHTML=frameHtml(list,word());
  $('.ils').innerHTML=listHtml(leads(list),item().kin||on,innerWidth<=960?5:9);detail();
 };
 const turn=()=>{tab=more=0;list=data?.[market()]||[];on=(groups(leads(list),1)[0][0]||list[0])?.id||'';co=item()?.cos[0].key||'';by=0;range=span=null;hist=[];past=[];el.innerHTML='';all()};
 const choose=(id,key)=>{const next=id?list.find(d=>d.id===id):item();if(!next||next.id===on&&(!key||key===co))return;const moved=next.id!==on;on=next.id;co=key||next.cos[0].key;by=0;if(moved){range=span=null;hist=[];past=[]}
  const f=el.querySelector('button:focus'),back=f?(f.dataset.item?`${f.closest('.ikw')?'.ikw':f.closest('.ibl')?'.ibl':f.closest('.iz')?'.iz':'.ils'} [data-item="${f.dataset.item}"]${f.dataset.co?`[data-co="${f.dataset.co}"]`:''}`:`.ico [data-co="${f.dataset.co}"]`):'';moved?all():detail();if(back)el.querySelector(back)?.focus({preventScroll:true})};
 el.addEventListener('click',e=>{const t=e.target.closest('[data-tab],[data-more],[data-item],[data-co],[data-by]');if(!t)return;if(t.dataset.tab!=null||t.dataset.more!=null){const next=t.dataset.tab;if(next!=null){tab=+next;more=0}else more++;cards();if(next!=null)$(`[data-tab="${tab}"]`)?.focus({preventScroll:true});return}if(t.dataset.by){by=+t.dataset.by;range=null;hist=[];detail();return el.querySelector(`.iby [data-by="${by}"]`)?.focus({preventScroll:true})}choose(t.dataset.item,t.dataset.co);if(t.closest?.('.iz,.ibl'))$('.ibx').scrollIntoView({behavior:'smooth',block:'start'})});
 const col=(e,svg)=>{const r=svg.getBoundingClientRect(),s=svg.dataset;return Math.max(0,Math.min(s.n-1,Math.floor((e.clientX-r.left-s.left)/s.step)))};
 const mates=svg=>svg.closest('.imo')?[...el.querySelectorAll('.imo svg')]:[svg];
 const band=(svg,a,b,back)=>{for(const one of mates(svg)){const s=one.dataset,r=one.querySelector('.band');r.setAttribute('x',a==null?0:+s.left+s.step*Math.min(a,b));r.setAttribute('width',a==null?0:s.step*(Math.abs(b-a)+1));r.classList.toggle('back',!!back);one.querySelectorAll('text[data-i]').forEach(t=>t.classList.toggle('on',a!=null&&a===b&&+t.dataset.i===a))}};
 // 카드 위에서는 그 달의 실제 값을 머리에 보인다
 let held=null;const point=(card,at)=>{const row=deck[card.dataset.card],t=trio(row.d,row.c,data),line=card.querySelector('.cur'),svg=line.ownerSVGElement.dataset;card.querySelector('.izv').innerHTML=trioNow(row,t,word().split(' ').at(-1),units[market()],at);line.setAttribute('visibility',at==null?'hidden':'visible');if(at!=null){const x=+svg.left+at*svg.step;line.setAttribute('x1',x);line.setAttribute('x2',x)}};
 const drop=()=>{if(held&&el.contains(held.card))point(held.card);held=null};
 el.addEventListener('pointermove',e=>{const svg=e.target.closest?.('.iz svg');if(!svg)return drop();const s=svg.dataset,card=svg.closest('[data-card]'),at=Math.max(0,Math.min(s.n-1,Math.round((e.clientX-svg.getBoundingClientRect().left-s.left)/s.step)));if(held?.card===card&&held.at===at)return;if(held&&held.card!==card)drop();held={card,at};point(card,at)});
 el.addEventListener('pointerleave',drop);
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
 try{data=await loadJson(path,d=>d?.px&&Array.isArray(d[market()])&&['jp','ji','ex','im','ee','ei','sx','si'].every(k=>(d[k]||[]).every(i=>i.cos?.length)))}
 catch{el.innerHTML='<p class="warn" role="status">관련 종목 자료를 불러오지 못했습니다. 새로고침해 주세요.</p>';return}
 turn();document.fonts?.ready?.then(()=>list.length&&all());
}
