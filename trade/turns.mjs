/* 수출입으로 본 종목의 맨 위 — 매출 발표 전 분기의 수출입이 뚜렷이 빨라지거나 꺾였고, 그럴 때 매출 방향을 잘 맞혀 온 회사.
   위: 둔화·가속 신호별 차트, 아래: 적중 기록(회사마다 한 줄). 신호를 고르는 규칙은 japan-exports/scripts/insight.py 의 turns(). */
import {esc,pct,tone} from '../trade-shared/chart.mjs?v=20261228j';
import {wordOf,saleLines,wide,qi,ql} from '../trade-shared/tape.mjs?v=20261228j';
import {flag,nation,tick,placeHtml} from './flags.mjs?v=20261228j';
export const QUARTERS=20,TURN=10,RIGHT=.7,TIMES=5;
const ITEM='#5B9BD5',NAME='#8cc4f7',SALES='#E0702F',SNAME='#ff8f4d',GOLD='#FFB020',MUTE='#9fb0bd',UP='#ff5c5c',DOWN='#4c9aff';
const cut=v=>Math.max(-50,Math.min(120,v)),hue=up=>up?UP:DOWN;
const word=(x,y,t,fill,size,at='middle')=>`<text x="${x.toFixed(1)}" y="${y.toFixed(1)}" fill="${fill}" font-size="${size}" text-anchor="${at}">${t}</text>`;
const path=(points,color,width)=>{let d='',on=false;for(const p of points){if(!p){on=false;continue}d+=`${on?'L':'M'}${p[0].toFixed(1)} ${p[1].toFixed(1)}`;on=true}return `<path d="${d}" fill="none" stroke="${color}" stroke-width="${width}" stroke-linejoin="round" stroke-linecap="round"/>`};
const tri=(x,y,up,r,fill,more='')=>`<path d="M${(x-r).toFixed(1)} ${(y+(up?.75:-.75)*r).toFixed(1)}h${2*r}L${x.toFixed(1)} ${(y+(up?-.9:.9)*r).toFixed(1)}Z" fill="${fill}" ${more}/>`;
/** 분기마다 [수출입 방향(1·-1), 매출이 같은 쪽으로 갔는지]. 수출입 YoY 가 앞 분기보다 TURN %p 넘게 바뀐 분기만 — 매출이 그대로면 틀린 것으로 센다. */
export function record(item,comp){
 const log={};
 for(const q of Object.keys(item)){const p=ql(qi(q)-1),v=[item[q],item[p],comp[q],comp[p]];if(v.some(x=>x==null)||Math.abs(v[0]-v[1])<TURN)continue;const up=v[0]>v[1]?1:-1;log[q]=[up,Math.sign(v[2]-v[3])===up]}
 const all=Object.values(log);return {log,hit:all.filter(x=>x[1]).length,times:all.length};
}
/** 신호가 있고 기록이 좋은 회사 — 잘 맞힌 순서. */
export function turnRows(data){
 return (data.turn||[]).map(t=>{const row=data.co.find(r=>r.key===t.key),d=data[t.ev[0]]?.find(d=>d.id===t.ev[1]),c=d?.cos.find(c=>c.key===t.key);if(!row||!c)return null;
  const end=qi(t.now[0]),qs=Array.from({length:QUARTERS},(_,i)=>ql(end-QUARTERS+1+i));
  return {...t,...record(d.item,c.comp),row,d,c,sec:row.sec,co:row.co,flow:wordOf(t.ev[0],d),what:d.route?.[2]||d.name,p3:data.px?.[t.key]?.[2]??null,qs,last:qs.indexOf(t.was[0]),item:qs.map((q,i)=>i===QUARTERS-1?t.now[1]:d.item[q]??null),sales:qs.map(q=>c.comp[q]??null)}})
  .filter(r=>r&&r.times>=TIMES&&r.hit/r.times>=RIGHT).sort((a,b)=>b.hit/b.times-a.hit/a.times||b.times-a.times);
}
/** 같은 품목이 여러 회사에 걸리면 앞에서는 한 번만, 나머지는 뒤로. */
export function spread(rows){const seen=new Set(),first=[],rest=[];for(const r of rows){const k=r.ev.join();(seen.has(k)?rest:first).push(r);seen.add(k)}return [first,rest]}
const axis=i=>i%4===0&&i<QUARTERS-3||i===QUARTERS-1;
const whoHtml=(r,z)=>`<h3>${flag(nation(r.key),z)}${esc(r.co)}<small>${esc(tick(r.key))}</small></h3><p class="tr">${r.d.route?`${placeHtml(r.d.route[0],15)}<u>→</u>${placeHtml(r.d.route[1],15)}`:''}<b>${esc(r.what)} ${r.flow}</b></p>`;
const hitHtml=r=>`<p class="hit"><b>${r.hit}</b>/${r.times}<span class="sr"> 적중</span></p>`;
const stripX=(i,w)=>20+i*(w-42)/(QUARTERS-1);
function stripSvg(r,small){
 const w=small?340:720,h=small?32:46,m=h/2,k=small?6.5:11.5;
 return `<svg viewBox="0 0 ${w} ${h}" role="img" aria-label="${r.times}번 가운데 ${r.hit}번 적중">${r.qs.map((q,i)=>{const x=stripX(i,w);
  if(i===QUARTERS-1)return `<rect x="${x-(small?10:19)}" y="0" width="${small?20:38}" height="${h}" fill="${hue(r.up)}" opacity=".24"/>`+tri(x,m,r.up,k+(small?1:2),hue(r.up),'stroke="#fff" stroke-width="2"');
  const s=r.log[q];return s?s[1]?tri(x,m,s[0]>0,k,hue(s[0]>0)):tri(x,m,s[0]>0,k-1.5,'none',`stroke="${hue(s[0]>0)}" stroke-width="${small?1.8:2.5}"`):`<circle cx="${x.toFixed(1)}" cy="${m}" r="${small?1.8:2.6}" fill="#43525f"/>`}).join('')}</svg>`;
}
/** 회사마다 한 줄: 채운 세모는 맞힌 분기, 빈 세모는 틀린 분기, 오른쪽 끝이 이번 신호. */
export function boardHtml(rows,small,tight=small){
 const w=tight?340:720,qs=rows[0].qs,key=(up,full)=>`<svg width="17" height="15" viewBox="0 0 17 15" aria-hidden="true">${full?tri(8.5,7.5,up,7,hue(up)):tri(8.5,7.5,up,6,'none',`stroke="${hue(up)}" stroke-width="2"`)}</svg>`;
 return `<section class="bd"><h2>매출 방향 적중 기록</h2><div class="bdr top"><p class="key"><span>${key(1,1)}${key(0,1)}맞음</span><span>${key(1,0)}${key(0,0)}틀림</span></p><svg class="ax" viewBox="0 0 ${w} 22" aria-hidden="true">${qs.map((q,i)=>axis(i)?word(stripX(i,w),16,q,i===QUARTERS-1?GOLD:MUTE,tight?11.5:15):'').join('')}</svg><span>적중</span><span>수출입 YoY</span><span>주가 3개월</span></div>`+
  rows.map(r=>`<div class="bdr" data-open="${esc(r.key)}" data-at="board" tabindex="0" role="button" aria-label="${esc(r.co)} 차트"><div class="who">${whoHtml(r,small?16:19)}</div>${stripSvg(r,tight)}${hitHtml(r)}<p class="go ${r.up?'up':'dn'}">${pct(r.was[1])}<u>→</u>${pct(r.now[1])}</p><p class="p3 ${tone(r.p3)}">${small?'<span>주가 </span>':''}${pct(r.p3)}</p></div>`).join('')+'</section>';
}
/** 소비재에서 신호가 없어도 늘 보여 주는 회사 — 5년 채점에서 매출 방향이 잘 맞고 사업으로도 이어지는 짝만 손으로 골랐다. */
export const WATCH=[['kr:003230','kx','kx003230'],['jp:8050','jp','watches'],['jp:7974','jp','games'],['jp:7990','jp','950730'],['us:HELE','im','im41010'],['jp:4911','jp','beauty'],['jp:7936','ei','eiVN640411x'],['jp:7309','jp','871493']];
export function watchRows(data,turns=[]){
 const found=WATCH.map(([key,m,id])=>{const row=data.co.find(r=>r.key===key),d=data[m]?.find(d=>d.id===id),c=d?.cos.find(c=>c.key===key);return row&&c&&d.now?{row,d,c,key,ev:[m,id]}:null}).filter(Boolean),end=Math.max(...found.map(r=>qi(r.d.now[0])));
 return found.map(r=>{const same=turns.find(t=>t.key===r.key&&t.ev[1]===r.ev[1]);if(same)return same;
  const qs=Array.from({length:QUARTERS},(_,i)=>ql(end-QUARTERS+1+i));
  return {...r,...record(r.d.item,r.c.comp),sec:r.row.sec,co:r.row.co,flow:wordOf(r.ev[0],r.d),what:r.d.route?.[2]||r.d.name,qs,plain:true,item:qs.map(q=>q===r.d.now[0]?r.d.now[1]:r.d.item[q]??null),sales:qs.map(q=>r.c.comp[q]??null)}});
}
/** 신호가 없는 회사: 같은 차트에 방향 표시 대신 마지막 매출 YoY 를 적는다. */
export function plainSvg(r,small){
 const w=small?360:660,h=small?250:290,L=small?18:26,R=small?104:140,n=QUARTERS,top=26,low=h-64,X=i=>L+i*(w-L-R)/(n-1),{item:a,sales:b}=r,all=[...a,...b].filter(v=>v!=null).map(cut),hi=Math.max(...all,10),lo=Math.min(...all,0),Y=v=>low-8-(cut(v)-lo)/(hi-lo)*(low-8-top),half=(X(1)-X(0))/2;
 const ia=a.findLastIndex(v=>v!=null),ib=b.findLastIndex(v=>v!=null),at=t=>t.map((v,i)=>v==null?null:[X(i),Y(v)]),big=small?20:25,g=small?12.5:15,names=saleLines(r.c,R-20,g),ha=big+g+4,hb=big+names.length*(g+3)+3;
 let s=(ib<n-1?`<rect x="${(X(ib+1)-half).toFixed(1)}" y="2" width="${(w-X(ib+1)+half).toFixed(1)}" height="${h-26}" fill="#fff" opacity=".07"/>`:'')+`<line x1="0" x2="${(X(n-1)+half).toFixed(1)}" y1="${Y(0).toFixed(1)}" y2="${Y(0).toFixed(1)}" stroke="#53626f"/>`+path(at(b),SALES,3.5)+path(at(a),ITEM,3.5)+`<circle cx="${X(ib).toFixed(1)}" cy="${Y(b[ib]).toFixed(1)}" r="${small?5:6}" fill="${SNAME}"/><circle cx="${X(ia).toFixed(1)}" cy="${Y(a[ia]).toFixed(1)}" r="${small?6:8}" fill="${NAME}" stroke="#fff" stroke-width="2"/>`;
 r.qs.forEach((q,i)=>{if(axis(i))s+=word(X(i),h-6,q,i===n-1?GOLD:MUTE,small?12:15);const v=r.log[q];if(v)s+=`<circle class="${v[1]?'ok':'no'}" cx="${X(i).toFixed(1)}" cy="${h-(small?30:36)}" r="${small?(v[1]?5:4.2):v[1]?7.5:6.5}" fill="${v[1]?GOLD:'none'}" ${v[1]?'':'stroke="#7f8f9c" stroke-width="2"'}/>`});
 const first=Y(a[ia])<=Y(b[ib]),[h0,h1]=first?[ha,hb]:[hb,ha];let p=(first?[Y(a[ia]),Y(b[ib])]:[Y(b[ib]),Y(a[ia])]).map(y=>y-big*.5);const miss=p[0]+h0+6-p[1];if(miss>0)p=[p[0]-miss/2,p[1]+miss/2];
 const down=p[1]+h1-(h-30);if(down>0)p=[Math.min(p[0],p[1]-down-h0-6),p[1]-down];if(p[0]<5)p=[5,Math.max(p[1],11+h0)];const [A,B]=first?p:[p[1],p[0]],tx=X(n-1)+(small?12:16);
 s+=word(tx,A+big*.85,pct(a[ia]),NAME,big,'start')+word(tx,A+big*.85+g+3,`${r.flow} YoY`,NAME,g,'start')+word(tx,B+big*.85,pct(b[ib]),SNAME,big,'start')+names.map((t,i)=>word(tx,B+big*.85+(i+1)*(g+3),esc(t),SNAME,g,'start')).join('');
 return `<svg class="mini" viewBox="0 0 ${w} ${h}" role="img" aria-label="${esc(r.co)} ${esc(r.what)} ${r.flow} YoY ${pct(a[ia])} · 매출 YoY ${pct(b[ib])}">${s}</svg>`;
}
export function watchHtml(rows,small,open=null){
 if(!rows.length)return '';const slot=at=>`<div class="tno" data-slot="${at}">${open?.at===at?open.html:''}</div>`;
 return `<div class="tnm one"><h2>수출입으로 볼 만한 소비재</h2>${rows.map((r,i)=>{const at=`w${small?i:i>>1}`;return miniHtml(r,small,at)+(small||i%2||i===rows.length-1?slot(at):'')}).join('')}</div>`;
}
/** 수출입 YoY(파랑)와 그 매출 YoY(주황). 매출이 안 나온 분기는 값 없이 방향만, 아래 점은 맞힌 분기(노랑)와 틀린 분기(빈 점). */
export function miniSvg(r,small){
 const w=small?360:660,h=small?250:290,f=small?12.5:15.5,L=small?18:26,R=small?104:140,n=QUARTERS,top=26,low=h-64,X=i=>L+i*(w-L-R)/(n-1),{item:a,sales:b}=r,all=[...a,...b].filter(v=>v!=null).map(cut);
 const hi=Math.max(...all,10),lo=Math.min(...all,0),Y=v=>low-8-(cut(v)-lo)/(hi-lo)*(low-8-top),half=(X(1)-X(0))/2,at=t=>t.map((v,i)=>v==null?null:[X(i),Y(v)]),pa=at(a),pb=at(b),x=X(n-1),l=pb[r.last],ey=pa[n-1][1],dot=small?6:8;
 let ay=Math.max(top-6,Math.min(low,l[1]+(r.up?-1:1)*(small?34:44)));if(Math.abs(ay-ey)<dot*2+4)ay=ey+(ey-dot*2-6>top-8&&(ay<=ey||ey+dot*2+6>low)?-1:1)*(dot*2+6);
 let s=`<rect x="${(X(r.last+1)-half).toFixed(1)}" y="2" width="${(w-X(r.last+1)+half).toFixed(1)}" height="${h-26}" fill="#fff" opacity=".07"/><line x1="0" x2="${(x+half).toFixed(1)}" y1="${Y(0).toFixed(1)}" y2="${Y(0).toFixed(1)}" stroke="#53626f"/>`+path(pb,SALES,3.5)+path(pa,ITEM,3.5)+
  `<path d="M${l[0].toFixed(1)} ${l[1].toFixed(1)}L${x.toFixed(1)} ${ay.toFixed(1)}" stroke="${SALES}" stroke-width="3.5" stroke-dasharray="4 6"/>`+tri(x,ay,r.up,small?7:9,SALES)+`<circle cx="${x.toFixed(1)}" cy="${ey.toFixed(1)}" r="${dot}" fill="${NAME}" stroke="#fff" stroke-width="2"/>`;
 r.qs.forEach((q,i)=>{if(axis(i))s+=word(X(i),h-6,q,i===n-1?GOLD:MUTE,small?12:15);const g=r.log[q],cy=h-(small?30:36);
  if(g)s+=`<circle class="${g[1]?'ok':'no'}" cx="${X(i).toFixed(1)}" cy="${cy}" r="${small?(g[1]?5:4.2):g[1]?7.5:6.5}" fill="${g[1]?GOLD:'none'}" ${g[1]?'':'stroke="#7f8f9c" stroke-width="2"'}/>`});
 const over=a[r.last]>=b[r.last],lx=X(r.last)-(small?2:4);s+=word(lx,pa[r.last][1]+(over?-10:f+8),pct(a[r.last]),NAME,f)+word(lx,l[1]+(over?f+8:-10),pct(b[r.last]),SNAME,f);
 const big=small?20:25,g=small?12.5:15,names=saleLines(r.c,R-20,g),ha=big+g+4,hb=big*.75+names.length*(g+3)+3,first=ey<=ay;
 let p=first?[ey-big*.55,ay-big*.4]:[ay-big*.4,ey-big*.55],[h0,h1]=first?[ha,hb]:[hb,ha];const miss=p[0]+h0+6-p[1];if(miss>0)p=[p[0]-miss/2,p[1]+miss/2];
 const down=p[1]+h1-(h-30);if(down>0)p=[Math.min(p[0],p[1]-down-h0-6),p[1]-down];if(p[0]<5)p=[5,Math.max(p[1],11+h0)];const [A,B]=first?p:[p[1],p[0]],tx=x+(small?12:16);
 s+=word(tx,A+big*.85,pct(a[n-1]),NAME,big,'start')+word(tx,A+big*.85+g+3,`${r.flow} YoY`,NAME,g,'start')+word(tx,B+big*.7,`${r.up?'가속':'둔화'} 신호`,SNAME,big*.75,'start')+names.map((t,i)=>word(tx,B+big*.7+(i+1)*(g+3),esc(t),SNAME,g,'start')).join('');
 return `<svg class="mini" viewBox="0 0 ${w} ${h}" role="img" aria-label="${esc(r.co)} ${esc(r.what)} ${r.flow} YoY ${pct(r.now[1])}">${s}</svg>`;
}
export const miniHtml=(r,small,at)=>`<article class="tm" data-open="${esc(r.key)}" data-at="${at}" tabindex="0" role="button" aria-label="${esc(r.co)} 차트">${whoHtml(r,small?18:21)}${hitHtml(r)}${(r.plain?plainSvg:miniSvg)(r,small)}</article>`;
/** more: 더 펼친 횟수, open: {at,html} — 눌러서 연 회사의 큰 차트를 그 줄 바로 아래에 놓는다. */
export function turnsHtml(rows,small,more={},open=null,tight=small,shown=[]){
 if(!rows.length)return '';const slot=at=>`<div class="tno" data-slot="${at}">${open?.at===at?open.html:''}</div>`,n=3*(1+(more.c||0));
 const sides=[[1,'매출 가속 신호'],[0,'매출 둔화 신호']].map(([up,name])=>({up,name,all:spread(rows.filter(r=>r.up===up&&!shown.includes(r))).flat()})).filter(s=>s.all.length),head=s=>`<h2>${s.name} <i class="${s.up?'up':'dn'}">${s.up?'▲':'▼'}</i></h2>`;
 let body='';
 if(small||sides.length<2)for(const s of sides)body+=head(s)+s.all.slice(0,n).map((r,i)=>miniHtml(r,small,`c${s.up}${small?i:i>>1}`)+(small||i%2||i===Math.min(n,s.all.length)-1?slot(`c${s.up}${small?i:i>>1}`):'')).join('');
 else{body=sides.map(head).join('');for(let i=0;i<n&&sides.some(s=>s.all[i]);i++)body+=sides.map(s=>s.all[i]?miniHtml(s.all[i],small,`c${i}`):'<div class="gap"></div>').join('')+slot(`c${i}`)}
 const left=sides.reduce((a,s)=>a+Math.max(0,s.all.length-n),0);
 return (body?`<div class="tnm${sides.length<2?' one':''}">${body}</div>`:'')+`${left?`<p class="tnx"><button type="button" data-grow="c">더 보기 <b>${left}</b></button></p>`:''}`+boardHtml(rows,small,tight)+slot('board');
}
