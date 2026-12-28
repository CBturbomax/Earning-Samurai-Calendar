/* 수출입 한 화면(trade/) — 종목 한 줄의 숫자·그림과 갈래. */
import assert from 'node:assert/strict';
import {existsSync,readFileSync} from 'node:fs';
import {pairOf,cardHtml,tabsHtml,sectorsHtml,find,inSector,inState} from '../../trade/picks.mjs';
import {corr,wordOf,saleLines,tapeOf,tapeBox,tapeSvg,endsSvg,plan,spanOf,mi,qi} from '../../trade-shared/tape.mjs';
import {nation,placeHtml} from '../../trade/flags.mjs';
import {strongRows,strongHtml,panels} from '../../trade/strong.mjs';
import {turnRows,turnsHtml,record,spread,QUARTERS} from '../../trade/turns.mjs';
// 달마다 1억 유로씩 늘 같은 수입 → 분기 3억 유로 = 3.3억 달러 = 4,950억원. 매출은 분기 9,900억원
const v=Array.from({length:60},()=>1e8),d={id:'x',name:'한국산 라면',route:['한국','유럽','라면'],month:'2026-10',y3:40,was:20,sig:'가속',v,g:v.map((_,i)=>i<12?null:40),item:{'2Q26':20,'3Q26':30},now:['4Q26',40],
 cos:[{co:'가나',key:'kr:1',sales:'국내',r:.8,lead:1,lag:1,comp:{'1Q26':10,'2Q26':20,'3Q26':33}}]};
const row={key:'kr:1',co:'가나',sec:'소비재',state:3,score:9,lead:1,ev:[['ei','x',1]]},ai={key:'us:2',co:'다라',sec:'AI·반도체',state:1,score:99,ev:[]};
const year=c=>Object.fromEntries([2022,2023,2024,2025,2026].flatMap(y=>['03','06','09','12'].map(m=>[`${y}-${m}`,c])));
const data={ei:[d],px:{'kr:1':['2021-11',Array.from({length:62},(_,i)=>100+i),5]},amt:{'kr:1':{cur:'KRW','국내':['1Q25',Array(7).fill(990000)]}},co:[ai,row],fx:{EUR:year(1/1.1),KRW:year(1500)}};
// 단위는 모두 mil USD: 유로 수입 1억 → 1.1억 달러, 매출 9,900억원 → 660 mil USD
const pair=pairOf(row,data),z=tapeOf(pair,data),at=m=>z.months.find(x=>x.t===mi(m)),qt=q=>z.quarters.find(x=>x.q===qi(q));
assert.ok(Math.abs(at('2026-08').v-110)<1e-6&&Math.abs(qt('3Q26').v-660)<1e-6);assert.equal(at('2026-11').v,null);assert.equal(at('2026-12').p,161);assert.equal(qt('3Q26').y,33);
assert.deepEqual(spanOf(z),[mi('2022-01'),mi('2026-12')],'처음에는 최근 5년');assert.equal(z.wait,mi('2026-10'),'매출이 아직 안 나온 달');
const pc=tapeBox(1580,1680),phone=tapeBox(330,390);assert.ok(!pc.ph&&phone.ph&&!tapeBox(700,800).ph);
for(const box of [pc,phone]){const card=cardHtml(row,data,0,box);
 for(const word of ['<i>한국</i>','<i>유럽</i>','라면 수출','<b>0.8</b><span>상관관계</span>','>국내 매출</text>','>660</text>','>110</text>','>mil USD</text>','>수출 YoY</text>','>매출 YoY</text>','>+33%</text>','>161엔</text>'.replace('엔','원'),'../?co=kr%3A1'])assert.ok(card.includes(word),word);
 assert.ok(!/NaN|undefined|Infinity/.test(card));assert.equal((card.match(/class="bar"/g)||[]).length,58)}
const seen=endsSvg(z,plan(z,pc),mi('2025-05'));assert.ok(seen.includes('2025년 5월')&&seen.includes('660')&&seen.includes('110'),'짚은 달의 값');
const near=tapeSvg(z,pc,[mi('2025-01'),mi('2025-12')]);assert.equal((near.match(/class="bar"/g)||[]).length,12,'끌어서 고른 기간만');
const bare=cardHtml(row,{...data,px:{},fx:{}},0,pc);assert.ok(bare.includes('</svg>')&&!/NaN|undefined|Infinity/.test(bare)&&!bare.includes('class="bar"'),'환율이 없으면 어림하지 않고 비운다');
assert.equal(wordOf('ei',{route:['전 세계','유럽','x']}),'수입');assert.equal(wordOf('im',{}),'수입');
assert.deepEqual([corr(.71),corr(.96)],['0.7','0.96']);
assert.deepEqual([saleLines({sales:''},120,19),saleLines({sales:'지역:유럽'.slice(3)},120,19)],[['전사 매출'],['유럽 매출']]);assert.equal(saleLines({sales:'엔터테인먼트·테크놀로지&서비스'},120,19).length,2);
assert.deepEqual([nation('us:STM'),nation('jp:6866'),nation('eu:MC'),nation('us:NKE')],['CH','JP','FR','US']);
assert.ok(placeHtml('중국·베트남',14,true).includes('class="sr"'));
assert.ok(!inSector(ai,'')&&inSector(ai,'AI·반도체')&&inSector(row,''),'처음 화면에는 AI·반도체가 없다');
assert.ok(inState(row,9)&&inState(row,3)&&!inState(ai,9));
assert.match(tabsHtml(data.co,3,''),/모두 강함 <b>1</);assert.match(sectorsHtml(''),/>AI·반도체</);
assert.equal(find(data.co,' '),null);assert.deepEqual(find(data.co,'다 라'),[ai]);
// 맨 위: 수출입이 크게 바뀐 분기에 매출 방향을 잘 맞혀 온 회사만. 안 나온 매출은 값 대신 방향만
assert.deepEqual(record({'1Q25':0,'2Q25':20,'3Q25':25,'4Q25':5,'1Q26':30},{'1Q25':0,'2Q25':5,'3Q25':50,'4Q25':50,'1Q26':60}),{log:{'2Q25':[1,true],'4Q25':[-1,false],'1Q26':[1,true]},hit:2,times:3},'크게 바뀐 분기만 세고, 매출이 그대로면 틀린 것');
const wave=(a,b)=>Object.fromEntries(['1Q25','2Q25','3Q25','4Q25','1Q26','2Q26','3Q26'].map((q,i)=>[q,i%2?a:b])),turned=(comp)=>({...data,ei:[{...d,item:wave(40,10),cos:[{...d.cos[0],comp}]}],turn:[{key:'kr:1',ev:['ei','x'],up:1,was:['3Q26',10],now:['4Q26',40],score:8}]});
const [t]=turnRows(turned(wave(30,5)));assert.deepEqual([t.hit,t.times,t.qs.length,t.qs.at(-1),t.item.at(-1),t.sales.at(-1)],[6,6,QUARTERS,'4Q26',40,null]);
assert.deepEqual(turnRows(turned(wave(5,30))),[],'늘 틀려 온 회사는 싣지 않는다');assert.deepEqual(turnRows(data),[],'신호가 없으면 비운다');
for(const small of [true,false]){const html=turnsHtml([t],small,{},{at:'c10',html:'<p>연 차트</p>'});
 for(const word of ['매출 방향 적중 기록','<b>6</b>/6','가속 신호','국내 매출','라면 수출','data-open="kr:1"','data-slot="c10"><p>연 차트</p>','>1Q22<','>4Q26<'])assert.ok(html.includes(word),word);assert.ok(!/NaN|undefined|Infinity/.test(html)&&!html.includes('둔화 신호'));assert.equal((html.match(/class="ok"/g)||[]).length,6)}
assert.deepEqual(spread([t,{...t,key:'b'}]).map(a=>a.length),[1,1]);assert.equal(turnsHtml([],false),'');
// 첫머리: 이번 분기 수출입 · 전사 매출 · 영업이익이 모두 강한 회사만
const grown=(a,b)=>['3Q25',[a,a,a,a,b]],firm=(over={},total=grown(100,150),op=grown(10,20),more={})=>({...data,...more,ei:[{...d,...over}],amt:{'kr:1':{cur:'KRW','':total,op,'국내':grown(60,90)}}});
const [s]=strongRows(firm());assert.deepEqual([s.now,s.sales,s.profit,s.q,s.sq,s.score],[40,50,100,'4Q26','3Q26',40]);
for(const [why,doc] of [['수출입이 약함',firm({now:['4Q26',19]})],['수출입이 꺾임',firm({item:{'3Q26':80}})],['매출이 약함',firm({},grown(100,110))],['적자에서 벗어난 이익은 YoY 가 없다',firm({},undefined,grown(-5,20))],['그 매출이 회사의 20% 미만',firm({},grown(1000,1500))],['이번 분기 한 달이라도 약함',firm({g:v.map((_,i)=>i===59?5:40)})],['둔화 신호',firm({},undefined,undefined,{turn:[{key:'kr:1',up:0}]})]])assert.deepEqual(strongRows(doc),[],why);
{const doc=firm(),four=panels(s,doc);assert.deepEqual([four.flow.length,four.sales.length,four.from],[60,20,mi('2022-01')]);assert.ok(Math.abs(four.sales[18].v-.1)<1e-9);
 const html=strongHtml([s],doc,0,{at:'s0',html:'<p>연 차트</p>'});for(const word of ['data-open="kr:1"','data-slot="s0"><p>연 차트</p>','수출 4Q26','매출 3Q26','영업이익 3Q26','+100%','>2022년<'.replace('20',''),'2026년 10월'.slice(2)])assert.ok(html.includes(word),word);assert.ok(!/NaN|undefined|Infinity/.test(html));assert.equal(strongHtml([],doc),'')}
// 실제 자료: 모든 회사의 모든 품목이 깨지지 않고, 나라 이름마다 국기가 있다
const real='japan-exports/data/insight.json';
if(existsSync(real)&&existsSync('data/fx_q.json')){const doc={...JSON.parse(readFileSync(real)),fx:JSON.parse(readFileSync('data/fx_q.json')).rates};let n=0;
 for(const r of doc.co)r.ev.forEach((_,i)=>{assert.ok(!/NaN|undefined|Infinity/.test(cardHtml(r,doc,i,phone)),r.key);n++});assert.ok(n>300);
 const strong=strongRows(doc);assert.ok(!/NaN|undefined|Infinity/.test(strongHtml(strong,doc,99)));const all=turnRows(doc);for(const small of [true,false])assert.ok(!/NaN|undefined|Infinity/.test(turnsHtml(all,small,{c:99})))}
console.log('수출입 한 화면: 단위 · 차트 · 갈래 · 검색 통과');
