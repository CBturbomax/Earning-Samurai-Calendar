import {windowMonths,change,priorYear,rollingGrowth} from '../japan-exports/metrics.mjs?v=20261227b';
const mean3=values=>values.slice(2).map((v,i)=>(values[i]+values[i+1]+v)/3);

/** 최신월이 최근 60개월 안에서 어디쯤인가 — 금액 기준.
    60개월이 하나라도 비면 complete 가 false 다. 빠진 달이 있으면 「5년 신고가」라고 말할 수 없다. */
export function standing(rows,latest){
 const now=rows[latest]?.value??null,yoy=change(now,rows[priorYear(latest)]?.value);
 const values=windowMonths(latest,60).map(m=>rows[m]?.value);
 if(values.some(v=>typeof v!=='number'||!Number.isFinite(v)||v<0)||Math.max(...values)<=0)return {now,yoy,complete:false,record:false,ratio:null,over:null};
 const before=Math.max(...values.slice(0,-1)),averages=mean3(values);
 return {now,yoy,complete:true,record:now>=before,over:change(now,before),ratio:averages.at(-1)/Math.max(...averages)*100};
}

/** 신고가(동률 포함)이거나, 최근 3개월 평균이 5년 내 가장 높은 3개월 평균의 95% 이상일 때만 값을 준다. */
export function highSignal(rows,latest){
 const s=standing(rows,latest);
 return s.complete&&(s.record||s.ratio>=95)?{record:s.record,ratio:s.ratio,growth:rollingGrowth(rows,latest)}:null;
}
