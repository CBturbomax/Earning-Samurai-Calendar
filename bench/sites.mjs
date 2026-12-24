/* ready: 첫 화면에 볼 것이 떴나 · full: 다 채워졌나 · act: 회사 누르기 */
export const S={
 earn:{ready:()=>document.querySelectorAll('#cal .chip').length>5,full:()=>typeof D_FULL!=='undefined'&&D_FULL,
  act:{q:'NVDA',go:()=>openHit(fqSearch('NVDA')[0]),done:()=>!!document.querySelector('#mdFin svg')}},
 tw:{ready:()=>document.querySelectorAll('.cbox svg').length>3,full:()=>document.readyState==='complete',
  act:{go:()=>document.querySelector('.cbox[data-code]').click(),done:()=>!document.querySelector('#mdBack').hidden&&!!document.querySelector('#mdBig svg')}},
 beauty:{ready:()=>document.querySelectorAll('.card svg path').length>3,full:()=>document.readyState==='complete'},
 tech:{ready:()=>[...document.querySelectorAll('svg')].some(e=>e.clientWidth>200&&e.querySelector('path,polyline,rect')),full:()=>document.readyState==='complete'},
 hub:{ready:()=>[...document.images].filter(i=>i.complete&&i.naturalWidth>100).length>0,full:()=>document.readyState==='complete'},
 exps:{ready:()=>[...document.querySelectorAll('svg')].some(e=>e.clientWidth>200&&e.querySelector('rect')),full:()=>document.readyState==='complete'},
 screen:{ready:()=>document.querySelectorAll('#watch .wr').length>0,full:()=>document.readyState==='complete'},
};
S.tw2=S.tw;
