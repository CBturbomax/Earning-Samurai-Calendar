/* 수출입 한 화면(trade/) — 종목 카드의 숫자와 갈래. */
import assert from 'node:assert/strict';
import {linesOf,cardHtml,tabsHtml,sectorsHtml,stripSvg,find,inSector} from '../../trade/picks.mjs';
const v=Array.from({length:60},(_,i)=>1e8*(1+i/30)),d={id:'x',name:'한국산 라면',route:['한국','유럽','라면'],month:'2026-10',y3:40,was:20,sig:'가속',v,g:[],to:[['미국',30,20,40],['중국',-3,2,20]],item:{},now:['4Q26',40],
 cos:[{co:'가나',key:'kr:1',sales:'국내',r:.8,comp:{'1Q26':10,'2Q26':20,'3Q26':33}}]};
const row={key:'kr:1',co:'가나',sec:'소비재',state:3,score:9,ev:[['ei','x',1]]},ai={key:'us:2',co:'다라',sec:'AI·반도체',state:3,score:99,ev:[]};
const data={ei:[d],px:{'kr:1':['2021-11',Array.from({length:61},(_,i)=>100+i),5]},amt:{'kr:1':{cur:'KRW','국내':['1Q25',[1,2,3,4,5,6,7]],op:['1Q25',[-5,10,10,10,3,20,30]]}},co:[ai,row]};
const {items,rest}=linesOf(row,data);
assert.equal(items[0].bars.length,24);assert.equal(items[0].bars.at(-1)[1],Math.round(((v[57]+v[58]+v[59])/(v[45]+v[46]+v[47])-1)*100));
assert.deepEqual([rest[0].name,rest[0].v,rest[1].when,rest[1].v],['국내 매출',33,'3Q26',200]);
data.amt['kr:1'].op=['1Q25',[1,1,-10,1,1,1,8]];assert.equal(linesOf(row,data).rest[1].text,'흑자 전환','적자였던 분기와는 비율을 내지 않는다');
const card=cardHtml(row,data,0,{width:480,height:230});
for(const word of ['한국 <i>→</i> 유럽','라면','국내 매출','미국 <b class="up">+30%','중국 <b class="dn">-3%','흑자 전환','../?co=kr%3A1'])assert.ok(card.includes(word),word);
assert.ok(cardHtml(row,{...data,px:{}},0,{width:480,height:230}).includes('</svg>'),'주가가 아직 없어도 카드는 나온다');
assert.ok(!inSector(ai,'')&&inSector(ai,'AI·반도체')&&inSector(row,''),'처음 화면에는 AI·반도체가 없다');
assert.match(tabsHtml(data.co,3,''),/모두 강함 <b>1</);assert.match(sectorsHtml(data.co,'',3),/AI·반도체 <b>1</);
assert.equal(find(data.co,' '),null);assert.deepEqual(find(data.co,'다 라'),[ai]);
assert.equal((stripSvg([['a',5],['b',null],['c',-5]]).match(/<rect/g)||[]).length,2);
console.log('수출입 한 화면: 지표 줄 · 갈래 · 검색 통과');
