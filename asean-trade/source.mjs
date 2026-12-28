/* data/asean.json — scripts/comtrade.py 가 받는다. */
import {loader} from '../trade-shared/plain.mjs?v=20261228j';
export const load=loader('data/asean.json',{scope:'말레이시아·태국·인도네시아·필리핀이 전 세계로 내보내거나 전 세계에서 들여온 금액입니다. 베트남과 싱가포르는 이 통계에 최신 달을 내지 않아 빠져 있습니다',
 credit:'UN Comtrade(각 나라 세관 신고, 계절조정 없음). 말레이시아·인도네시아는 약 40일, 필리핀은 약 75일 뒤에 나오고 태국은 몇 달 늦습니다',home:'https://comtradeplus.un.org/'});
