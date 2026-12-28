/* ../japan-exports/data/eu.json — japan-exports/scripts/europe.py 가 받는다. */
import {loader} from '../trade-shared/plain.mjs?v=20261228a';
export const load=loader('../japan-exports/data/eu.json',{scope:'나라 이름이 붙은 수출은 그 나라가 전 세계로 내보낸 금액, 수입은 유럽연합 27개국이 그 나라에서 만든 물건을 들여온 금액입니다',
 credit:'유럽 통계청(Eurostat) 월별 상품 무역, 계절조정 없음. 한 달 치가 약 45일 뒤에 나오고 나라마다 며칠 차이가 있습니다',home:'https://ec.europa.eu/eurostat/web/international-trade-in-goods/database'});
