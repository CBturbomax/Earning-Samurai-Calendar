/* 수출입 한 화면(trade/) — 종목 한 줄의 숫자·그림과 갈래. */
import assert from 'node:assert/strict';
import {existsSync,readFileSync} from 'node:fs';
import {flowOf,cardHtml,tabsHtml,sectorsHtml,find,inSector,inState,share,corr,spread,wordOf,boxOf,saleLines} from '../../trade/picks.mjs';
import {nation,placeHtml} from '../../trade/flags.mjs';
// 달마다 1억 유로씩 늘 같은 수입 → 분기 3억 유로 = 3.3억 달러 = 4,950억원. 매출은 분기 9,900억원
const v=Array.from({length:60},()=>1e8),d={id:'x',name:'한국산 라면',route:['한국','유럽','라면'],month:'2026-10',y3:40,was:20,sig:'가속',v,g:[],item:{'2Q26':20,'3Q26':30},now:['4Q26',40],
 cos:[{co:'가나',key:'kr:1',sales:'국내',r:.8,lead:1,lag:1,comp:{'1Q26':10,'2Q26':20,'3Q26':33}}]};
const row={key:'kr:1',co:'가나',sec:'소비재',state:3,score:9,lead:1,ev:[['ei','x',1]]},ai={key:'us:2',co:'다라',sec:'AI·반도체',state:1,score:99,ev:[]};
const year=c=>Object.fromEntries([2022,2023,2024,2025,2026].flatMap(y=>['03','06','09','12'].map(m=>[`${y}-${m}`,c])));
const data={ei:[d],px:{'kr:1':['2021-11',Array.from({length:62},(_,i)=>100+i),5]},amt:{'kr:1':{cur:'KRW','국내':['1Q25',Array(7).fill(990000)]}},co:[ai,row],fx:{EUR:year(1/1.1),KRW:year(1500)}};
const f=flowOf(row,data),q=k=>f.rows.find(r=>r.q===k);
assert.equal(f.rows.length,16);assert.equal(f.rows.at(-1).q,'4Q26');
assert.ok(Math.abs(q('3Q26').item-495000)<1,'품목 금액을 회사 통화(100만)로');assert.equal(q('4Q26').item,null,'덜 찬 분기는 막대를 그리지 않는다');
assert.ok(Math.abs(f.cover-.5)<1e-6);assert.ok(Math.abs(f.tail.at-(q('3Q26').t+1/3))<1e-9);assert.equal(f.tail.v,40);
assert.equal(q('4Q26').px,161);assert.equal(q('4Q26').py,Math.round((161/149-1)*100));
const pc=boxOf(1600,1680),phone=boxOf(343,390);assert.ok(!pc.stack&&phone.stack&&!boxOf(740,800).stack);
for(const box of [pc,phone]){const card=cardHtml(row,data,0,box,true);
 for(const word of ['<i>한국</i>','<i>유럽</i>','라면','0.8','50%','국내 매출 대비 수출','>국내 매출</text>','>+33%</text>','수출 +40%','매출보다 1개 분기 선행','모두 강함','../?co=kr%3A1'])assert.ok(card.includes(word),word);
 assert.ok(!/NaN|undefined|Infinity/.test(card))}
assert.ok(!/undefined|<em/.test(cardHtml({...row,state:-1},data,0,pc,true)),'갈래에 없는 회사도 검색하면 나온다');
const bare=cardHtml(row,{...data,px:{},fx:null},0,pc);assert.ok(bare.includes('</svg>')&&!/NaN|undefined|Infinity|대비/.test(bare),'주가·환율이 없어도 카드는 나오고 비율은 비운다');
assert.equal(flowOf({...row},{...data,fx:{EUR:{},KRW:year(1500)}}).cover,null);
assert.equal(wordOf('ei',{route:['전 세계','유럽','x']}),'수입');assert.equal(wordOf('im',{}),'수입');
assert.deepEqual([share(null),share(.004),share(.72),share(1.89),share(32.4),corr(.71),corr(.96)],['','1% 미만','72%','189%','32배','0.7','0.96']);
const s=spread([{y:10},{y:12},{y:11}],20,5,100).map(a=>a.y);assert.ok(s[1]-s[0]>19&&s[2]-s[1]>19&&s[0]>=5);
assert.deepEqual([saleLines({sales:''},120,19),saleLines({sales:'지역:유럽'.slice(3)},120,19)],[['전사 매출'],['유럽 매출']]);assert.equal(saleLines({sales:'엔터테인먼트·테크놀로지&서비스'},120,19).length,2);
assert.deepEqual([nation('us:STM'),nation('jp:6866'),nation('eu:MC'),nation('us:NKE')],['CH','JP','FR','US']);
assert.ok(placeHtml('중국·베트남',14,true).includes('class="sr"'));
assert.ok(!inSector(ai,'')&&inSector(ai,'AI·반도체')&&inSector(row,''),'처음 화면에는 AI·반도체가 없다');
assert.ok(inState(row,9)&&inState(row,3)&&!inState(ai,9));
assert.match(tabsHtml(data.co,3,''),/모두 강함 <b>1</);assert.match(sectorsHtml(data.co,'',1),/AI·반도체 <b>1</);
assert.equal(find(data.co,' '),null);assert.deepEqual(find(data.co,'다 라'),[ai]);
// 실제 자료: 모든 회사의 모든 품목이 깨지지 않고, 나라 이름마다 국기가 있다
const real='japan-exports/data/insight.json';
if(existsSync(real)&&existsSync('data/fx_q.json')){const doc={...JSON.parse(readFileSync(real)),fx:JSON.parse(readFileSync('data/fx_q.json')).rates};let n=0;
 for(const r of doc.co)r.ev.forEach((_,i)=>{assert.ok(!/NaN|undefined|Infinity/.test(cardHtml(r,doc,i,phone)),r.key);n++});assert.ok(n>300)}
console.log('수출입 한 화면: 규모 · YoY · 갈래 · 검색 통과');
