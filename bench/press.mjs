// 회사 누르기 시간.  node press.mjs <주소> <결과> 변형/earn:/경로/ ...   실제로 누르고(칩·검색), 서버 답(주가·가이던스)은 진짜 것을 한 번 받아 0.25초 뒤에 준다
import {createRequire} from 'module';import fs from 'fs';
const pw=createRequire(import.meta.url)('playwright'),WK=process.env.ENG==='webkit';const [,,base,out,...jobs]=process.argv,N=+(process.env.N||3);
const P={폰:{vp:{width:390,height:844},dsf:3,mobile:true,cpu:4,down:20,lat:80},PC:{vp:{width:1440,height:900},dsf:1,mobile:false,cpu:1,down:50,lat:40}};
const CO=(process.env.CO||'NVDA,7203,00700,META,6758,005930,TSM,RDDT').split(',');
const med=a=>{a=a.filter(x=>x!=null&&isFinite(x)).sort((x,y)=>x-y);return a.length?a[Math.floor(a.length/2)]:null},z=x=>x==null?'-':(x/1000).toFixed(2);
const RT=new Map();async function rt(u){if(!RT.has(u))RT.set(u,fetch(u,{signal:AbortSignal.timeout(20000)}).then(r=>r.text()).catch(()=>'{}'));return RT.get(u)}
const b=WK?await pw.webkit.launch():await pw.chromium.launch({channel:'chrome',args:['--ignore-certificate-errors']}),R={};
const init=()=>{Object.defineProperty(navigator,'webdriver',{get:()=>false});window.__p=null;window.__ev=[];
 try{new PerformanceObserver(l=>{for(const e of l.getEntries())__ev.push([e.startTime,e.duration,e.name])}).observe({type:'event',durationThreshold:16,buffered:true})}catch(e){}
 try{new PerformanceObserver(l=>{for(const e of l.getEntries())if(__p&&e.startTime+e.duration>__p.t0)__p.lt.push([Math.max(e.startTime,__p.t0),e.startTime+e.duration])}).observe({type:'longtask'})}catch(e){}
 // 누른 순간부터 「차트가 보이는 첫 화면」 과 「다 그려짐」
 window.__arm=k=>{window.__p={k,t0:0,lt:[],vis:null,big:null,all:null};const on=e=>{if(__p.t0)return;__p.t0=e.timeStamp;tick()};__p.on=on;for(const t of (k==='mouse'?['mousedown']:['click']))addEventListener(t,on,{capture:true,once:true});
  const vh=()=>visualViewport.height;
  const see=()=>{const m=document.getElementById('mdBack');if(!m||m.hidden)return 0;const s=[...document.querySelectorAll('#mdFin svg')].find(s=>s.querySelector('text')&&s.getBoundingClientRect().height>60);if(!s)return 0;if(document.body.classList.contains('ph')&&!s.querySelector('text[data-ph]'))return 0;return 1};
  const n=()=>document.querySelectorAll('#mdFin svg text').length;let last=0,same=0;
  const tick=()=>{requestAnimationFrame(()=>{const v=__p.vis==null&&see(),c=document.getElementById('mdBack').hidden?0:n(),pend=typeof MDP!=='undefined'&&MDP&&MDP.it?1:0;const ch=new MessageChannel();ch.port1.onmessage=()=>{const t=performance.now()-__p.t0;if(v)__p.vis=t;if(__p.vis!=null){if(c!==last||pend){last=c;__p.all=t}}if(t<14000)tick()};ch.port2.postMessage(0)})}}};
for(const [pn,p] of Object.entries(P))if(!process.env.PROF||process.env.PROF===pn)for(const j of jobs){const i=j.indexOf(':'),vs=j.slice(0,i),url=j.slice(i+1),S={};const put=(k,o)=>{(S[k]=S[k]||[]).push(o)};
 for(let r=0;r<N;r++){const ctx=await b.newContext({viewport:p.vp,deviceScaleFactor:p.dsf,isMobile:p.mobile,hasTouch:p.mobile,ignoreHTTPSErrors:true,locale:'ko-KR',timezoneId:'Asia/Seoul'});
  if(!/^https/.test(url))await ctx.route(/railway\.app/,async q=>{const u=q.request().url();if(!/\/api\/(co|px)\?/.test(u))return q.abort();const t=await rt(u);await new Promise(r=>setTimeout(r,250));q.fulfill({status:200,contentType:'application/json',headers:{'access-control-allow-origin':'*'},body:t}).catch(()=>{})});
  const pg=await ctx.newPage();const errs=[];pg.on('pageerror',e=>errs.push(String(e).slice(0,160)));await pg.addInitScript(init);if(!WK){const c=await ctx.newCDPSession(pg);await c.send('Network.enable');
  await c.send('Network.emulateNetworkConditions',{offline:false,latency:p.lat,downloadThroughput:p.down*125000,uploadThroughput:p.down*62500});await c.send('Emulation.setCPUThrottlingRate',{rate:p.cpu});}
  const take=async(name,wait=4300)=>{await pg.waitForTimeout(wait);const x=await pg.evaluate(()=>{const q=__p,e=__ev.filter(e=>Math.abs(e[0]-q.t0)<2).map(e=>e[1]);return {vis:q.vis,all:q.all,ev:e.length?Math.max(...e):null,lt:q.lt.filter(x=>x[0]-q.t0<4000).reduce((a,x)=>a+x[1]-x[0],0),end:q.lt.length?Math.max(...q.lt.filter(x=>x[0]-q.t0<4000).map(x=>x[1]))-q.t0:0}});put(name,x);};
  const close=()=>pg.evaluate(()=>{closeModal();});
  // ① 열자마자 — 달력이 보이면 바로
  const T0=Date.now();await pg.goto(/^https/.test(url)?url:base+url,{waitUntil:'commit',timeout:90000});await pg.waitForFunction(()=>document.querySelectorAll('#cal .chip').length>0,null,{timeout:90000,polling:30});
  pg.evaluate(async()=>{while(!(typeof D_FULL!=='undefined'&&D_FULL))await new Promise(r=>setTimeout(r,20));return performance.now()}).then(t=>put('처음 열기',{vis:t,all:t})).catch(()=>{});const chip=async n=>{const el=pg.locator('#cal .chip').nth(n%await pg.locator('#cal .chip').count());await pg.evaluate(()=>__arm('click'));WK?await el.evaluate(e=>e.click()):p.mobile?await el.tap({force:true}):await el.click({force:true})};
  console.log('자리 판',pn,vs,await pg.evaluate(()=>(typeof LZ!=='undefined'&&LZ?'가벼운 판':'통짜')+' '+(typeof mdPut==='function'?'새 누르기':'옛 누르기')));{const t=Date.now();}await chip(3);await take('열자마자 칩',9000);if(r===0)console.log('자리 칩',await pg.evaluate(()=>document.querySelectorAll('#cal .chip').length+' '+[...document.querySelectorAll('#cal .chip')].slice(0,12).map(e=>e.dataset.key).join()));await close();
  await pg.waitForTimeout(3500);
  for(const n of [1,6,9]){await chip(n);await take('칩');await close();await pg.waitForTimeout(300);}
  // ② 검색해서
  for(const q of CO){if(p.mobile){if(WK)await pg.evaluate(()=>phOpenFind());else await pg.locator('#phFab').tap({force:true});await pg.fill('#phq',q,{force:true});await pg.waitForTimeout(500);await pg.evaluate(()=>__arm('click'));WK?await pg.evaluate(()=>document.querySelector('#phRes .fqi').click()):await pg.locator('#phRes .fqi').first().tap({force:true})}
   else{await pg.fill('#fq',q);await pg.waitForTimeout(500);await pg.evaluate(()=>__arm('mouse'));await pg.locator('.fqlist .fqi, #fqList .fqi').first().click()}
   await take('검색');if(r===0){const g=await pg.evaluate(()=>{const m=document.querySelector('#mdBack .md').getBoundingClientRect(),z=+getComputedStyle(document.querySelector('#mdBack .md')).zoom||1;return document.getElementById('mdTitle').textContent.slice(0,14)+' 창높이 '+Math.round(m.height)+' | '+[...document.getElementById('mdFin').children].map(e=>{const b=e.getBoundingClientRect();return (e.className||e.tagName).toString().slice(0,9)+' '+Math.round(b.top-m.top)+'+'+Math.round(b.height)}).join(' · ')});console.log('자리',pn,vs,g)}
   await close();await pg.waitForTimeout(300);}
  if(errs.length)console.log('오류',pn,vs,[...new Set(errs)].slice(0,3).join('|'));await ctx.close();}
 R[pn+' '+vs]=S;for(const k in S)console.log(`누름 ${pn} ${vs} ${k}: 차트보임 ${z(med(S[k].map(x=>x.vis)))} (화면반응 ${z(med(S[k].map(x=>x.ev)))}) 다그림 ${z(med(S[k].map(x=>x.all)))} 멈춘시간합 ${z(med(S[k].map(x=>x.lt)))} 끝 ${z(med(S[k].map(x=>x.end)))} | ${S[k].map(x=>z(x.vis)).join(' ')}`);}
fs.writeFileSync(out,JSON.stringify(R));await b.close();
