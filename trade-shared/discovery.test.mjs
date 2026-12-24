/* 원자료 → 품목 → 목록·검색·상세 창 글자. 앞은 지어낸 자료로, 뒤는 저장소에 든 진짜 자료로 본다. */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import {gunzipSync} from 'node:zlib';
import {build as japan} from '../japan-exports/source.mjs';
import {build as america} from '../us-trade/source.mjs';
import {lists,sorted,search,childrenOf,parentOf,companyText} from './items.mjs';
import {notices,loadJson,isSnapshot} from './load.mjs';
import {pageHtml,foundHtml,detailHtml,plotHtml,csvText,reader} from './board.mjs';
import {windowMonths} from '../japan-exports/metrics.mjs';

const last='2026-08',months=windowMonths(last,72),rising=(k=1)=>Object.fromEntries(months.map((m,i)=>[m,(100+i)*k]));
const JP={flows:{export:'일본 수출'},words:{export:'수출'},floor:1e6,show:12,tabs:{record:'5년 신고가',near:'신고가 근접',main:'주요 품목'},money:[[1e6,'bil JPY'],[1e3,'mil JPY'],[1,'천 엔']],codeName:'HS',csv:{place:'상대국',unit:'천 엔'}};
const US={flows:{export:'미국 수출',import:'미국 수입'},words:{export:'수출',import:'수입'},floor:0,show:16,tabs:{record:'5년 최고',near:'최고치 근접',main:'주요 품목'},money:[[1e6,'mil USD'],[1e3,'천 달러'],[1,'달러']],codeName:'분류코드',csv:{place:'상대국',unit:'USD, 계절조정'}};
const state=(o={})=>({flow:'export',tab:'record',sort:'value',group:'전체',country:'WORLD',more:false,favorites:new Set(),...o});
const ids=list=>list.map(i=>i.id);

/* ── 미국: 방향이 다르면 다른 품목 ── */
{
 const hit=(flow,code,values,name)=>({id:`discovery-${flow}-${code}`,flow,code,name,sourceName:name,values});
 const discovery={latestMonth:last,items:[hit('import','12345',rising(),'<작은 것>'),hit('import','99999',rising(1e5),'큰 것'),hit('export','54321',rising(),'수출품')]};
 const d=america({trade:{latestMonth:last,items:[]},catalog:[],discovery,companies:{'import:12345':{companies:'수입사 1111'},'12345':{companies:'공통 2222'},'54321':{companies:'상장사 미확인'}},status:{ok:true},hitStatus:{ok:true}});
 const item=d.items.find(i=>i.codes[0]==='12345');
 assert.equal(item.rows[last].value,171,'원자료 값을 바꾸지 않는다');
 assert.equal(item.companies,'수입사 1111','방향까지 맞는 회사가 먼저다');
 assert.equal(d.items.find(i=>i.flow==='export').companies,'','확인 못 한 회사는 적지 않는다');
 assert.deepEqual(sorted(lists(d.items,{flow:'import'}).record).map(i=>i.codes[0]),['99999','12345'],'금액 큰 순');
 assert.deepEqual(lists(d.items,{flow:'export'}).record.map(i=>i.codes[0]),['54321']);
 const html=pageHtml(US,d,state({flow:'import'}));
 assert.ok(html.includes('&lt;작은 것&gt;')&&!html.includes('<작은 것>'));assert.ok(!html.includes('수출품'));assert.ok(html.includes('단위: mil USD'));
 assert.ok(foundHtml(US,d.items,'<img').includes('찾는 품목이 없습니다'));
}

/* ── 일본: 상위·세부, 합치기, 작은 품목 ── */
{
 const near=(k=1)=>({...rising(k),[last]:168*k}),low=()=>({...rising(1e6),'2026-01':9e9});
 const hit=(code,values,name='x')=>({id:'discovery-export-'+code,code,name,values});
 const discovery={latestMonth:last,items:[hit('8703',rising(1e6),'MOTOR CARS'),hit('870322',rising(2e5)),hit('8504',near(1e6)),hit('850421',rising(3e5)),hit('3926',rising(1)),hit('9999',{...rising(1e6),'2025-01':undefined})]};
 const main={latestMonth:last,months,countries:[['304','미국']],items:[
  {id:'cars',name:'차',group:'소비재',hs:['8703'],note:'범위',value:months.map((m,i)=>(100+i)*1e6),unit:'NO',quantity:months.map(()=>1000),share:[['304',9e7]]},
  {id:'both',name:'둘',group:'산업재',hs:['8504','8505'],note:'',value:Object.values(low()),share:[]}]};
 const d=japan({main,discovery,names:{8703:'승용차',870322:'소형차',8504:'변압기'},companies:{},status:{ok:true},hitStatus:{ok:true}});
 const all=lists(d.items,{flow:'export',floor:1e6}),of=code=>d.items.find(i=>i.codes.length===1&&i.codes[0]===code);
 assert.deepEqual(d.warnings,[]);
 assert.deepEqual(ids(all.record),['cars','discovery-export-850421'],'상위가 신고가면 세부는 그 안에, 상위가 근접뿐이면 세부를 따로 세운다');
 assert.deepEqual(ids(all.near),['discovery-export-8504']);
 assert.equal(of('8703').name,'승용차');assert.equal(of('8703').original,'MOTOR CARS','코드가 같은 주요 품목과 발굴 품목은 하나로 합친다');assert.equal(d.items.filter(i=>i.codes.includes('8703')).length,1);
 assert.equal(of('3926').stand.record,true);assert.ok(!all.record.includes(of('3926')),'월 10억 엔이 안 되는 품목은 목록에 세우지 않는다');
 assert.deepEqual(ids(search(d.items,'3926')),['discovery-export-3926'],'작은 품목도 검색으로는 찾는다');
 assert.equal(of('9999').stand.complete,false,'60개월이 다 없으면 신고가라고 하지 않는다');
 assert.deepEqual(ids(childrenOf(d.items,of('8703'))),['discovery-export-870322']);assert.equal(parentOf(d.items,of('870322')).id,'cars');
 assert.deepEqual(ids(search(d.items,'870322')),['discovery-export-870322']);assert.equal(search(d.items,'motor')[0].id,'cars');assert.equal(search(d.items,'소형')[0].name,'소형차');assert.deepEqual(search(d.items,'  '),[]);
 assert.ok(sorted(all.main,'growth').at(-1).stand.yoy<=sorted(all.main,'growth')[0].stand.yoy);

 // 상세 창 — 관심은 주요 품목만, 수량·단가는 단위가 있는 품목만
 const D={metric:'value',view:'month',range:null,country:'WORLD',favorites:new Set()},car=of('8703'),small=of('870322');
 const open=detailHtml(JP,d,car,D);assert.ok(open.includes('data-fav')&&open.includes('data-metric="price"')&&open.includes('미국 <b>53%</b>')&&open.includes('소형차'));
 const plain=detailHtml(JP,d,small,D);assert.ok(!plain.includes('data-fav')&&!plain.includes('data-metric')&&plain.includes('상위 품목'));
 assert.deepEqual((plotHtml(JP,car,car.rows,D,1400).match(/<svg/g)||[]).length,2);
 const price=reader(car.rows,'price',{money:JP.money,unit:'NO'});assert.equal(price.unit,'만 엔/개');assert.equal(price.read(last),17100,'1,710억 엔 ÷ 1,000개');
 const csv=csvText(JP,{...car,name:'차 "특"'},car.rows,'');assert.ok(csv.startsWith('\ufeff'));assert.equal(csv.split('\r\n').length,73);assert.ok(csv.includes('"차 ""특"""'));assert.ok(csv.split('\r\n').at(-1).includes('"171000000"'),'CSV 는 원자료 단위 그대로');
}
assert.equal(companyText('반다이남코 7832 / 포켓몬 등 복수 IP','ASML ASML · 상장사 미확인','이비덴 4062 · ABF 밸류체인'),'반다이남코 7832 · ASML · 이비덴 4062');

/* ── 못 받은 자료를 0건처럼 보이지 않는다 ── */
{
 const good={latestMonth:last,items:[1]},say=o=>notices({mains:good,hits:good,status:{ok:true},hitStatus:{ok:true},names:{},companies:{},tab:'신고가 목록',...o}).join(' ');
 assert.equal(say({}),'');
 assert.match(say({hits:null}),/신고가 목록 자료를 불러오지 못했습니다/);assert.match(say({mains:null}),/주요 품목 자료를 불러오지 못했습니다/);
 assert.match(say({hitStatus:{ok:false}}),/최근 갱신에 실패/);assert.match(say({status:null}),/확인하지 못했습니다/);
 assert.match(say({hits:{...good,latestMonth:'2026-07'}}),/발표월이 다릅니다.*2026년 7월.*2026년 8월/);assert.match(say({names:null}),/일부를 불러오지 못했습니다/);
 const lost=japan({main:null,discovery:null});
 for(const tab of ['record','main']){const html=pageHtml(JP,lost,state({tab}));assert.ok(html.includes('불러오지 못했습니다'));assert.ok(!/<b>0<\/b>/.test(html)&&!html.includes('품목이 없습니다'),tab)}
 assert.ok(pageHtml(JP,null,state()).includes('불러오는 중'));
 globalThis.fetch=async()=>({ok:true,json:async()=>({items:[]})});await assert.rejects(loadJson('x',isSnapshot),'빈 자료는 실패다');
 globalThis.fetch=async()=>({ok:false});await assert.rejects(loadJson('x'));
}

/* ── 저장소에 든 진짜 자료 ── */
const read=path=>JSON.parse(fs.readFileSync(new URL('../'+path,import.meta.url),'utf8'));
{
 const main=read('japan-exports/data/main.json'),full=JSON.parse(gunzipSync(fs.readFileSync(new URL('../japan-exports/data/exports.json.gz',import.meta.url))));
 assert.equal(main.latestMonth,full.latestMonth);assert.equal(main.items.length,full.items.length);
 const same=(months,light,rows,key,where)=>months.forEach((m,i)=>assert.equal(light[i],rows[m]?.[key]??null,`${where} ${m} ${key}`));
 for(const [n,i] of main.items.entries())same(main.months,i.value,full.items[n].series.WORLD,'value',i.id);
 for(const [code] of main.countries){
  const c=read(`japan-exports/data/country/${code}.json`);assert.equal(c.latestMonth,main.latestMonth,code);
  for(const [id,v] of Object.entries(c.items))same(c.months,v.value,full.items.find(i=>i.id===id).series[code],'value',code+' '+id);
 }
 const discovery=read('japan-exports/data/discovery.json');
 if(discovery.latestMonth===main.latestMonth)for(const i of main.items.filter(i=>i.hs.length===1)){
  const twin=discovery.items.find(d=>d.code===i.hs[0]);if(twin)assert.equal(twin.values[main.latestMonth],i.value.at(-1),'두 수집이 같은 달 같은 금액이어야 한다: '+i.id);
 }
 const d=japan({main,discovery,names:read('japan-exports/hs-ko.json'),companies:read('japan-exports/discovery-companies.json'),status:read('japan-exports/data/status.json'),hitStatus:read('japan-exports/data/discovery-status.json')});
 check(JP,d,'export');
}
{
 const d=america({trade:read('us-trade/data/trade.json'),catalog:read('us-trade/catalog.json'),discovery:read('us-trade/data/discovery.json'),companies:read('us-trade/discovery-companies.json'),status:read('us-trade/data/status.json'),hitStatus:read('us-trade/data/discovery-status.json')});
 for(const flow of ['export','import'])check(US,d,flow);
 const out=['record','near','main'].map(tab=>pageHtml(US,d,state({flow:'export',tab,more:true}))).join(''),into=['record','near','main'].map(tab=>pageHtml(US,d,state({flow:'import',tab,more:true}))).join('');
 assert.ok(!out.includes('TSMC')&&into.includes('TSMC'));assert.ok(!into.includes('보잉')&&out.includes('보잉'));
}
function check(cfg,d,flow){
 const all=lists(d.items,{flow,floor:cfg.floor});
 for(const tab of ['record','near','main']){
  const html=pageHtml(cfg,d,state({flow,tab,more:true}));
  assert.equal((html.match(/class="zc"/g)||[]).length,all[tab].length,flow+' '+tab);assert.doesNotMatch(html,/undefined|NaN|null/);
  assert.ok(!html.includes(cfg===JP?'USD':'JPY'),'일본은 엔, 미국은 달러만');
 }
 for(const item of d.items.filter(i=>i.flow===flow)){
  const D={metric:'value',view:'month',range:null,country:'WORLD',favorites:new Set()};
  assert.doesNotMatch(detailHtml(cfg,d,item,D)+plotHtml(cfg,item,item.rows,D,1400)+plotHtml(cfg,item,item.rows,{...D,view:'year'},360),/undefined|NaN/,item.id);
 }
}
console.log('자료 묶기 · 목록 · 검색 · 상세 · 실패 표시 · 원자료 일치: 통과');
