/* 일본 수출 자료 → 화면이 쓰는 품목. 값은 원자료(천 엔) 그대로 두고 환산은 화면에서만 한다.
   main.json(주요 품목 · 82개월 · 수량 · 나라 비중) + discovery.json(HS4·HS6 전체에서 신고가·근접)
   이름은 hs-ko.json(한글) → discovery-companies.json → 영문 원이름 순.
   관련 회사는 확인한 것만 잇는다 — HS6 에 상위 HS4 의 회사를 물려주지 않는다. */
import {makeItem,combine,companyText,toRows,valueRows} from '../trade-shared/items.mjs?v=20261228d';
import {loadJson,loadAll,isSnapshot,isStatus,notices,checkedText} from '../trade-shared/load.mjs?v=20261228d';
import {esc} from '../trade-shared/chart.mjs?v=20261228d';
import {themes} from './themes.mjs?v=20261228d';

const parentCode=code=>code?.length===6?code.slice(0,4):null;
export function build({main=null,discovery=null,names=null,companies=null,status=null,hitStatus=null}={}){
 const ko=names||{},linked=companies||{};
 const mains=(main?.items||[]).map(i=>{
  const code=i.hs.length===1?i.hs[0]:null;
  return makeItem({id:i.id,name:ko[code]||i.name,flow:'export',codes:i.hs,latest:main.latestMonth,rows:toRows(main.months,i.value,i.quantity,i.unit),
   parent:parentCode(code),group:i.group,note:i.note,companies:companyText(themes[i.id]?.companies),main:true,unit:i.unit||null,share:i.share});
 });
 const hits=(discovery?.items||[]).map(i=>{
  const own=linked[i.code]||{},inside=mains.filter(m=>m.codes.some(c=>c.startsWith(i.code))).map(m=>m.companies);
  return makeItem({id:i.id,name:ko[i.code]||own.name||i.name,flow:'export',codes:[i.code],latest:discovery.latestMonth,rows:valueRows(i.values),
   parent:parentCode(i.code),companies:own.companies?companyText(own.companies):companyText(...inside),hit:true,original:i.name});
 });
 return {items:combine(mains,hits),countries:main?.countries||[],latest:{export:discovery?.latestMonth||main?.latestMonth||null},lost:{hits:!discovery,mains:!main},
  warnings:notices({mains:main,hits:discovery,status,hitStatus,names,companies,tab:'신고가 목록'}),rules:rules(main,[status,hitStatus])};
}
const link=(url,text)=>/^https:\/\//.test(url||'')?`<a href="${esc(url)}" target="_blank" rel="noopener">${esc(text)}</a>`:'';
function rules(main,statuses){
 const files=main?.sources||[];
 return `<dl><dt>5년 신고가</dt><dd>최근 60개월 가운데 이번 달 금액이 가장 큰 품목</dd>
<dt>신고가 근접</dt><dd>최근 3개월 평균이 5년 안 가장 높았던 3개월 평균의 95% 이상인 품목</dd>
<dt>목록 크기</dt><dd>한 달 1 bil JPY 이상만 싣습니다. 더 작은 신고가 품목은 검색으로 찾습니다</dd>
<dt>세부 품목</dt><dd>상위 품목이 같은 목록에 있으면 그 안에 묶습니다. 둘을 더하면 겹칩니다</dd>
<dt>평균 단가</dt><dd>금액 ÷ 수량. 제품 구성과 환율에 따라서도 바뀝니다</dd>
<dt>관련 종목</dt><dd>상관은 품목과 회사 매출(괄호가 있으면 그 사업부)의 분기 증가율이 얼마나 같이 움직였는지입니다. 2022년부터의 전 기간과 2023년 이후를 따로 재서 낮은 쪽을 씁니다. 0.8 이상 높음 · 0.6 이상 보통 · 그 아래 낮음. 주가는 최근 13주 등락이며, 새 통계와 새 실적이 나오면 다시 계산합니다</dd>
<dt>관련 회사</dt><dd>그 품목을 만드는 대표 회사입니다. 품목 수출이 곧 회사 매출은 아닙니다</dd>
<dt>자료</dt><dd>일본 재무성 무역통계, 수출 신고 금액. 해외 공장에서 만든 물량은 빠지고, 품목 분류(HS)가 바뀌면 앞뒤 범위가 다를 수 있습니다</dd>
<dt>확인</dt><dd>${[checkedText(statuses),link(main?.sourceHome,'무역통계'),link(main?.calendar,'발표 일정')].filter(Boolean).join(' · ')}</dd></dl>
${files.length?`<details><summary>받은 원자료 ${files.length}개</summary><p>${files.map(f=>link(f.url,f.label)).filter(Boolean).join('<br>')}</p></details>`:''}`;
}
export async function load(){
 return build(await loadAll({main:loadJson('data/main.json',isSnapshot),discovery:loadJson('data/discovery.json',isSnapshot),names:loadJson('hs-ko.json'),
  companies:loadJson('discovery-companies.json'),status:loadJson('data/status.json',isStatus),hitStatus:loadJson('data/discovery-status.json',isStatus)}));
}
/** 고른 나라 한 곳의 품목별 시계열. 품목이 없으면 그 나라로 나간 적이 없는 것이다. */
export async function country(code,data){
 const main=data.items.filter(i=>i.main),d=await loadJson(`data/country/${encodeURIComponent(code)}.json`,x=>Array.isArray(x?.months)&&x.items&&x.latestMonth===main[0]?.latest);
 return Object.fromEntries(main.filter(i=>d.items[i.id]).map(i=>[i.id,toRows(d.months,d.items[i.id].value,d.items[i.id].quantity,i.unit)]));
}
