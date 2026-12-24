/* 「5년 신고가」·「근접」 판정과 그것을 읽어 주는 말. */
import assert from 'node:assert/strict';
import {standing,highSignal} from './highlights.mjs';
import {standText} from './board.mjs';
import {windowMonths} from '../japan-exports/metrics.mjs';

const last='2026-08',months=windowMonths(last,60),flat=()=>Object.fromEntries(months.map(m=>[m,{value:100}]));
const rows=flat();
assert.equal(highSignal(rows,last).record,true,'동률도 신고가다');
rows[last].value=110;assert.equal(highSignal(rows,last).record,true);
rows[last].value=90;assert.equal(highSignal(rows,last).record,false);assert.ok(highSignal(rows,last).ratio>=95,'한 달 쉬어도 3개월 평균이 높으면 근접');
rows['2026-07'].value=0;assert.equal(highSignal(rows,last),null);
delete rows[last];assert.equal(highSignal(rows,last),null);
assert.equal(highSignal({[last]:{value:999}},last),null,'60개월이 다 있어야 견준다');
assert.equal(highSignal(Object.fromEntries(months.map(m=>[m,{value:0}])),last),null,'내내 0 인 품목은 신고가가 아니다');
const outside=flat();outside['2020-01']={value:999999};assert.equal(highSignal(outside,last).record,true,'5년보다 앞선 달은 보지 않는다');
outside['2026-07'].value=NaN;assert.equal(highSignal(outside,last),null);

// 빠진 달이 있으면 말하지 않는다 — 금액과 전년비만 돌려준다.
const hole=flat();delete hole['2024-01'];
const gap=standing(hole,last);assert.deepEqual([gap.now,gap.yoy,gap.complete,gap.record,gap.ratio,gap.over],[100,0,false,false,null,null]);
assert.equal(standText(gap),'');

// 카드 둘째 줄의 말
const said=value=>{const r=flat();r[last].value=value;return standText(standing(r,last)).replace(/<[^>]+>/g,'')};
assert.equal(said(125),'직전 최고 대비 +25%');
assert.equal(said(100.3),'직전 최고와 비슷','+0% 라고 쓰지 않는다');
assert.equal(said(97.9),'최고치의 97%','내려 적는다 — 최고가 아닌데 100% 라고 하지 않는다');
assert.equal(said(99.99),'최고치의 99%');
console.log('신고가·근접 판정과 문구: 통과');
