/* ../japan-exports/data/imports.json — japan-exports/scripts/imports.py 가 받는다. */
import {loader} from '../trade-shared/plain.mjs?v=20261228j';
export const load=loader('../japan-exports/data/imports.json',{scope:'나라 이름이 붙은 품목은 그 나라에서 만들어 일본에 들어온 금액, 붙지 않은 품목은 전 세계에서 들어온 금액입니다',
 credit:'일본 재무성 무역통계, 계절조정 없음. 한 달 치가 다음 달 말에 나옵니다',home:'https://www.customs.go.jp/toukei/info/tsdl.htm'});
