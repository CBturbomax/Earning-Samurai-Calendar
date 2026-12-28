import {mount} from '../trade-shared/board.mjs?v=20261228e';
import {load} from './source.mjs?v=20261228e';
import {mountInsight} from '../trade-shared/insight.mjs?v=20261228e';
mountInsight(document.querySelector('#insight'),{path:'../japan-exports/data/insight.json',market:()=>location.hash==='#import'?'si':'sx',words:{sx:'동남아 수출',si:'동남아 수입'},units:{sx:'mil USD',si:'mil USD'}});
mount({flows:{export:'동남아 수출',import:'동남아 수입'},words:{export:'수출',import:'수입'},flow:()=>location.hash==='#import'?'import':'export',load,floor:0,show:16,
 tabs:{record:'5년 최고',near:'최고치 근접',main:'전체 품목'},money:[[1e6,'mil USD'],[1e3,'천 달러'],[1,'달러']],codeName:'HS',csv:{place:'신고국',unit:'USD'},store:'asean-trade-favorites'});
