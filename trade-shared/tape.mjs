/* 수출입 화면이 모두 함께 쓰는 한 장짜리 차트 — 위: 달마다 수출입 금액(막대) · 분기 매출(주황 가로줄) · 월말 주가(흰 선), 아래: 두 YoY(꺾은선).
   금액은 수출입과 매출 모두 mil USD(그 분기 평균 환율). YoY 는 환율이 섞이지 않게 원래 통화로 센 값이다. 처음에는 최근 5년. */
import {esc,pct} from './chart.mjs?v=20261228i';
import {flag,nation,tick,placeHtml} from '../trade/flags.mjs?v=20261228i';
export const FLOW={jp:'수출',ex:'수출',ee:'수출',sx:'수출',kx:'수출',ji:'수입',im:'수입',ei:'수입',si:'수입'};
const CUR={jp:'JPY',ji:'JPY',ee:'EUR',ei:'EUR'};   // 통계의 통화. 나머지는 달러
export const SPAN=60;
const ITEM='#5B9BD5',NAME='#8cc4f7',SALES='#E0702F',SNAME='#ff8f4d',GOLD='#FFB020',MUTE='#9fb0bd',PANEL='#18212a',CAP=300;
export const mi=m=>(+m.slice(0,4)-2000)*12+ +m.slice(5)-1,qi=q=>+q.slice(2)*4+ +q[0]-1,ql=t=>`${t%4+1}Q${String(Math.floor(t/4)).padStart(2,'0')}`;
/** 1 USD = 몇 통화인지. 없는 분기는 null — 어림하지 않는다. */
export const rate=(fx,cur,q)=>cur==='USD'?1:fx?.[cur]?.[`${2000+Math.floor(q/4)}-${String(q%4*3+3).padStart(2,'0')}`]??null;
/** 화면의 말 — 어디에서 보낸 것인지 알면 수출, 여러 나라에서 들어온 것이면 수입. */
export const wordOf=(m,d)=>d.route?/^(전 세계|유럽 밖)$/.test(d.route[0])?'수입':'수출':FLOW[m];
/** 회사가 길게 적는 사업부 이름은 줄인다. 어느 매출인지는 늘 적는다. */
export const saleName=c=>`${(c.sales||'전사').replace(/부문$|사업부$| 사업$|비즈니스$/,'').replace(/^EMEA\((.+)\)$/,'$1').replace('크리에이션 관련 기기&서비스','크리에이션 기기')} 매출`;
export const corr=r=>r>=.95?r.toFixed(2):r.toFixed(1);
/** 글자 폭 어림(글자 크기 1 기준). */
export const wide=t=>[...t].reduce((a,c)=>a+(/[가-힣]/.test(c)?.92:/[ ,.·()]/.test(c)?.32:/[A-Z&%+]/.test(c)?.76:.62),0);
/** 한 줄에 안 들어가는 매출 이름은 낱말에서 끊어 두 줄로. */
export function saleLines(c,room,size){
 const t=saleName(c);if(wide(t)*size<=room)return [t];
 const parts=t.split(/(?<=[ ·&(])/),cuts=parts.slice(1).map((_,i)=>[parts.slice(0,i+1).join('').trim(),parts.slice(i+1).join('').trim()]);
 return cuts.toSorted((a,b)=>Math.max(...a.map(wide))-Math.max(...b.map(wide)))[0]||[t];
}
const num=v=>v>=1000?Math.round(v).toLocaleString('ko-KR'):v>=9.95?String(Math.round(v)):v>=.05||!v?v.toFixed(1):'<0.1';
const signed=v=>pct(v);
const PRICE={kr:'원',jp:'엔',hk:' HKD',us:' USD',eu:' EUR'},coin=key=>key==='eu:ABBN'?' CHF':PRICE[key.slice(0,2)];
const priceText=v=>v>=100?Math.round(v).toLocaleString('ko-KR'):v.toFixed(1);
const short=(v,key)=>v>=1e5&&/^(kr|jp)/.test(key)?`${Math.round(v/1e4)}만`:priceText(v);

/** 회사 하나 × 품목 하나의 다달이 값과 분기 매출. c 는 {key,sales,comp}. */
export function tapeOf({m,d,c,flow},{px,amt,fx}){
 const last=mi(d.month),first=last-d.v.length+1,unit=m==='jp'||m==='ji'?1e3:1,a=amt?.[c.key]||{},sale=a[c.sales],p=px?.[c.key];
 const end=Math.max(last,p?mi(p[0])+p[1].length-1:0),start=Math.min(first,end-SPAN+1);
 const months=Array.from({length:end-start+1},(_,i)=>{const t=start+i,r=rate(fx,CUR[m]||'USD',Math.floor(t/3)),v=d.v[t-first]??null;return {t,v:v==null||!r?null:v*unit/1e6/r,y:d.g?.[t-first]??null,p:p?.[1][t-mi(p[0])]||null}});
 const quarters=[];for(let q=Math.floor(start/3);q<=Math.floor(end/3);q++){const v=sale?.[1][q-qi(sale[0])]??null,r=rate(fx,a.cur,q);quarters.push({q,v:v==null||!r?null:v/r,y:c.comp?.[ql(q)]??null})}
 const known=quarters.findLast(q=>q.v!=null||q.y!=null);
 return {d,c,flow,months,quarters,start,end,wait:known?(known.q+1)*3:Infinity};
}
/** 화면 크기 → 차트 크기. 폰은 600px 이하. */
export const tapeBox=(width,screen)=>screen<=600?{ph:true,width,height:396}:{ph:false,width,height:screen<=1000?520:584};
/** 처음 보이는 기간은 최근 5년. */
export const spanOf=(z,span)=>[Math.max(z.start,span?.[0]??z.end-SPAN+1),Math.min(z.end,span?.[1]??z.end)];

const f1=v=>(+v).toFixed(1);
const text=(x,y,s,size,color,anchor='middle',weight=800)=>`<text x="${f1(x)}" y="${f1(y)}" font-size="${f1(size)}" font-weight="${weight}" text-anchor="${anchor}" fill="${color}" stroke="${PANEL}" stroke-width="${f1(size*.26)}">${esc(s)}</text>`;
const line=(p,color,w)=>p.length>1?`<polyline points="${p.map(a=>a.map(f1).join()).join(' ')}" fill="none" stroke="${color}" stroke-width="${w}" stroke-linejoin="round" stroke-linecap="round"/>`:'';
const dot=(p,r,color,hollow)=>`<circle cx="${f1(p[0])}" cy="${f1(p[1])}" r="${r}" fill="${hollow?PANEL:color}"${hollow?` stroke="${color}" stroke-width="2"`:''}/>`;
/** 빈 달을 건너 잇지 않는다. */
const runs=(list,at)=>list.reduce((a,x)=>{const now=a.at(-1);if(now&&at(now.at(-1))===at(x)-1)now.push(x);else a.push([x]);return a},[]);
/** 숫자가 선·다른 숫자와 겹치지 않는 자리를 찾는다. 자리가 없으면 적지 않는다(짚으면 보인다). */
class Spots{
 constructor(left,right,top,bottom){Object.assign(this,{left,right,top,bottom,boxes:[],dots:[]})}
 avoid(p){for(let i=1;i<p.length;i++)for(let k=0;k<=8;k++)this.dots.push([p[i-1][0]+(p[i][0]-p[i-1][0])*k/8,p[i-1][1]+(p[i][1]-p[i-1][1])*k/8])}
 put([x,y],s,size,color,side=-1){
  const w=wide(s)*size,h=size*.86;x=Math.max(this.left+w/2,Math.min(this.right-w/2,x));let best=null;
  for(const far of [0,6,13,21,30,40,52])for(const dir of [side,-side]){
   const cy=y+dir*(size*.45+9+far),b=[x-w/2-1,x+w/2+1,cy-h/2,cy+h/2];if(b[2]<this.top||b[3]>this.bottom)continue;
   if(this.boxes.some(q=>b[0]<q[1]&&q[0]<b[1]&&b[2]<q[3]&&q[2]<b[3]))continue;
   const cost=far*1.1+(dir===side?0:4)+this.dots.filter(q=>q[0]>b[0]&&q[0]<b[1]&&q[1]>b[2]-1&&q[1]<b[3]+1).length*9;
   if(!best||cost<best.cost)best={cost,cy,b};
  }
  if(!best)return '';this.boxes.push(best.b);return text(x,best.cy+size*.36,s,size,color);
 }
}
const turnOf=(p,i)=>i&&i<p.length-1&&p[i][1]>(p[i-1][1]+p[i+1][1])/2?1:-1;
/** 가로·세로 자리. 그림과 짚었을 때의 숫자가 같은 자리를 쓴다. */
export function plan(z,{ph,width,height},span){
 const [t0,t1]=spanOf(z,span),left=ph?2:4,right=ph?84:150,n=t1-t0+1,step=(width-left-right)/n,x=t=>left+(t-t0+.5)*step,full=step>=34;
 const axis=ph?32:full?48:46,bottom=height-(ph?110:200)-axis,low=bottom+axis;
 const M=z.months.filter(m=>m.t>=t0&&m.t<=t1),goods=M.filter(m=>m.v!=null),price=M.filter(m=>m.p!=null),gy=M.filter(m=>m.y!=null),inside=z.quarters.filter(q=>q.q*3+2>=t0&&q.q*3<=t1),sales=inside.filter(q=>q.v!=null),sy=inside.filter(q=>q.y!=null);
 const scale=(list,a,b,{zero=false,log=false}={})=>{const g=v=>log?Math.log(v):v,hi=g(Math.max(...list)),lo=zero?0:g(Math.min(...list));return v=>hi>lo?a-(g(v)-lo)/(hi-lo)*(a-b):(a+b)/2};
 const cap=v=>Math.max(-60,Math.min(CAP,v)),all=[...gy,...sy].map(r=>cap(r.y)),top=Math.max(20,...all),floor=Math.min(0,...all),ya=low+(ph?12:30),yb=height-(ph?6:26);
 return {ph,width,height,t0,t1,left,right,n,step,x,full,axis,bottom,low,goods,price,gy,sales,sy,cap,
  bar:scale(goods.map(m=>m.v),bottom,bottom*.24,{zero:true}),sale:scale(sales.map(q=>q.v),bottom*.7,bottom*.15),px:scale(price.map(m=>m.p),bottom*.72,bottom*.1,{log:true}),yoy:v=>ya+(top-cap(v))/(top-floor)*(yb-ya),
  mid:q=>Math.max(left,Math.min(width-right,x(q*3+1))),edge:q=>[Math.max(left,x(q*3)-step/2+(ph?1:2)),Math.min(width-right,x(q*3+2)+step/2-(ph?1:2))]};
}
/** 오른쪽 끝의 이름과 값. at(달)을 주면 그 달의 값. */
export function endsSvg(z,s,at){
 const size=s.ph?12.5:17,X=s.width-s.right+(s.ph?6:12),room=s.right-(s.ph?8:16),gap=size*1.18,m=at==null?null:z.months.find(m=>m.t===at),q=at==null?null:z.quarters.find(q=>q.q===Math.floor(at/3));
 const pick=(list,one,k)=>one===null?list.at(-1):one?.[k]!=null?one:null,goods=pick(s.goods,m,'v'),price=pick(s.price,m,'p'),sale=pick(s.sales,q,'v'),gy=pick(s.gy,m,'y'),sy=pick(s.sy,q,'y'),name=saleLines(z.c,room,size);
 const block=(y,color,names,value,unit)=>({y,color,rows:[...names.map(t=>[t,size,color]),[value,size*1.12,color],...(unit?[[unit,size*.82,MUTE]]:[])]});
 const stack=(list,top,bottom)=>{const a=list.filter(Boolean).sort((p,q)=>p.y-q.y),h=e=>e.rows.length*gap,need=i=>(h(a[i-1])+h(a[i]))/2+5;
  for(let k=0;k<80;k++)for(let i=1;i<a.length;i++){const d=need(i)-(a[i].y-a[i-1].y);if(d>0){a[i].y+=d/2;a[i-1].y-=d/2}}
  a.forEach((e,i)=>{e.y=Math.max(e.y,i?a[i-1].y+need(i):top+h(e)/2)});for(let i=a.length-1;i>=0;i--)a[i].y=Math.min(a[i].y,i<a.length-1?a[i+1].y-need(i+1):bottom-h(a[i])/2);
  return a.map(e=>e.rows.map(([t,f,c],k)=>text(X,e.y-h(e)/2+gap*(k+.78),t,Math.min(f,room/wide(t)),c,'start')).join('')).join('')};
 const cross=at==null?'':`<line x1="${f1(s.x(at))}" x2="${f1(s.x(at))}" y1="0" y2="${s.height}" stroke="${GOLD}" stroke-width="1.5"/>`+(()=>{const t=`${2000+Math.floor(at/12)}년 ${at%12+1}월`,f=s.ph?13:16.5,w=wide(t)*f+14,x=Math.max(w/2,Math.min(s.width-s.right-w/2,s.x(at)));return `<rect x="${f1(x-w/2)}" y="${s.bottom+2}" width="${f1(w)}" height="${s.axis-4}" fill="${PANEL}"/>`+text(x,s.bottom+s.axis/2+f*.36,t,f,GOLD)})();
 return cross+stack([goods&&block(s.bar(goods.v)+(at==null?gap*1.4:0),NAME,[z.flow],num(goods.v),'mil USD'),sale&&block(s.sale(sale.v),SNAME,name,num(sale.v),'mil USD'),price&&block(s.px(price.p),'#fff',['주가'],priceText(price.p)+coin(z.c.key))],2,s.bottom)+
  stack([gy&&block(s.yoy(gy.y),NAME,[`${z.flow} YoY`],signed(gy.y)),sy&&block(s.yoy(sy.y),SNAME,['매출 YoY'],signed(sy.y))],s.low,s.height);
}
export function tapeSvg(z,box,span,label=''){
 const s=plan(z,box,span),{ph,x,step,full,bottom,width,height,left,right,low}=s,out=[],L=[],size=ph?11.5:16,plot=width-right;
 if(z.wait<=s.t1)out.push(`<rect x="${f1(Math.max(left,x(z.wait)-step/2))}" y="0" width="${f1(plot-Math.max(left,x(z.wait)-step/2))}" height="${height}" fill="#fff" opacity=".06"/>`);   // 매출이 아직 안 나온 달
 for(let t=s.t0+1;t<=s.t1;t++)if(t%12===0)out.push(`<line x1="${f1(x(t)-step/2)}" x2="${f1(x(t)-step/2)}" y1="0" y2="${height}" stroke="#33424e"/>`);
 const spots=new Spots(left,plot,2,bottom-2),bw=Math.max(2,step-(ph?1:full?8:4));
 for(const m of s.goods)out.push(`<rect class="bar" x="${f1(x(m.t)-bw/2)}" y="${f1(s.bar(m.v))}" width="${f1(bw)}" height="${f1(Math.max(1,bottom-s.bar(m.v)))}" fill="${ITEM}" opacity="${m.t>=z.wait?1:.5}"/>`);
 // 막대 밑동의 금액 — 다 들어가지 않으면 몇 달 건너 하나씩, 마지막 달은 늘
 if(s.goods.length&&(!ph||full)){const w=Math.max(...s.goods.map(m=>wide(num(m.v)))),f=Math.min(16,Math.max(12.5,(step-1.5)/w)),each=Math.ceil((w*f+1)/step-.02),end=s.goods.at(-1).t;for(const m of s.goods)if((end-m.t)%each===0){const h=wide(num(m.v))*f/2;L.push(text(Math.max(h,Math.min(plot-h,x(m.t))),bottom-7,num(m.v),f,'#fff'))};spots.boxes.push([0,width,bottom-23,bottom])}
 const pp=s.price.map(m=>[x(m.t),s.px(m.p)]),lines=runs(s.price,m=>m.t).map(r=>r.map(m=>[x(m.t),s.px(m.p)])),seg=s.sales.map(q=>[...s.edge(q.q),s.sale(q.v)]);
 lines.forEach(p=>spots.avoid(p));seg.forEach(([a,b,y])=>{spots.avoid([[a,y],[b,y]]);out.push(`<line x1="${f1(a)}" x2="${f1(b)}" y1="${f1(y)}" y2="${f1(y)}" stroke="${SALES}" stroke-width="${ph?4:6}"/>`)});
 s.sales.forEach((q,i)=>{if(i&&s.sales[i-1].q===q.q-1)out.push(`<line x1="${f1(seg[i][0]-1)}" x2="${f1(seg[i][0]-1)}" y1="${f1(seg[i-1][2])}" y2="${f1(seg[i][2])}" stroke="${SALES}" stroke-width="${ph?1.2:2}" stroke-dasharray="3 4"/>`)});
 for(const p of lines)out.push(line(p,PANEL,ph?5:8),line(p,'#fff',ph?2:3.2));if(full)out.push(...pp.map(p=>dot(p,3.4,'#fff')));if(pp.length)out.push(dot(pp.at(-1),ph?3.5:5,'#fff'));
 // 주가 숫자는 최고·최저 먼저, 그다음 분기 말(좁으면 반년)마다
 const ps=s.price.map(m=>m.p),hi=ps.indexOf(Math.max(...ps)),lo=ps.indexOf(Math.min(...ps)),beat=step*3<42?6:3,every=k=>Math.max(1,Math.ceil(k/(step*3))),mark=i=>L.push(spots.put(pp[i],short(ps[i],z.c.key),ph?11:14.5,'#fff',turnOf(pp,i)));
 if(ps.length){mark(hi);if(lo!==hi)mark(lo)}
 if(!ph||full){
  const k=every(Math.max(0,...s.sales.map(q=>wide(num(q.v))*size))+4);s.sales.forEach((q,i)=>{if((s.sales.length-1-i)%k===0)L.push(spots.put([(seg[i][0]+seg[i][1])/2,seg[i][2]],num(q.v),size,SNAME))});
  s.price.forEach((m,i)=>{if(i!==hi&&i!==lo&&(full||m.t%beat===beat-1))mark(i)});
 }
 // 가로축
 if(!ph||full)for(let t=s.t0;t<=s.t1;t++)if(full||t%3===0)L.push(text(x(t),bottom+(ph?14:18),String(t%12+1),ph?12:full?15:13.5,t>=z.wait&&s.goods.some(m=>m.t===t)?GOLD:MUTE,'middle',700));
 for(let y=Math.floor(s.t0/12);y<=Math.floor(s.t1/12);y++){const a=Math.max(s.t0,y*12),b=Math.min(s.t1,y*12+11);if((b-a+1)*step>=(ph?28:46))L.push(text((x(a)+x(b))/2,bottom+(ph?full?29:17:39),ph?`${2000+y}`:`${2000+y}년`,ph?12.5:16.5,'#fff'))}
 // YoY — 다달이 수출입과 분기 매출을 한 눈금에. 눈금 밖으로 나간 점은 속을 비운다
 const below=new Spots(left,plot,low+2,height),at=r=>[x(r.t),s.yoy(r.y)],sat=r=>[s.mid(r.q),s.yoy(r.y)],pe=s.gy.map(at),pq=s.sy.map(sat),over=r=>s.cap(r.y)!==r.y;
 if(pe.length||pq.length)out.push(`<line x1="${left}" x2="${plot}" y1="${f1(s.yoy(0))}" y2="${f1(s.yoy(0))}" stroke="#5a6b78"/>`);
 for(const r of runs(s.gy,m=>m.t)){below.avoid(r.map(at));out.push(line(r.map(at),ITEM,ph?2.4:3.6))}
 for(const r of runs(s.sy,q=>q.q)){below.avoid(r.map(sat));out.push(line(r.map(sat),SALES,ph?2.8:4.2))}
 s.gy.forEach((m,i)=>{const end=i===pe.length-1;if(!ph||end||over(m))out.push(dot(pe[i],end?ph?3.4:5.5:over(m)?ph?2.4:4:2.8,ITEM,over(m)))});s.sy.forEach((q,i)=>out.push(dot(pq[i],ph?2.8:5.5,SALES,over(q))));
 if(!ph||full){
  const k=every(Math.max(0,...s.sy.map(q=>wide(signed(q.y))*15))+2);s.sy.forEach((q,i)=>{if((s.sy.length-1-i)%k===0)L.push(below.put(pq[i],signed(q.y),15,SNAME,turnOf(pq,i)))});
  s.gy.forEach((m,i)=>{if(full||m.t%beat===beat-1||i===pe.length-1)L.push(below.put(pe[i],signed(m.y),14,NAME,turnOf(pe,i)))});
 }
 return `<svg class="tp" viewBox="0 0 ${width} ${height}" width="${width}" height="${height}" role="img" aria-label="${esc(label)}">${out.join('')}${L.join('')}<rect class="band" y="0" height="${height}" width="0"/><g class="lb">${endsSvg(z,s)}</g><rect class="axhit" x="0" y="${bottom}" width="${plot}" height="${s.axis}"/></svg>`;
}
/** 카드 머리 — 국기·회사·티커, 어디에서 어디로, 무엇을. 오른쪽에 상관관계 숫자 하나. */
export const headHtml=({d,c,flow})=>`<header class="th"><h3>${flag(nation(c.key),24)}<a href="../?co=${encodeURIComponent(c.key)}">${esc(c.co)}</a><small>${esc(tick(c.key))}</small></h3>`+
 `<p class="tr">${d.route?`${placeHtml(d.route[0],18)}<u>→</u>${placeHtml(d.route[1],18)}`:''}<b>${esc(d.route?.[2]||d.name)} ${flow}</b></p><p class="tc${+corr(c.r)>=.7?'':' lo'}"><b>${corr(c.r)}</b><span>상관관계</span></p></header>`;

/** 짚으면 그 달의 값, 날짜 줄을 왼→오로 끌면 확대, 오→왼은 한 단계 전, 두 번 누르면 전체. find(칸) → {z,box,span,past}. */
export function mountTapes(el,find){
 let held=null,drag=null;
 const cell=e=>{const svg=e.target.closest?.('svg.tp'),node=svg?.closest('[data-tape]'),state=node&&find(node);return state?{svg,node,state,s:plan(state.z,state.box,state.span)}:null};
 const month=(h,e)=>Math.max(h.s.t0,Math.min(h.s.t1,h.s.t0+Math.floor((e.clientX-h.svg.getBoundingClientRect().left-h.s.left)/h.s.step)));
 const show=(h,at)=>{h.svg.querySelector('.lb').innerHTML=endsSvg(h.state.z,h.s,at)},drop=()=>{if(held&&el.contains(held.svg))show(held);held=null};
 const redraw=h=>{h.node.innerHTML=tapeSvg(h.state.z,h.state.box,h.state.span,h.svg.getAttribute('aria-label'));held=null};
 const band=()=>{const {h,a,b}=drag,r=h.svg.querySelector('.band');r.setAttribute('x',h.s.left+(Math.min(a,b)-h.s.t0)*h.s.step);r.setAttribute('width',(Math.abs(b-a)+1)*h.s.step);r.classList.toggle('back',b<a)};
 const over=e=>{if(drag){drag.b=month(drag.h,e);return band()}const h=cell(e);if(!h)return drop();const at=month(h,e);if(held?.svg===h.svg&&held.at===at)return;if(held&&held.svg!==h.svg)drop();held={...h,at};show(h,at)};
 el.addEventListener('pointermove',over);
 el.addEventListener('pointerdown',e=>{const h=e.target.closest?.('.axhit')&&cell(e);if(!h)return over(e);const a=month(h,e);drop();drag={h,a,b:a};e.target.setPointerCapture?.(e.pointerId);band()});
 el.addEventListener('pointerup',()=>{if(!drag)return;const {h,a,b}=drag,t=h.state;drag=null;if(b<a)t.span=t.past.pop()||null;else if(b-a>=2){t.past.push(t.span);t.span=[a,b]}else return h.svg.querySelector('.band').setAttribute('width',0);redraw(h)});
 el.addEventListener('pointercancel',()=>{if(drag)drag.h.svg.querySelector('.band').setAttribute('width',0);drag=null;drop()});
 el.addEventListener('dblclick',e=>{const h=e.target.closest?.('.axhit')&&cell(e);if(h){h.state.span=null;h.state.past=[];redraw(h)}});
 el.addEventListener('pointerleave',()=>drag||drop());
}
