/* 품목 목록(catalog.json) + 월별 금액 하나로 된 자료 → 화면이 쓰는 품목. 유럽 수출입 · 일본 수입이 함께 쓴다.
   값은 원자료 그대로 두고 환산은 화면에서만 한다. 품목마다 최신 달이 다를 수 있어 품목이 가진 마지막 달로 읽는다. */
import {makeItem,companyText,valueRows} from './items.mjs?v=20261228j';
import {loadJson,loadAll,isSnapshot,isStatus,notices,checkedText} from './load.mjs?v=20261228j';

export function build({trade=null,catalog=null,status=null},{scope,credit,home}){
 const ready=trade&&catalog,values=new Map((trade?.items||[]).map(i=>[i.id,i.values]));
 const items=!ready?[]:catalog.filter(i=>values.has(i.id)).map(i=>makeItem({id:i.id,name:i.name,flow:i.flow||'import',codes:i.codes,latest:Object.keys(values.get(i.id)).sort().at(-1),rows:valueRows(values.get(i.id)),
  group:i.group,note:i.scope,companies:companyText(...i.companies),main:true,hit:true}));
 const latest=flow=>items.filter(i=>i.flow===flow).map(i=>i.latest).sort().at(-1)||null;
 return {items,countries:[],latest:{export:latest('export'),import:latest('import')},lost:{hits:!ready,mains:!ready},
  warnings:notices({mains:ready?trade:null,hits:ready?trade:{latestMonth:null},status,hitStatus:status,names:true,companies:true,tab:'5년 최고 목록'}),rules:rules([status],{scope,credit,home})};
}
const rules=(statuses,{scope,credit,home})=>`<dl><dt>5년 최고</dt><dd>최근 60개월 가운데 이번 달 금액이 가장 큰 품목</dd>
<dt>최고치 근접</dt><dd>최근 3개월 평균이 5년 안 가장 높았던 3개월 평균의 95% 이상인 품목</dd>
<dt>관련 종목</dt><dd>상관관계는 품목과 회사 매출(괄호가 있으면 그 사업부)의 분기 증가율이 얼마나 같이 움직였는지입니다. 2022년부터의 전 기간과 2023년 이후를 따로 재서 낮은 쪽을 씁니다. 1에 가까울수록 같이 움직입니다. 차트의 수출입과 매출은 그 분기 평균 환율로 바꾼 mil USD, YoY는 원래 통화 기준입니다. 주가는 최근 13주 등락이며, 새 통계와 새 실적이 나오면 다시 계산합니다</dd>
<dt>관련 회사</dt><dd>그 품목을 만들거나 파는 대표 회사입니다. 품목 금액이 곧 회사 매출은 아닙니다</dd>
<dt>범위</dt><dd>${scope}</dd>
<dt>자료</dt><dd>${credit}</dd>
<dt>확인</dt><dd>${[checkedText(statuses),`<a href="${home}" target="_blank" rel="noopener">원자료</a>`].filter(Boolean).join(' · ')}</dd></dl>`;
/** data = 월별 금액 파일(뒤에 -status 를 붙인 것이 확인 상태), catalog.json 은 그 페이지 폴더의 것. */
export const loader=(data,words)=>async()=>build(await loadAll({trade:loadJson(data,isSnapshot),catalog:loadJson('catalog.json',Array.isArray),status:loadJson(data.replace('.json','-status.json'),isStatus)}),words);
