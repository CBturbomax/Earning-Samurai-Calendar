import {mount} from '../trade-shared/board.mjs?v=20261227b';
import {load,country} from './source.mjs?v=20261227b';
import {mountInsight} from '../trade-shared/insight.mjs?v=20261227b';
mountInsight(document.querySelector('#insight'),{path:'data/insight.json',market:()=>'jp',words:{jp:'일본 수출'},units:{jp:'bil JPY'}});
mount({flows:{export:'일본 수출'},words:{export:'수출'},flow:()=>'export',load,country,floor:1e6,show:12,
 tabs:{record:'5년 신고가',near:'신고가 근접',main:'주요 품목'},groups:['반도체·전자','소비재','산업재'],
 money:[[1e6,'bil JPY'],[1e3,'mil JPY'],[1,'천 엔']],codeName:'HS',csv:{place:'상대국',unit:'천 엔'},store:'japan-export-favorites'});
