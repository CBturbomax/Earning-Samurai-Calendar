import {mountPicks} from './picks.mjs?v=20261228d';
mountPicks(document.querySelector('#picks'),{path:'../japan-exports/data/insight.json',rates:'../data/fx_q.json',input:document.querySelector('#q')});
