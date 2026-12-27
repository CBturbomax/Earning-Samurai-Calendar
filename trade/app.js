import {mountPicks} from './picks.mjs?v=20261227g';
mountPicks(document.querySelector('#picks'),{path:'../japan-exports/data/insight.json',input:document.querySelector('#q')});
