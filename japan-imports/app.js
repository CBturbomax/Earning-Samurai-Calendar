import {mount} from '../trade-shared/board.mjs?v=20261228i';
import {load} from './source.mjs?v=20261228i';
import {mountInsight} from '../trade-shared/insight.mjs?v=20261228i';
mountInsight(document.querySelector('#insight'),{path:'../japan-exports/data/insight.json',market:()=>'ji',words:{ji:'일본 수입'},units:{ji:'bil JPY'}});
mount({flows:{import:'일본 수입'},words:{import:'수입'},flow:()=>'import',load,floor:0,show:16,
 tabs:{record:'5년 최고',near:'최고치 근접',main:'전체 품목'},money:[[1e6,'bil JPY'],[1e3,'mil JPY'],[1,'천 엔']],codeName:'HS',csv:{place:'원산지',unit:'천 엔'},store:'japan-import-favorites'});
