/* 일본 수출 · 일본 수입 · 미국 · 유럽 · 동남아 수출입은 같은 틀을 쓴다 — 다섯 index.html 의 뼈대와 그림을 본다. */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import './picks.mjs';
import {pct,amount,tone,place,ticks,bars,growth,season,yearTable} from '../../trade-shared/chart.mjs';
import {monthsOf} from '../../trade-shared/board.mjs';
import {windowMonths,change,priorYear} from '../../japan-exports/metrics.mjs';
const root=new URL('../../',import.meta.url),text=path=>fs.readFileSync(new URL(path,root),'utf8');

/* 뼈대 */
const pages=['japan-exports/index.html','us-trade/index.html','eu-trade/index.html','japan-imports/index.html','asean-trade/index.html'],code=['board.mjs','items.mjs','highlights.mjs','chart.mjs','load.mjs','insight.mjs','tape.mjs','plain.mjs'].map(f=>'trade-shared/'+f).concat(['japan-exports/','us-trade/','eu-trade/','japan-imports/','asean-trade/'].flatMap(d=>[d+'app.js',d+'source.mjs']),'japan-exports/themes.mjs');
for(const page of pages){
 const html=text(page);
 for(const id of ['insight','q','qlist','board','md','mdBox'])assert.ok(html.includes(`id="${id}"`),`${page} #${id}`);
 assert.ok(html.includes('family=42dot+Sans')&&!/Pretendard|Noto/.test(html),'글꼴은 42dot Sans 하나');
 for(const [,path] of html.matchAll(/(?:href|src)="([^":#?]+\.(?:mjs|js|css|png))/g))assert.ok(fs.existsSync(new URL(path,new URL(page,root))),`${page} → ${path}`);
}
const menu=html=>[...html.match(/<nav[\s\S]*<\/nav>/)[0].matchAll(/<a[^>]*>([^<]+)<\/a>/g)].map(m=>m[1]);
for(const page of [...pages,'trade/index.html'])assert.deepEqual(menu(text(pages[0])),menu(text(page)),page+' 메뉴가 같다');
// 꼬리표가 하나라도 다르면 브라우저가 옛 조각과 새 조각을 섞어 쓴다.
const tags=new Set([...pages,'trade/index.html','trade/app.js','trade/picks.mjs','trade/flags.mjs',...code].flatMap(f=>[...text(f).matchAll(/\.(?:mjs|js|css)\?v=([\w-]+)/g)].map(m=>m[1])));
assert.equal(tags.size,1,'꼬리표(?v=)는 전부 같아야 한다: '+[...tags]);
for(const f of code)assert.doesNotMatch(text(f),/from '\.[^'?]+'/,f+' 의 import 에 꼬리표가 빠졌다');

/* 숫자 읽는 법 */
assert.deepEqual([12.4,-0.3,0.4,999.4,1000,329237,null,Infinity].map(pct),['+12%','0%','0%','+999%','11배','3,293배','—','—']);
assert.deepEqual([1763.2,12.34,9.94,9.96,.04,0,null].map(amount),['1,763','12','9.9','10','0.1 미만','0','—']);
assert.deepEqual([3,-3,.2,null].map(tone),['up','dn','','']);
assert.deepEqual(ticks(1763),[0,500,1000,1500]);assert.deepEqual(ticks(0),[0]);

/* 글자는 겹치지 않는다 */
const spots=place([0,1,2,3].map(i=>({i,x:20*i,w:40,up:100,dir:-1})),{size:15,top:0,bottom:200});
assert.equal(spots.size,4);const at=[...spots.values()];for(let i=0;i<4;i++)for(let k=i+1;k<4;k++)assert.ok(Math.abs(20*(i-k))>=40||Math.abs(at[i]-at[k])>=16);
assert.equal(place(Array.from({length:9},(_,i)=>({i,x:0,w:40,up:100,dir:-1})),{size:15,top:0,bottom:200}).size,5,'다섯 줄이 넘으면 감춘다(올리면 보인다)');

/* 그림과 표 */
const last='2026-08',rows=Object.fromEntries(windowMonths(last,72).map((m,i)=>[m,{value:1000+i*10}])),read=m=>rows[m]?.value??null,ratio=m=>change(read(m),read(priorYear(m))),months=windowMonths(last,60),values=months.map(read);
const chart=bars({months,values,width:1428,latest:last});
assert.equal((chart.match(/class="bar"/g)||[]).length,60);assert.equal((chart.match(/fill="#FFB020"/g)||[]).length,1,'최신 달만 노랑');assert.ok(chart.includes('>1,710<'));
const wave=windowMonths(last,60).map((m,i)=>20000+i*37+(i%7)*90);
for(const [v,w] of [[values,1428],[wave,1428],[wave,1112],[wave,782]])assert.doesNotMatch(bars({months,values:v,width:w,latest:last})+growth({months,values:v.map((x,i)=>i%11-5),width:w}),/class="(?:val|gro)[^"]*vh"/,'값을 하나도 빠뜨리지 않는다 '+w);
assert.ok(bars({months,values:values.map(()=>null),width:1428,latest:last}).includes('금액이 없습니다'));
const line=growth({months:[last],values:[-50],width:360});assert.ok(line.includes('-50%'));
const wild=growth({months:months.slice(-12),values:[5,8,3,40000,6,4,7,2,9,5,6,3],width:1428});assert.ok(wild.includes('401배'),'잘라 그려도 글자는 진짜 숫자다');assert.equal((wild.match(/fill="#0f1419"/g)||[]).length,1,'자른 점은 속을 비운다');
const years=season({latest:last,read,width:1428});for(const y of ['2022','2023','2024','2025','2026'])assert.ok(years.includes(`>${y}<`),y);assert.equal((years.match(/<path/g)||[]).length,5);
const table=yearTable({latest:last,read,ratio});assert.equal((table.match(/class="now"/g)||[]).length,1);assert.ok(table.indexOf('>2026<')<table.indexOf('>2025<'));
assert.equal((yearTable({latest:last,read,ratio,narrow:true}).match(/<tr>/g)||[]).length,13,'폰에서는 달이 세로로 선다');

/* 처음 보이는 기간 — 값 글자가 겹겹이 쌓이지 않을 만큼 */
const item={latest:last};assert.equal(monthsOf(item,null,read,1428).length,60);assert.equal(monthsOf(item,null,read,358).length,24);assert.equal(monthsOf(item,null,m=>read(m)*1000,358).length,13);
assert.equal(monthsOf(item,'full',read,358).length,60);assert.deepEqual(monthsOf(item,['2026-01','2026-03'],read,358),['2026-01','2026-02','2026-03']);
console.log('두 페이지 뼈대 · 숫자 표기 · 그림 · 표: 통과');
