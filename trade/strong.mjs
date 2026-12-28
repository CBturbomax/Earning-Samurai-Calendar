/* 수출입으로 본 종목의 첫머리 — 이번 분기 수출입, 회사 전체 매출, 영업이익이 모두 강한 회사.
   한 줄에 한 회사: 수출입(다달이) · 매출 · 영업이익(분기) · 주가. 금액은 mil USD, YoY 는 원래 통화 기준. */
import {esc,pct,tone} from '../trade-shared/chart.mjs?v=20261228h';
import {wordOf,tapeOf,rate,qi,ql,mi} from '../trade-shared/tape.mjs?v=20261228h';
import {flag,nation,tick,placeHtml} from './flags.mjs?v=20261228h';
export const FLOW_MIN=20,GROW=15,KEEP=.8,SURE=.5,SHARE=.2,FIRST=6;
const ITEM='#5B9BD5',NAME='#8cc4f7',SALES='#E0702F',SNAME='#ff8f4d',GOLD='#FFB020',MUTE='#9fb0bd',YEARS=5;
const yoy=(a,i)=>a?.[1][i]!=null&&a[1][i-4]>0?(a[1][i]/a[1][i-4]-1)*100:null;
const lastOf=a=>a?a[1].findLastIndex(v=>v!=null):-1;
/** 수출입 +20%↑(직전 분기 속도의 80% 이상 유지, 이번 분기 달마다 +15%↑)이고 그 매출·전사 매출·영업이익이 모두 +15%↑. 꺾임 신호가 있거나 그 매출이 회사의 20%가 안 되면 뺀다. */
export function strongRows(data){
 const falling=new Set((data.turn||[]).filter(t=>!t.up).map(t=>t.key)),out=[];
 for(const row of data.co){
  const a=data.amt?.[row.key],total=a?.[''],op=a?.op,i=lastOf(total),j=lastOf(op);if(i<0||j<0||falling.has(row.key))continue;
  const sales=yoy(total,i),profit=yoy(op,j);if(!(sales>=GROW&&profit>=GROW))continue;
  let best=null;
  row.ev.forEach(([m,id],at)=>{const d=data[m]?.find(d=>d.id===id),c=d?.cos.find(c=>c.key===row.key);if(!c||!d.now||!(d.own||c.r>=SURE))return;
   const q0=Object.keys(c.comp).filter(q=>c.comp[q]!=null).sort((x,y)=>qi(x)-qi(y)).at(-1),was=d.item[q0],[q,now]=d.now;if(q0==null||was==null||now==null||qi(q)<=qi(q0)||now<FLOW_MIN||now<KEEP*was||c.comp[q0]<GROW)return;
   const n=mi(d.month)%3+1;if(d.g.slice(-n).some(v=>v==null||v<GROW))return;
   const part=c.sales?a[c.sales]:null,k=lastOf(part),whole=k<0?null:total[1][qi(part[0])+k-qi(total[0])];if(c.sales&&!(whole>0&&part[1][k]/whole>=SHARE))return;
   const rank=[c.main?1:0,c.r];if(!best||rank[0]>best.rank[0]||rank[0]===best.rank[0]&&rank[1]>best.rank[1])best={rank,at,ev:[m,id],m,d,c,q,now}});
  if(best)out.push({...best,key:row.key,co:row.co,sec:row.sec,sales,profit,sq:ql(qi(total[0])+i),pq:ql(qi(op[0])+j),score:Math.min(best.now,sales,profit)});
 }
 return out.sort((a,b)=>b.score-a.score);
}
/** 그림 네 칸의 값. 다섯 해를 같은 가로 자리에 놓는다. */
export function panels(r,data){
 const z=tapeOf({m:r.m,d:r.d,c:{...r.c,co:r.co},flow:wordOf(r.m,r.d)},data),from=(Math.floor(z.end/12)-YEARS+1)*12,a=data.amt[r.key],month=t=>`${Math.floor(t/12)}년 ${t%12+1}월`;
 const at=Object.fromEntries(z.months.map(x=>[x.t,x])),months=Array.from({length:YEARS*12},(_,i)=>at[from+i]||{t:from+i,v:null,y:null,p:null});
 const quarters=s=>Array.from({length:YEARS*4},(_,i)=>{const q=from/3+i,k=q-qi(s[0]),v=s[1][k]??null,x=rate(data.fx,a.cur,q);return {name:ql(q),v:v==null||!x?null:v/x,y:yoy(s,k)}});
 const price=data.px?.[r.key]?.[1]||[],p12=price.at(-1)&&price.at(-13)?(price.at(-1)/price.at(-13)-1)*100:null;
 return {from,flow:months.map(x=>({name:month(x.t),v:x.v,y:x.y})),sales:quarters(a['']),profit:quarters(a.op),price:months.map(x=>({name:month(x.t),v:x.p,y:at[x.t-12]?.p&&x.p?(x.p/at[x.t-12].p-1)*100:null})),p12};
}
const W=300,TOP=27,FOOT=24,num=v=>Math.abs(v)>=9.95?Math.round(v).toLocaleString('en-US'):v.toFixed(1);
const year=(from,h)=>Array.from({length:YEARS},(_,k)=>`<text x="${(W*(k+.5)/YEARS).toFixed(1)}" y="${h-5}" fill="${MUTE}" font-size="15" text-anchor="middle">${from/12+k}년</text>`).join('');
/** 칸 하나. 막대(점)에 올리면 그 달·분기의 값과 YoY 가 위에 뜬다(css). */
export function panelSvg(list,color,from,{line=false,unit=' mil USD',hot=1,label='',h=150,tail=''}={}){
 const known=list.filter(x=>x.v!=null).map(x=>x.v);if(!known.length)return `<svg viewBox="0 0 ${W} ${h}" role="img" aria-label="${esc(label)}">${year(from,h)}</svg>`;
 const n=list.length,step=W/n,hi=Math.max(...known,line?-Infinity:0),lo=line?Math.min(...known)*.85:Math.min(...known,0),low=h-FOOT,Y=v=>low-(v-lo)/(hi-lo||1)*(low-TOP),end=list.findLastIndex(x=>x.v!=null),note=(x,c='')=>`<text class="t ${c}" x="${W-1}" y="16" fill="#fff" font-size="16" text-anchor="end">${c?tail:`${x.name} `}${num(x.v)}${unit}${!c&&x.y!=null?` ${pct(x.y)}`:''}</text>`;
 let s=year(from,h),d='',on=false;
 if(line){list.forEach((x,i)=>{if(x.v==null){on=false;return}d+=`${on?'L':'M'}${((i+.5)*step).toFixed(1)} ${Y(x.v).toFixed(1)}`;on=true});s+=`<path d="${d}" fill="none" stroke="${color}" stroke-width="3" stroke-linejoin="round"/>`}
 list.forEach((x,i)=>{if(x.v==null)return;const mark=line?`<circle class="m${i===end?' on':''}" cx="${((i+.5)*step).toFixed(1)}" cy="${Y(x.v).toFixed(1)}" r="5" fill="${color}"/>`:`<rect class="m" x="${(i*step+step*.12).toFixed(1)}" y="${Math.min(Y(x.v),Y(0)).toFixed(1)}" width="${(step*.76).toFixed(1)}" height="${Math.max(.8,Math.abs(Y(x.v)-Y(0))).toFixed(1)}" fill="${color}" opacity="${i>end-hot?1:.6}"/>`;
  s+=`<g class="b"><rect x="${(i*step).toFixed(1)}" y="0" width="${step.toFixed(1)}" height="${h}" fill="transparent"/>${mark}${note(x)}</g>`});
 return `<svg viewBox="0 0 ${W} ${h}" role="img" aria-label="${esc(label)}">${s}${note(list[end],'last')}</svg>`;
}
export function rowHtml(r,data,at){
 const p=panels(r,data),flow=wordOf(r.m,r.d),road=r.d.route,n=mi(r.d.month)%3+1;
 const cell=(name,v,color,svg)=>`<div class="sc"><p><span style="color:${color}">${name}</span><strong class="${tone(v)}">${pct(v)}</strong></p>${svg}</div>`;
 return `<article class="sr0" data-open="${esc(r.key)}" data-at="${at}" tabindex="0" role="button" aria-label="${esc(r.co)} 차트"><div class="sn"><h3>${flag(nation(r.key),21)}${esc(r.co)}<small>${esc(tick(r.key))}</small></h3><p class="tr">${road?`${placeHtml(road[0],15)}<u>→</u>${placeHtml(road[1],15)}`:''}<b>${esc(road?.[2]||r.d.name)} ${flow}</b></p></div>`+
  cell(`${flow} ${r.q}`,r.now,NAME,panelSvg(p.flow,ITEM,p.from,{hot:n,tail:`${+r.d.month.slice(5)}월 `,label:`${r.co} ${flow} ${pct(r.now)}`}))+
  cell(`매출 ${r.sq}`,r.sales,SNAME,panelSvg(p.sales,SALES,p.from,{label:`${r.co} 매출 ${pct(r.sales)}`}))+
  cell(`영업이익 ${r.pq}`,r.profit,GOLD,panelSvg(p.profit,GOLD,p.from,{label:`${r.co} 영업이익 ${pct(r.profit)}`}))+
  cell('주가 1년',p.p12,'#fff',panelSvg(p.price,'#fff',p.from,{line:true,unit:'',label:`${r.co} 주가`}))+'</article>';
}
export function strongHtml(rows,data,more=0,open=null){
 if(!rows.length)return '';const n=FIRST*(1+more);
 return `<section class="ss"><h2>수출·매출·이익 모두 강한 회사</h2>${rows.slice(0,n).map((r,i)=>rowHtml(r,data,`s${i}`)+`<div class="tno" data-slot="s${i}">${open?.at===`s${i}`?open.html:''}</div>`).join('')}${rows.length>n?`<p class="tnx"><button type="button" data-grow="s">더 보기 <b>${rows.length-n}</b></button></p>`:''}</section>`;
}
