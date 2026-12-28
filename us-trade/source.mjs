/* 미국 수출입 자료 → 화면이 쓰는 품목. 값은 원자료(USD · 계절조정) 그대로 두고 환산은 화면에서만 한다.
   catalog.json + trade.json(주요 품목 · 72개월) + discovery.json(End-use 5자리 전체에서 5년 최고·근접).
   같은 코드라도 수출과 수입은 다른 품목이다 — 언제나 방향과 코드를 같이 본다. */
import {makeItem,combine,companyText,valueRows} from '../trade-shared/items.mjs?v=20261228e';
import {loadJson,loadAll,isSnapshot,isStatus,notices,checkedText} from '../trade-shared/load.mjs?v=20261228e';

export function build({trade=null,catalog=null,discovery=null,companies=null,status=null,hitStatus=null}={}){
 const ready=trade&&catalog,linked=companies||{},values=new Map((trade?.items||[]).map(i=>[i.id,i.values]));
 const mains=!ready?[]:catalog.map(i=>makeItem({id:i.id,name:i.name,flow:i.flow,codes:i.codes,latest:trade.latestMonth,rows:valueRows(values.get(i.id)),
  group:i.group,note:i.scope,companies:companyText(...i.companies.map(c=>c.name+' '+c.ticker)),main:true}));
 const hits=(discovery?.items||[]).map(i=>{
  const own=linked[i.flow+':'+i.code]||linked[i.code]||{},same=mains.find(m=>m.flow===i.flow&&m.codes.includes(i.code));
  return makeItem({id:i.id,name:i.name||own.name,flow:i.flow,codes:[i.code],latest:discovery.latestMonth,rows:valueRows(i.values),companies:own.companies?companyText(own.companies):same?.companies||'',hit:true,original:i.sourceName||i.originalName||''});
 });
 const month=discovery?.latestMonth||trade?.latestMonth||null;
 return {items:combine(mains,hits),countries:[],latest:{export:month,import:month},lost:{hits:!discovery,mains:!ready},
  warnings:notices({mains:ready?trade:null,hits:discovery,status,hitStatus,names:true,companies,tab:'5년 최고 목록'}),rules:rules([status,hitStatus])};
}
const rules=statuses=>`<dl><dt>5년 최고</dt><dd>최근 60개월 가운데 이번 달 금액이 가장 큰 품목</dd>
<dt>최고치 근접</dt><dd>최근 3개월 평균이 5년 안 가장 높았던 3개월 평균의 95% 이상인 품목</dd>
<dt>관련 종목</dt><dd>상관은 품목과 회사 매출(괄호가 있으면 그 사업부)의 분기 증가율이 얼마나 같이 움직였는지입니다. 2022년부터의 전 기간과 2023년 이후를 따로 재서 낮은 쪽을 씁니다. 0.8 이상 높음 · 0.6 이상 보통 · 그 아래 낮음. 주가는 최근 13주 등락이며, 새 통계와 새 실적이 나오면 다시 계산합니다</dd>
<dt>관련 회사</dt><dd>그 품목을 만들거나 파는 대표 회사입니다. 품목 금액이 곧 회사 매출은 아닙니다</dd>
<dt>자료</dt><dd>미국 인구조사국 월별 상품 무역, 계절조정 금액. 세계 전체만 나오고 나라별·수량은 없습니다</dd>
<dt>확인</dt><dd>${[checkedText(statuses),'<a href="https://www.census.gov/foreign-trade/statistics/historical/seas.html" target="_blank" rel="noopener">원자료</a>','<a href="https://www.census.gov/foreign-trade/schedule.html" target="_blank" rel="noopener">발표 일정</a>'].filter(Boolean).join(' · ')}</dd></dl>`;
export async function load(){
 return build(await loadAll({trade:loadJson('data/trade.json',isSnapshot),catalog:loadJson('catalog.json',Array.isArray),discovery:loadJson('data/discovery.json',isSnapshot),
  companies:loadJson('discovery-companies.json'),status:loadJson('data/status.json',isStatus),hitStatus:loadJson('data/discovery-status.json',isStatus)}));
}
