import {mount} from '../trade-shared/board.mjs?v=20261228i';
import {load} from './source.mjs?v=20261228i';
import {mountInsight} from '../trade-shared/insight.mjs?v=20261228i';
mountInsight(document.querySelector('#insight'),{path:'../japan-exports/data/insight.json',market:()=>location.hash==='#import'?'ei':'ee',words:{ee:'유럽 수출',ei:'유럽 수입'},units:{ee:'mil EUR',ei:'mil EUR'}});
mount({flows:{export:'유럽 수출',import:'유럽 수입'},words:{export:'수출',import:'수입'},flow:()=>location.hash==='#import'?'import':'export',load,floor:0,show:16,
 tabs:{record:'5년 최고',near:'최고치 근접',main:'전체 품목'},money:[[1e6,'mil EUR'],[1e3,'천 유로'],[1,'유로']],codeName:'HS',csv:{place:'상대국',unit:'EUR'},store:'eu-trade-favorites'});
