/* 일본 수출 · 미국 수출입의 그림과 표 — 글자(SVG·HTML)만 만든다. 화면 없이도 시험할 수 있다.
   회원님 취향: 값은 가로로 · 크고 굵게 · 빠뜨리지 말고 · 겹치면 엇갈려서. 옆으로 미는 표 금지. */
import {change,priorYear,windowMonths} from '../japan-exports/metrics.mjs?v=20261227b';
export const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const BAR='#5B9BD5',NOW='#FFB020',YOY='#ED7D31',GRID='#212c35',LINE='#3a4a57';
const n1=v=>v.toFixed(1);

/** 전년비 — 정수 %. 0 으로 반올림되면 부호를 붙이지 않는다. 열 배가 넘으면(+1,000% 이상) 「배」로 읽는다. */
export const pct=v=>{if(v==null||!Number.isFinite(v))return '—';const r=Math.round(v);return r>=1000?Math.round(v/100+1).toLocaleString('ko-KR')+'배':(r>0?'+':'')+(r||0)+'%'};
export const tone=v=>v==null||Math.round(v)===0?'':v>0?'up':'dn';
/** 10 이상은 정수, 10 미만은 소수 한 자리. */
export const amount=v=>v==null||!Number.isFinite(v)?'—':v===0?'0':Math.abs(v)<.05?'0.1 미만':Math.abs(v)<9.95?v.toFixed(1):Math.round(v).toLocaleString('ko-KR');

/** 글자 너비 어림(42dot Sans 굵은 글씨). */
const EM={',':.27,'.':.27,'%':.92,'+':.64,'-':.45,'—':.9};
export const textWidth=(s,size)=>[...String(s)].reduce((a,c)=>a+(EM[c]??(/[가-힣]/.test(c)?.92:.61)),0)*size;

/** 값 글자 자리 — 먼저 온 글자부터 놓고, 겹치면 한 줄씩 위(아래)로 민다. 끝내 자리가 없으면 돌려주지 않는다. */
export function place(labels,{size,top,bottom,tiers=5}){
 const gap=size+1,boxes=[],spots=new Map();
 for(const l of labels){
  let y=null;
  for(let k=0;k<tiers&&y==null;k++)for(const d of l.both?[l.dir,-l.dir]:[l.dir]){
   const at=(d<0?l.up:l.down)+d*k*gap;
   if(at-size<top||at>bottom||boxes.some(b=>l.x+l.w/2+2>b.x0&&l.x-l.w/2-2<b.x1&&Math.abs(at-b.y)<gap))continue;
   y=at;break;
  }
  if(y==null)continue;
  boxes.push({x0:l.x-l.w/2,x1:l.x+l.w/2,y});spots.set(l.i,y);
 }
 return spots;
}
/** 눈금 — 1·2·5 단위. */
export function ticks(max,n=4){
 if(!(max>0))return [0];
 const raw=max/n,p=10**Math.floor(Math.log10(raw)),step=[1,2,5,10].find(k=>k*p>=raw*.999)*p,out=[];
 for(let v=0;v<=max*1.0001;v+=step)out.push(+v.toPrecision(12));
 return out;
}
const tickText=v=>v===0?'0':Math.abs(v)<10&&!Number.isInteger(v)?String(+v.toFixed(2)):Math.round(v).toLocaleString('ko-KR');

/** 카드 안 작은 선 — 최소~최대로 맞춘 60개월. */
export function spark(values){
 const ok=values.filter(Number.isFinite);if(ok.length<2)return '<svg viewBox="0 0 380 64" aria-hidden="true"></svg>';
 const lo=Math.min(...ok),span=Math.max(...ok)-lo||1,n=values.length-1;let d='',pen=false;
 values.forEach((v,i)=>{if(!Number.isFinite(v)){pen=false;return}d+=(pen?'L':'M')+n1(i/n*380)+','+n1(61-(v-lo)/span*58);pen=true});
 return `<svg viewBox="0 0 380 64" preserveAspectRatio="none" aria-hidden="true"><path d="${d}" fill="none" stroke="${BAR}" stroke-width="2.6" stroke-linejoin="round" vector-effect="non-scaling-stroke"/></svg>`;
}

/** 양끝 글자는 그림 밖이나 눈금 글자 위로 나가지 않게 안으로 민다. */
const inside=(x,w,left,width)=>Math.min(width-w/2-1,Math.max(left+w/2-2,x));
/** 왼쪽 눈금 글자가 잘리지 않는 여백. */
export const gutter=(values,width)=>Math.max(width<700?44:60,Math.ceil(12+Math.max(...ticks(Math.max(0,...values.filter(Number.isFinite))).map(v=>textWidth(tickText(v),14)))));
/** 두 그림(금액 막대 · 전년비 선)이 같은 가로 칸을 쓴다 — 그래서 여백(left)도 같이 받는다. */
export function frame(months,width,left){
 const small=width<700,right=small?6:10,step=(width-left-right)/months.length;
 return {small,left,right,step,x:i=>left+(i+.5)*step};
}
function yearBands(months){
 const out=[];months.forEach((m,i)=>{const y=m.slice(0,4),b=out.at(-1);if(b?.y===y)b.b=i;else out.push({y,a:i,b:i})});return out;
}
/** 아래 날짜 줄. 달 숫자 + 연도. 위에 안 보이는 칸(axhit)을 얹어 끌어서 기간을 고른다. */
export function dateAxis(months,f,y,width){
 let s='';const bands=yearBands(months),every=f.step>=17?1:f.step>=9?3:0;
 if(every)months.forEach((m,i)=>{const k=+m.slice(5);if(every===1||k%3===0)s+=`<text class="mo" x="${n1(f.x(i))}" y="${y+18}" text-anchor="middle">${k}</text>`});
 for(const b of bands){
  const w=(b.b-b.a+1)*f.step;
  if(b.a)s+=`<line x1="${n1(f.left+b.a*f.step)}" x2="${n1(f.left+b.a*f.step)}" y1="${every===3?y+24:y}" y2="${y+(every?42:24)}" stroke="${LINE}"/>`;
  const long=b.y+'년',text=w>=textWidth(long,15)+6?long:w>=22?b.y.slice(2):'';
  if(text)s+=`<text class="yr" x="${n1(f.left+(b.a+b.b+1)/2*f.step)}" y="${y+(every?39:20)}" text-anchor="middle">${text}</text>`;
 }
 return s+`<rect class="axhit" x="${f.left}" y="${y}" width="${n1(width-f.left-f.right)}" height="46"/>`;
}
export const open=(width,height,f,n,label)=>`<svg class="plot" width="${width}" height="${height}" viewBox="0 0 ${width} ${height}" data-left="${f.left}" data-step="${f.step}" data-n="${n}" role="img" aria-label="${esc(label)}"><rect class="band" y="0" width="0" height="${height}"/>`;
export const yearLines=(months,f,y0,y1)=>yearBands(months).slice(1).map(b=>`<line x1="${n1(f.left+b.a*f.step)}" x2="${n1(f.left+b.a*f.step)}" y1="${y0}" y2="${y1}" stroke="${GRID}"/>`).join('');

/** 달마다 금액 막대. 맨 끝(최신) 달만 노랑. */
export function bars({months,values,width,height=360,label='',latest,text=amount,left=gutter(values,width)}){
 const f=frame(months,width,left),size=f.small?12.5:15,max=Math.max(0,...values.filter(Number.isFinite));
 if(!(max>0))return `<p class="none">이 기간에는 금액이 없습니다.</p>`;
 const texts=values.map(v=>text(v)),wide=Math.max(...texts.map(t=>textWidth(t,size))),lines=Math.min(4,Math.ceil((wide+4)/f.step));
 // 최신 달과 최고 달부터 자리를 잡고, 나머지는 왼쪽부터 채운다. 자리가 없는 글자가 남으면 위를 한 줄씩 넓힌다.
 const best=values.indexOf(max),order=[...new Set([months.indexOf(latest),best,...months.keys()])].filter(i=>i>=0&&Number.isFinite(values[i]));
 let room,bottom,list,spots;const y=v=>bottom-v/max*(bottom-room-6);
 for(let more=0;more<6;more++){
  room=(lines+more)*(size+1)+8;bottom=height+more*(size+1)-50;
  list=order.map(i=>{const w=textWidth(texts[i],size);return {i,x:inside(f.x(i),w,f.left,width),w,up:y(values[i])-6,dir:-1}});
  spots=place(list,{size,top:0,bottom,tiers:5+more});if(spots.size===list.length)break;
 }
 let s=open(width,bottom+50,f,months.length,label);
 for(const t of ticks(max))s+=`<line x1="${f.left}" x2="${width-f.right}" y1="${n1(y(t))}" y2="${n1(y(t))}" stroke="${t?GRID:LINE}"/><text class="tk" x="${f.left-8}" y="${n1(y(t)+5)}" text-anchor="end">${tickText(t)}</text>`;
 s+=yearLines(months,f,room-6,bottom);
 const bw=Math.min(f.step*.74,54);
 months.forEach((m,i)=>{const v=values[i];if(Number.isFinite(v))s+=`<rect class="bar" data-i="${i}" x="${n1(f.x(i)-bw/2)}" y="${n1(y(v))}" width="${n1(bw)}" height="${n1(Math.max(v>0?1:0,bottom-y(v)))}" fill="${m===latest?NOW:BAR}"/>`});
 for(const {i,x} of list)s+=`<text class="val${months[i]===latest?' now':''}${spots.has(i)?'':' vh'}" data-i="${i}" x="${n1(x)}" y="${n1(spots.get(i)??y(values[i])-6)}" text-anchor="middle" font-size="${size}">${texts[i]}</text>`;
 return s+dateAxis(months,f,bottom,width)+'</svg>';
}

/** 전년비 선. 어쩌다 한두 달이 수백 배로 튀면 눈금을 잘라 나머지가 눌리지 않게 한다 — 잘린 점은 속을 비우고, 글자는 진짜 숫자다. */
export function growth({months,values,width,height=250,label='',left=width<700?44:60,color=YOY}){
 const f=frame(months,width,left),size=f.small?12:14,top=18,ok=values.filter(Number.isFinite);
 if(!ok.length)return `<p class="none">전년과 견줄 자료가 없습니다.</p>`;
 const mag=ok.map(Math.abs).sort((a,b)=>a-b),p90=mag[Math.floor((mag.length-1)*.9)],cap=Math.max(p90*4,100);
 const hi=Math.min(Math.max(0,...ok),cap),lo=Math.max(Math.min(0,...ok),-cap),span=hi-lo||1;
 let pad,bottom,list,spots;const y=v=>top+pad+(hi-Math.min(hi,Math.max(lo,v)))/span*(bottom-top-pad*2);
 const order=[...values.keys()].filter(i=>Number.isFinite(values[i])).sort((a,b)=>(b===values.length-1)-(a===values.length-1)||a-b);
 for(let more=0;more<4;more++){
  pad=size*2+6+more*(size+1);bottom=height+more*2*(size+1)-50;
  list=order.map(i=>{const v=values[i],a=values[i-1],b=values[i+1],mid=((a??b??v)+(b??a??v))/2,w=textWidth(pct(v),size);return {i,x:inside(f.x(i),w,f.left,width),w,up:y(v)-8,down:y(v)+size+6,dir:v>=mid?-1:1,both:true}});
  spots=place(list,{size,top:2,bottom:bottom-2,tiers:3+more});if(spots.size===list.length)break;
 }
 let s=open(width,bottom+50,f,months.length,label)+yearLines(months,f,top,bottom);
 s+=`<line x1="${f.left}" x2="${width-f.right}" y1="${n1(y(0))}" y2="${n1(y(0))}" stroke="${LINE}"/><text class="tk" x="${f.left-8}" y="${n1(y(0)+5)}" text-anchor="end">0%</text>`;
 let d='',pen=false;values.forEach((v,i)=>{if(!Number.isFinite(v)){pen=false;return}d+=(pen?'L':'M')+n1(f.x(i))+','+n1(y(v));pen=true});
 s+=`<path d="${d}" fill="none" stroke="${color}" stroke-width="2.4" stroke-linejoin="round"/>`;
 const r=f.step<9?1.8:3;
 values.forEach((v,i)=>{if(Number.isFinite(v))s+=`<circle class="dot" data-i="${i}" cx="${n1(f.x(i))}" cy="${n1(y(v))}" r="${r}" fill="${v>hi||v<lo?'#0f1419':color}" stroke="${color}"/>`});
 for(const l of list)s+=`<text class="gro${spots.has(l.i)?'':' vh'}" data-i="${l.i}" x="${n1(l.x)}" y="${n1(spots.get(l.i)??l.up)}" text-anchor="middle" font-size="${size}">${pct(values[l.i])}</text>`;
 return s+dateAxis(months,f,bottom,width)+'</svg>';
}

/** 연도별 — 1~12월에 해마다 한 줄. 올해와 작년만 색과 숫자를 준다. */
export function season({latest,read,width,height=430,label='',years=5,text=amount}){
 const last=+latest.slice(0,4),names=Array.from({length:years},(_,i)=>String(last-years+1+i)),months=Array.from({length:12},(_,i)=>`${last}-${String(i+1).padStart(2,'0')}`);
 const small=width<700;
 const rows=names.map(yr=>({yr,v:months.map(m=>read(yr+m.slice(4)))})).filter(r=>r.v.some(Number.isFinite));
 const all=rows.flatMap(r=>r.v).filter(Number.isFinite);if(!all.length)return `<p class="none">자료가 없습니다.</p>`;
 const left=gutter(all,width),right=small?30:64,step=(width-left-right)/12,x=i=>left+(i+.5)*step,size=small?12.5:15,top=30,bottom=height-36;
 const max=Math.max(0,...all),min=Math.min(0,...all),span=max-min||1,y=v=>top+(max-v)/span*(bottom-top);
 const ink=yr=>yr===String(last)?NOW:yr===String(last-1)?BAR:['#93a4b1','#6c7d8b','#4d5c69'][last-2-+yr]||'#4d5c69';
 let s=`<svg class="plot" width="${width}" height="${height}" viewBox="0 0 ${width} ${height}" data-left="${left}" data-step="${step}" data-n="12" role="img" aria-label="${esc(label)}"><rect class="band" y="0" width="0" height="${height}"/>`;
 for(const t of ticks(max))s+=`<line x1="${left}" x2="${width-right}" y1="${n1(y(t))}" y2="${n1(y(t))}" stroke="${t?GRID:LINE}"/><text class="tk" x="${left-8}" y="${n1(y(t)+5)}" text-anchor="end">${tickText(t)}</text>`;
 const ends=[];
 for(const r of rows){
  let d='',pen=false,end=-1;r.v.forEach((v,i)=>{if(!Number.isFinite(v)){pen=false;return}d+=(pen?'L':'M')+n1(x(i))+','+n1(y(v));pen=true;end=i});
  const main=+r.yr>=last-1;s+=`<path d="${d}" fill="none" stroke="${ink(r.yr)}" stroke-width="${r.yr===String(last)?3.4:main?2.6:2}" stroke-linejoin="round"/>`;
  r.v.forEach((v,i)=>{if(Number.isFinite(v))s+=`<circle class="dot" data-i="${i}" cx="${n1(x(i))}" cy="${n1(y(v))}" r="${main?3.4:2.4}" fill="${ink(r.yr)}"/>`});
  ends.push({yr:r.yr,y:y(r.v[end]),x:end===11?width-right+4:x(end)+10,out:end===11});
 }
 const list=[];
 for(const yr of [String(last),String(last-1)]){const r=rows.find(q=>q.yr===yr),other=rows.find(q=>q.yr===String(last*2-1-+yr));if(r)r.v.forEach((v,i)=>{if(Number.isFinite(v)){const w=textWidth(text(v),size);list.push({i:yr+i,yr,v,x:Math.min(width-right-w/2,Math.max(left+w/2-2,x(i))),w,up:y(v)-9,down:y(v)+size+7,dir:Number.isFinite(other?.v[i])&&other.v[i]>v?1:-1,both:true})}})}
 let spots;for(let tiers=3;tiers<8;tiers++){spots=place(list,{size,top:2,bottom:bottom-2,tiers});if(spots.size===list.length)break}
 for(const l of list)if(spots.has(l.i))s+=`<text class="val" x="${n1(l.x)}" y="${n1(spots.get(l.i))}" text-anchor="middle" font-size="${size}" style="fill:${ink(l.yr)}">${text(l.v)}</text>`;
 // 오른쪽 끝 연도 이름 — 겹치면 아래로 민다.
 const tags=ends.filter(e=>e.out).sort((a,b)=>a.y-b.y);tags.forEach((e,i)=>{if(i&&e.y<tags[i-1].y+17)e.y=tags[i-1].y+17});
 for(const e of ends)s+=`<text class="yt" x="${n1(e.x)}" y="${n1(e.y+(e.out?5:22))}" style="fill:${ink(e.yr)}">${small?e.yr.slice(2):e.yr}</text>`;
 for(let i=0;i<12;i++)s+=`<text class="yr" x="${n1(x(i))}" y="${bottom+24}" text-anchor="middle">${i+1}${small?'':'월'}</text>`;
 return s+'</svg>';
}

/** 연도 × 월 표. 칸마다 값과 전년비. 좁은 화면은 달이 세로로 선다(옆으로 밀지 않게). */
export function yearTable({latest,read,ratio,narrow=false,years=5,text=amount}){
 const last=+latest.slice(0,4),names=Array.from({length:years},(_,i)=>String(last-i)).filter(yr=>Array.from({length:12},(_,k)=>read(`${yr}-${String(k+1).padStart(2,'0')}`)).some(v=>v!=null));
 const cell=(yr,k)=>{const m=`${yr}-${String(k).padStart(2,'0')}`,v=read(m);if(v==null)return '<td></td>';const g=ratio(m);return `<td${m===latest?' class="now"':''}><b>${text(v)}</b><i class="${tone(g)}">${g==null?'':pct(g)}</i></td>`};
 if(narrow){const show=names.slice(0,4).reverse();return `<table class="yt4"><thead><tr><th></th>${show.map(y=>`<th>${y}</th>`).join('')}</tr></thead><tbody>${Array.from({length:12},(_,i)=>`<tr><th>${i+1}월</th>${show.map(y=>cell(y,i+1)).join('')}</tr>`).join('')}</tbody></table>`}
 return `<table class="yt12"><thead><tr><th></th>${Array.from({length:12},(_,i)=>`<th>${i+1}월</th>`).join('')}</tr></thead><tbody>${names.map(y=>`<tr><th>${y}</th>${Array.from({length:12},(_,i)=>cell(y,i+1)).join('')}</tr>`).join('')}</tbody></table>`;
}
export const yoyOf=(rows,m)=>change(rows[m]?.value,rows[priorYear(m)]?.value);
export {windowMonths};
