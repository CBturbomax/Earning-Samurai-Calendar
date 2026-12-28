/* 다섯 페이지의 app.js 를 흉내 낸 화면에서 실제로 돌린다 — 첫 화면, 목록·방향 바꾸기, 검색, 상세 창, 관심, 자료 실패. */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import {corr,saleName} from '../../trade-shared/tape.mjs';
let base,elements=new Map(),broken=()=>false;const on={},saved={};
function element(id){
 if(!elements.has(id))elements.set(id,{innerHTML:'',value:'',hidden:false,clientWidth:1428,handlers:{},attributes:{},classList:{add(){},remove(){}},
  addEventListener(e,f){(this.handlers[e]||=[]).push(f)},setAttribute(k,v){this.attributes[k]=v},removeAttribute(k){delete this.attributes[k]},contains:()=>false,querySelector:()=>null,querySelectorAll:()=>[],focus(){},blur(){}});
 return elements.get(id);
}
Object.assign(globalThis,{
 document:{querySelector:element,querySelectorAll:()=>[],body:{children:[]},documentElement:element('html'),addEventListener(){},activeElement:null},
 addEventListener:(e,f)=>(on[e]||=[]).push(f),scrollTo(){},innerWidth:1791,CSS:{escape:s=>s},location:{hash:''},
 history:{state:null,pushState(s,_,url){this.state=s;if(url)location.hash=url},replaceState(s){this.state=s},back(){this.state=null;on.popstate.forEach(f=>f())}},
 fetch:async path=>{if(broken(path))throw Error('막힘');return {ok:true,json:async()=>JSON.parse(fs.readFileSync(new URL(path,base),'utf8'))}}});
Object.defineProperty(globalThis,'localStorage',{configurable:true,value:{getItem:k=>saved[k]??null,setItem:(k,v)=>{saved[k]=v}}});
let turn=0;
async function start(folder,hash='',fail=()=>false){
 elements=new Map();for(const k in on)delete on[k];document.documentElement=element('html');history.state=null;location.hash=hash;broken=fail;base=new URL(`../../${folder}/`,import.meta.url);
 element('#insight').querySelector=s=>s.includes(':focus')?null:element('#insight '+s);
 await import(`../../${folder}/app.js?run=${++turn}`);
 for(let i=0;i<200&&board().includes('불러오는 중');i++)await new Promise(r=>setTimeout(r,10));
 assert.ok(!board().includes('불러오는 중'));
}
const board=()=>element('#board').innerHTML,plot=()=>element('#mdPlot').innerHTML,cards=()=>(board().match(/class="zc"/g)||[]).length;
const filled=()=>cards()>0||board().includes('품목이 없습니다');        // 신고가가 하나도 없는 달도 있을 수 있다
const press=(where,dataset)=>{const b={dataset,setAttribute(){},textContent:''};element(where).handlers.click.forEach(f=>f({target:{closest:s=>s==='button'||dataset.open&&s==='[data-open]'?b:null}}));return b};
const type=q=>{element('#q').value=q;element('#q').handlers.input.forEach(f=>f());return element('#qlist').innerHTML};
const go=hash=>{location.hash=hash;on.hashchange.forEach(f=>f())};

await start('us-trade','#import');
assert.ok(board().includes('<h1>미국 수입</h1>')&&board().includes('단위: mil USD')&&filled());assert.equal(document.title,'미국 수입 · 어닝사무라이');
press('#board',{tab:'main'});assert.equal(cards(),8);assert.ok(board().includes('세면용품·화장품')&&board().includes('TSMC')&&!board().includes('보잉'));
go('#export');assert.ok(board().includes('<h1>미국 수출</h1>')&&board().includes('민간 항공기')&&board().includes('셰니어')&&!board().includes('TSMC'));assert.equal(cards(),8,'방향을 바꿔도 고른 목록이 남는다');
const pairs=()=>element('#insight .ils').innerHTML;
const part=s=>element('#insight '+s).innerHTML,choose=dataset=>element('#insight').handlers.click.forEach(f=>f({target:{closest:()=>({dataset})}}));
assert.ok(pairs().includes('연료유')&&!pairs().includes('광통신'),'관련 종목도 방향을 따라 바뀐다');
{const id=[...pairs().matchAll(/data-item="([^"]+)"/g)][1][1];choose({item:id});assert.ok(pairs().includes(`data-item="${id}" aria-pressed="true"`));
 assert.ok(part('.ibc').includes('<svg class="tp"'));for(const s of ['<article','class="tr"','<span>상관관계</span>','mil USD','수출 YoY','매출 YoY'])assert.ok(part('.iz').includes(s),'종목 카드: '+s);assert.ok(!part('.iz').includes('bil JPY'),'수출입과 매출은 같은 단위');assert.equal((part('.izt').match(/data-tab/g)||[]).length,5,'종목 갈래');
 const co=[...part('.ico').matchAll(/data-co="([^"]+)"/g)].at(-1)[1];choose({co});assert.ok(part('.ico').includes(`data-co="${co}" aria-pressed="true"`)&&part('.ibc').includes(encodeURIComponent(co))&&/<b>-?\d\.\d+<\/b><span>상관관계/.test(part('.ibc')),'회사를 누르면 상관과 선이 바뀐다')}
// 견줄 매출(전사·지역)을 바꾸면 상관과 선이 같이 바뀐다
{const d=JSON.parse(fs.readFileSync(new URL('../japan-exports/data/insight.json',base),'utf8')).ex.find(d=>!d.kin&&d.cos.some(c=>c.by));if(d){const c=d.cos.find(c=>c.by);choose({item:d.id,co:c.key});choose({by:'1'});assert.ok(part('.ibc').includes(`<b>${corr(c.by[0].r)}</b><span>상관관계`)&&part('.iby').includes('data-by="1" aria-pressed="true"'));assert.ok(part('.iby').includes(`${saleName(c.by[0])}`),'무슨 매출인지 적는다')}}
assert.ok(type('LNG').includes('data-open'));assert.ok(type('not-matched').includes('찾는 품목이 없습니다'));type('');assert.equal(element('#qlist').hidden,true);

const id=board().match(/data-open="([^"]+)"/)[1];press('#board',{open:id});
assert.equal(element('#md').hidden,false);assert.equal((plot().match(/<svg/g)||[]).length,2);assert.ok(plot().includes('<table')&&plot().includes('mil USD'));assert.ok(!element('#mdBox').innerHTML.includes('data-metric'),'수량이 없는 자료에 수량·단가 단추를 두지 않는다');
press('#md',{view:'year'});assert.equal((plot().match(/<svg/g)||[]).length,1);
press('#md',{fav:''});assert.deepEqual(JSON.parse(saved['us-trade-favorites']),[id]);
press('#md',{close:''});assert.equal(element('#md').hidden,true);press('#board',{tab:'fav'});assert.equal(cards(),1);
go('#import');assert.ok(!board().includes('data-tab="fav" aria-pressed="true"')&&filled(),'다른 방향에 없는 관심 목록에 갇히지 않는다');

await start('us-trade','#import',path=>path.includes('discovery'));
assert.ok(board().includes('5년 최고 목록 자료를 불러오지 못했습니다')&&board().includes('5년 최고 <b>—</b>'));press('#board',{tab:'main'});assert.equal(cards(),8,'한쪽 자료가 막혀도 다른 쪽은 보인다');
await start('us-trade','#import',path=>path.includes('insight'));assert.ok(element('#insight').innerHTML.includes('관련 종목 자료를 불러오지 못했습니다')&&filled());
await start('us-trade','#import',path=>path.endsWith('status.json'));assert.ok(board().includes('확인하지 못했습니다')&&filled());

await start('eu-trade','#export');
assert.ok(board().includes('<h1>유럽 수출</h1>')&&board().includes('mil EUR')&&filled());press('#board',{tab:'main'});assert.ok(cards()>0&&pairs().includes('data-item'));
go('#import');assert.ok(board().includes('<h1>유럽 수입</h1>')&&cards()>0&&pairs().includes('data-item'));

await start('asean-trade','#export');
assert.ok(board().includes('<h1>동남아 수출</h1>')&&board().includes('mil USD')&&filled()&&pairs().includes('data-item'));press('#board',{tab:'main'});assert.ok(cards()>0);
go('#import');press('#board',{tab:'main'});assert.ok(board().includes('<h1>동남아 수입</h1>')&&cards()>0&&pairs().includes('data-item'));

await start('japan-imports');
assert.ok(board().includes('<h1>일본 수입</h1>')&&board().includes('bil JPY')&&filled()&&pairs().includes('data-item'));press('#board',{tab:'main'});assert.ok(cards()>0);

await start('japan-exports');
assert.ok(board().includes('<h1>일본 수출</h1>')&&board().includes('단위: bil JPY')&&filled());
press('#board',{tab:'main'});assert.equal(cards(),12);press('#board',{more:''});assert.equal(cards(),49);press('#board',{group:'소비재'});assert.ok(cards()<49&&cards()>0);
press('#board',{open:'memory'});assert.ok(element('#mdBox').innerHTML.includes('data-metric="price"')&&plot().includes('bil JPY'));press('#md',{metric:'price'});assert.ok(plot().includes('평균 단가')&&plot().includes('엔/개'));
press('#md',{nation:'106'});for(let i=0;i<100&&plot().includes('불러오는 중');i++)await new Promise(r=>setTimeout(r,10));assert.ok(element('#mdNow').innerHTML.includes('대만')&&plot().includes('<svg'));
console.log('다섯 페이지 실행: 첫 화면 · 방향 · 검색 · 상세 · 관심 · 나라 · 자료 실패 통과');
