/* 수출입으로 본 종목의 맨 위 — 매출 발표 전 분기의 수출입이 지난 분기보다 빨라진 곳·꺾인 곳.
   fanSvg: 회사마다 선 하나를 한 그림에. miniSvg: 회사 한 곳의 수출입 YoY와 그 매출 YoY. 고르는 규칙은 japan-exports/scripts/insight.py 의 turns(). */
import {esc,pct,tone} from '../trade-shared/chart.mjs?v=20261228e';
import {wordOf,saleLines,wide,qi,ql} from '../trade-shared/tape.mjs?v=20261228e';
import {flag,nation,tick,placeHtml} from './flags.mjs?v=20261228e';
export const QUARTERS=13,GROUPS=[['a',1,-1],['b',1,1],['c',0,1],['d',0,-1]];
const ITEM='#5B9BD5',NAME='#8cc4f7',SALES='#E0702F',SNAME='#ff8f4d',GOLD='#FFB020',MUTE='#9fb0bd',UP='#ff5c5c',DOWN='#4c9aff',LINES=['#FFB020','#8cc4f7','#ff8f4d','#8FD3C1','#c9a7ff','#ffffff'];
const cut=v=>Math.max(-45,Math.min(130,v)),shade=v=>v>0?UP:v<0?DOWN:'#fff';
const word=(x,y,t,fill,size,at='middle',more='')=>`<text x="${x.toFixed(1)}" y="${y.toFixed(1)}" fill="${fill}" font-size="${size}" text-anchor="${at}" ${more}>${t}</text>`;
const path=(points,color,width,more='')=>{let d='',on=false;for(const p of points){if(!p){on=false;continue}d+=`${on?'L':'M'}${p[0].toFixed(1)} ${p[1].toFixed(1)}`;on=true}return `<path d="${d}" fill="none" stroke="${color}" stroke-width="${width}" stroke-linejoin="round" stroke-linecap="round" ${more}/>`};
/** 회사 줄 → 그리는 데 쓰는 값. 업종은 co 에서, 숫자는 품목 줄에서 가져온다. */
export function turnRows(data){
 return (data.turn||[]).map(t=>{const row=data.co.find(r=>r.key===t.key),d=data[t.ev[0]]?.find(d=>d.id===t.ev[1]),c=d?.cos.find(c=>c.key===t.key);if(!row||!c)return null;
  const end=qi(t.now[0]),qs=Array.from({length:QUARTERS},(_,i)=>ql(end-QUARTERS+1+i)),p=data.px?.[t.key];
  return {...t,row,d,c,sec:row.sec,co:row.co,flow:wordOf(t.ev[0],d),what:d.route?.[2]||d.name,p3:p?.[2]??null,px:(p?.[1]||[]).slice(-13),qs,last:qs.indexOf(t.was[0]),item:qs.map((q,i)=>i===QUARTERS-1?t.now[1]:d.item[q]??null),sales:qs.map(q=>c.comp[q]??null)}}).filter(Boolean);
}
/** 같은 품목이 여러 회사에 걸리면 앞에서는 한 번만, 나머지는 뒤로. */
export function spread(rows){const seen=new Set(),first=[],rest=[];for(const r of rows){const k=r.ev.join();(seen.has(k)?rest:first).push(r);seen.add(k)}return [first,rest]}
export const groupOf=r=>r.p3==null||Math.abs(r.p3)<3?null:GROUPS.find(g=>g[1]===r.up&&g[2]===Math.sign(r.p3))[0];
const axis=(i,small)=>(QUARTERS-1-i)%(small?3:2)===0;
export function fanSvg(rows,small){
 const w=small?370:680,h=small?430:520,L=small?20:26,R=small?176:268,top=30,low=h-44,n=QUARTERS,X=i=>L+i*(w-L-R)/(n-1),all=rows.flatMap(r=>r.item).filter(v=>v!=null).map(cut);
 const hi=Math.max(...all,10),lo=Math.min(...all,0),Y=v=>low-10-(cut(v)-lo)/(hi-lo)*(low-top-20),f=small?16:20,gap=small?44:50;
 const ends=rows.map((r,i)=>({r,i,y:Y(r.now[1])})).sort((a,b)=>a.y-b.y);ends.forEach((e,i)=>{if(i)e.y=Math.max(e.y,ends[i-1].y+gap)});
 let floor=h-34;for(let i=ends.length-1;i>=0;i--){ends[i].y=Math.min(ends[i].y,floor);floor=ends[i].y-gap}
 const x=X(n-1),half=(X(1)-X(0))/2;
 let s=`<rect x="${(x-half).toFixed(1)}" y="${top-14}" width="${(half*2).toFixed(1)}" height="${low-top+20}" fill="#fff" opacity=".07"/><line x1="0" x2="${(x+half).toFixed(1)}" y1="${Y(0).toFixed(1)}" y2="${Y(0).toFixed(1)}" stroke="#53626f"/>`+word(0,Y(0)-6,'0%',MUTE,13,'start');
 rows[0].qs.forEach((q,i)=>{if(axis(i,small))s+=word(X(i),h-12,q,i===n-1?GOLD:MUTE,small?13:16)});
 if(!small)s+=word(w-2,16,'주가 3개월','#c3ced7',14,'end');
 for(const {r,i,y} of ends){const c=LINES[i%LINES.length],p=r.item.map((v,j)=>v==null?null:[X(j),Y(v)]),tail=p.slice(Math.max(0,r.last)),left=x+(small?22:32);
  s+=`<g class="fl1" data-open="${esc(r.key)}" data-at="fan" tabindex="0" role="button" aria-label="${esc(r.co)} 차트"><rect x="${left-6}" y="${(y-f).toFixed(1)}" width="${w-left+6}" height="${gap-3}" fill="transparent"/>${path(p,'transparent',16,'pointer-events="stroke"')}${path(p.slice(0,Math.max(0,r.last)+1),c,3,'class="old"')}${path(tail,c,small?5:6)}`+
   tail.filter(Boolean).map(q=>`<circle cx="${q[0].toFixed(1)}" cy="${q[1].toFixed(1)}" r="${small?5:6}" fill="${c}"/>`).join('')+`<g class="val">${p.map((q,j)=>q&&j<n-1&&(!small||axis(j,small))?word(q[0],q[1]-11,pct(r.item[j]),c,small?13:15):'').join('')}</g>`+
   `<path d="M${(x+8).toFixed(1)} ${p.at(-1)[1].toFixed(1)}L${(left-6).toFixed(1)} ${(y-4).toFixed(1)}" stroke="${c}" stroke-width="1.5"/>`+flag(nation(r.key),small?11:14).replace('<svg ',`<svg x="${left.toFixed(1)}" y="${(y-(small?12:14)).toFixed(1)}" `)+
   word(left+(small?21:27),y,`${esc(r.co)} <tspan>${pct(r.now[1])}</tspan>`,c,Math.min(f,(w-left-(small?26:104))/wide(`${r.co} ${pct(r.now[1])}`)).toFixed(1),'start')+
   (t=>word(left,y+(small?17:19),`${esc(r.what)} ${r.flow}${small&&r.p3!=null?` <tspan fill="${shade(r.p3)}">주가 ${pct(r.p3)}</tspan>`:''}`,'#c3ced7',Math.min(small?12.5:14.5,(w-left-(small?4:74))/wide(t)).toFixed(1),'start'))(`${r.what} ${r.flow}${small&&r.p3!=null?` 주가 ${pct(r.p3)}`:''}`)+(!small&&r.p3!=null?word(w-2,y+7,pct(r.p3),shade(r.p3),21,'end'):'')+'</g>'}
 return `<svg class="fan" viewBox="0 0 ${w} ${h}" role="group" aria-label="${rows.map(r=>`${esc(r.co)} ${pct(r.now[1])}`).join(', ')}">${s}</svg>`;
}
/** 수출입 YoY(파랑)와 그 매출 YoY(주황). 매출이 아직 안 나온 분기는 옅은 띠로 두고 「발표 전」. */
export function miniSvg(r,small){
 const w=small?360:660,h=small?230:250,f=small?12:15,L=small?20:26,R=small?100:138,n=QUARTERS,top=24,low=h-28,X=i=>L+i*(w-L-R)/(n-1),{item:a,sales:b}=r,all=[...a,...b].filter(v=>v!=null).map(cut);
 const hi=Math.max(...all,10),lo=Math.min(...all,0),Y=v=>low-24-(cut(v)-lo)/(hi-lo)*(low-24-top),half=(X(1)-X(0))/2,at=t=>t.map((v,i)=>v==null?null:[X(i),Y(v)]),pa=at(a),pb=at(b),x=X(n-1),from=X(r.last+1)-half;
 let s=`<rect x="${from.toFixed(1)}" y="2" width="${(w-from).toFixed(1)}" height="${low-2}" fill="#fff" opacity=".07"/><line x1="0" x2="${w}" y1="${Y(0).toFixed(1)}" y2="${Y(0).toFixed(1)}" stroke="#53626f"/>`+path(pb,SALES,3.5)+path(pa,ITEM,4);
 const l=pb[r.last];s+=`<path d="M${l[0].toFixed(1)} ${l[1].toFixed(1)}H${x.toFixed(1)}" stroke="${SALES}" stroke-width="2.5" stroke-dasharray="3 6"/>`;
 r.qs.forEach((q,i)=>{if(axis(i,small))s+=word(X(i),h-7,q,i===n-1?GOLD:MUTE,small?12:14);
  if(pb[i])s+=`<circle cx="${pb[i][0].toFixed(1)}" cy="${pb[i][1].toFixed(1)}" r="${small?3.5:4.5}" fill="${SALES}"/>`;if(pa[i]&&i<n-1)s+=`<circle cx="${pa[i][0].toFixed(1)}" cy="${pa[i][1].toFixed(1)}" r="${small?3.5:4.5}" fill="${ITEM}"/>`;
  if(i===n-1||small&&i!==r.last&&!axis(i,small))return;const over=pb[i]==null||pa[i]&&a[i]>=b[i];
  if(pa[i])s+=word(pa[i][0],pa[i][1]+(over?-9:f+7),pct(a[i]),NAME,f);if(pb[i])s+=word(pb[i][0],pb[i][1]+(over?f+7:-9),pct(b[i]),SNAME,f)});
 const big=small?20:25,g=small?12.5:15,names=saleLines(r.c,R-20,g);if(wide(names.at(-1)+' YoY')*g>R-18)names.push('YoY');else names[names.length-1]+=' YoY';
 const ta=big+g+4,tb=big*.8+names.length*(g+3)+2,ya=pa[n-1][1]-big*.55,yb=l[1]-big*.45;let up=ya<=yb,p=up?[ya,yb]:[yb,ya],[h0,h1]=up?[ta,tb]:[tb,ta];
 if(p[1]<p[0]+h0+6){const over=p[0]+h0+6-p[1];p=[p[0]-over/2,p[1]+over/2]}const down=p[1]+h1-low+4;if(down>0)p=[Math.min(p[0],p[1]-down-h0-6),p[1]-down];if(p[0]<4)p=[4,Math.max(p[1],4+h0+6)];
 const [A,B]=up?p:[p[1],p[0]],tx=x+(small?11:15);
 s+=`<circle cx="${x.toFixed(1)}" cy="${pa[n-1][1].toFixed(1)}" r="${small?6:8}" fill="${NAME}" stroke="#fff" stroke-width="2"/>`+word(tx,A+big*.85,pct(a[n-1]),NAME,big,'start')+word(tx,A+big*.85+g+3,`${r.flow} YoY`,NAME,g,'start')+
  word(tx,B+big*.7,'발표 전',SNAME,big*.75,'start')+names.map((t,i)=>word(tx,B+big*.7+(i+1)*(g+3),esc(t),SNAME,g,'start')).join('');
 return `<svg class="mini" viewBox="0 0 ${w} ${h}" role="img" aria-label="${esc(r.co)} ${esc(r.what)} ${r.flow} YoY ${pct(r.now[1])}">${s}</svg>`;
}
function priceSvg(r,small){
 const w=small?170:380,h=46,v=r.px.filter(x=>x!=null);if(v.length<5)return '';const hi=Math.max(...v),lo=Math.min(...v),p=v.map((x,i)=>[4+i*(w-12)/(v.length-1),h-7-(x-lo)/(hi-lo||1)*(h-14)]),k=p.length-4;
 return `<svg viewBox="0 0 ${w} ${h}" aria-hidden="true">${path(p.slice(0,k+1),'#7b8a97',3)}${path(p.slice(k),shade(r.p3),4.5)}<circle cx="${p.at(-1)[0]}" cy="${p.at(-1)[1].toFixed(1)}" r="5" fill="#fff"/></svg>`;
}
export const miniHtml=(r,small,g)=>`<article class="tm" data-open="${esc(r.key)}" data-at="${g}" tabindex="0" role="button" aria-label="${esc(r.co)} 차트"><h3>${flag(nation(r.key),small?18:21)}${esc(r.co)}<small>${esc(tick(r.key))}</small></h3>`+
 `<p class="tr">${r.d.route?`${placeHtml(r.d.route[0],15)}<u>→</u>${placeHtml(r.d.route[1],15)}`:''}<b>${esc(r.what)} ${r.flow}</b></p>${miniSvg(r,small)}<p class="tmp"><span>주가 3개월</span>${priceSvg(r,small)}<strong class="${tone(r.p3)}">${pct(r.p3)}</strong></p></article>`;
const mark=up=>`<i class="${up?'up':'dn'}">${up?'▲':'▼'}</i>`;
/** more: 갈래마다 더 펼친 횟수, open: {at,html} — 눌러서 연 회사의 큰 차트를 그 자리 아래에 놓는다. */
export function turnsHtml(rows,small,more={},open=null){
 if(!rows.length)return '';const slot=at=>`<div class="tno" data-slot="${at}">${open?.at===at?open.html:''}</div>`,fans=[[1,'수출입 빨라짐'],[0,'수출입 꺾임']].map(([up,name])=>[up,name,spread(rows.filter(r=>r.up===up))[0].slice(0,6)]).filter(f=>f[2].length);
 return `<div class="tnf">${fans.map(([up,name,list])=>`<section class="tn"><h2>${name} ${mark(up)}</h2>${fanSvg(list,small)}</section>`).join('')}</div>${slot('fan')}`+
  GROUPS.map(([g,up,price])=>{const list=spread(rows.filter(r=>groupOf(r)===g)).flat(),n=2*(1+(more[g]||0));return list.length?`<section class="tng"><h2>수출입 ${mark(up)}<span>주가 ${mark(price>0)}</span></h2><div class="tnm">${list.slice(0,n).map(r=>miniHtml(r,small,g)).join('')}</div>${slot(g)}${list.length>n?`<p class="tnx"><button type="button" data-grow="${g}">더 보기 <b>${list.length-n}</b></button></p>`:''}</section>`:''}).join('');
}
