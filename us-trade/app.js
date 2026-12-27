import {mount} from '../trade-shared/board.mjs?v=20261227b';
import {load} from './source.mjs?v=20261227b';
import {mountInsight} from '../trade-shared/insight.mjs?v=20261227b';
mountInsight(document.querySelector('#insight'),{path:'../japan-exports/data/insight.json',market:()=>location.hash==='#export'?'ex':'im',words:{ex:'미국 수출',im:'미국 수입'},units:{ex:'mil USD',im:'mil USD'}});
mount({flows:{export:'미국 수출',import:'미국 수입'},words:{export:'수출',import:'수입'},flow:()=>location.hash==='#export'?'export':'import',load,floor:0,show:16,
 tabs:{record:'5년 최고',near:'최고치 근접',main:'주요 품목'},money:[[1e6,'mil USD'],[1e3,'천 달러'],[1,'달러']],codeName:'분류코드',csv:{place:'상대국',unit:'USD, 계절조정'},store:'us-trade-favorites'});
