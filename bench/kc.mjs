// 키차트사무라이 재기.  node kc.mjs <주소> <변형...>   처음 열기 · 회사 누르기 · 뒤로 · 다시 열기 · 회사 주소로 바로
import {createRequire} from 'module';import fs from 'fs';
const {chromium}=createRequire(import.meta.url)('playwright');const [,,base,...vs]=process.argv,N=+(process.env.N||3);
const P={폰:{vp:{width:390,height:844},dsf:3,mobile:true,cpu:4,down:20,lat:80},PC:{vp:{width:1440,height:900},dsf:1,mobile:false,cpu:1,down:50,lat:40}};
const CO=(process.env.CO||'us-NET,us-ROIV,jp-3563,jp-7974,us-TWST,hk-01768').split(',');
const med=a=>{a=a.filter(x=>x!=null&&isFinite(x)).sort((x,y)=>x-y);return a.length?a[Math.floor(a.length/2)]:null},z=x=>x==null?'-':(x/1000).toFixed(2);
const RT=new Map(),rt=u=>{if(!RT.has(u))RT.set(u,fetch(u,{signal:AbortSignal.timeout(20000)}).then(r=>r.text()).catch(()=>'{}'));return RT.get(u)};
const b=await chromium.launch({channel:'chrome',args:['--ignore-certificate-errors']}),R={};
const init=()=>{Object.defineProperty(navigator,'webdriver',{get:()=>false});window.__lt=[];new PerformanceObserver(l=>{for(const e of l.getEntries())__lt.push([e.startTime,e.startTime+e.duration])}).observe({type:'longtask',buffered:true});
 const paint=f=>requestAnimationFrame(()=>{const ch=new MessageChannel();ch.port1.onmessage=()=>f(performance.now());ch.port2.postMessage(0)});window.__open={};
 const t=()=>{const m=document.getElementById('m');if(m&&!__open.vis&&(m.querySelector('.hm .cd')||m.querySelector('h1')))paint(x=>__open.vis=__open.vis||x);if(!__open.vis)setTimeout(t,8)};t();
 // 누른 순간부터: vis 새 화면이 보임, px 주가 차트가 보임, all 더 안 바뀜
 window.__arm=want=>{const p=window.__p={want,t0:0,vis:null,px:null,all:null,ch:null};addEventListener('click',e=>{p.t0=e.timeStamp;tick()},{capture:true,once:true});let last='';
  const is=()=>want=='list'?!!document.querySelector('.hm .cd'):location.hash.slice(1)==want&&!!document.querySelector('#m h1')&&!!document.querySelector('#m .co')&&document.querySelector('#m .co').textContent.includes(want.slice(3));
  const chart=()=>[...document.querySelectorAll('#m section svg')].some(s=>s.getBoundingClientRect().height>60);
  const tick=()=>paint(()=>{const t=performance.now()-p.t0,v=is();if(v&&p.vis==null)p.vis=t;if(v&&p.ch==null&&(want=='list'||chart()))p.ch=t;if(v&&p.px==null&&document.querySelector('#ipx svg'))p.px=t;const k=document.querySelectorAll('#m *').length+'';if(v&&k!=last){last=k;p.all=t}if(t<9000&&window.__p==p)tick()})}};
for(const [pn,p] of Object.entries(P))if(!process.env.PN||process.env.PN==pn)for(const v of vs){const S={},put=(k,o)=>(S[k]=S[k]||[]).push(o);const errs=new Set();
 for(let n=0;n<N;n++){const ctx=await b.newContext({viewport:p.vp,deviceScaleFactor:p.dsf,isMobile:p.mobile,hasTouch:p.mobile,ignoreHTTPSErrors:true,locale:'ko-KR',timezoneId:'Asia/Seoul'});
  await ctx.addInitScript(b=>{const F=window.fetch.bind(window);window.fetch=(u,o)=>/railway\.app/.test(u)?new Promise(r=>setTimeout(r,250)).then(()=>F(String(u).replace(/^https:\/\/[^/]+/,b),{signal:o&&o.signal})):F(u,o)},base);
  const open=async h=>{const pg=await ctx.newPage();pg.on('pageerror',e=>errs.add(String(e).slice(0,160)));await pg.addInitScript(init);const c=await ctx.newCDPSession(pg);await c.send('Network.enable');await c.send('Performance.enable');let bytes=0;pg.__b=()=>bytes;c.on('Network.loadingFinished',e=>bytes+=e.encodedDataLength);
   await c.send('Network.emulateNetworkConditions',{offline:false,latency:p.lat,downloadThroughput:p.down*125000,uploadThroughput:p.down*62500});await c.send('Emulation.setCPUThrottlingRate',{rate:p.cpu});pg.__c=c;
   await pg.goto((/^https/.test(v)?v:base+'/'+v+'/keychart-samurai/')+h,{waitUntil:'commit',timeout:90000});await pg.waitForFunction(()=>window.__open&&__open.vis,null,{timeout:90000,polling:30});return pg};
  const info=async(pg,k)=>{const M0=Object.fromEntries((await pg.__c.send('Performance.getMetrics')).metrics.map(x=>[x.name,x.value]));if(!info[k]){info[k]=1;console.log('셈',k,'글 '+M0.ScriptDuration.toFixed(2)+' 자리 '+M0.LayoutDuration.toFixed(2)+' 꾸밈 '+M0.RecalcStyleDuration.toFixed(2)+' 모두 '+M0.TaskDuration.toFixed(2)+' 번 '+M0.LayoutCount)}const o=await pg.evaluate(()=>({vis:__open.vis,fcp:performance.getEntriesByName('first-contentful-paint')[0]?.startTime}));o.kb0=Math.round(pg.__b()/1024);await pg.waitForTimeout(+(process.env.W0||3500));o.kb=Math.round(pg.__b()/1024);const m=Object.fromEntries((await pg.__c.send('Performance.getMetrics')).metrics.map(x=>[x.name,x.value]));o.heap=Math.round(m.JSHeapUsedSize/1e6);put(k,o)};
  const act=async(pg,name,want,f,w=2200)=>{await pg.evaluate(w=>__arm(w),want);await f();await pg.waitForTimeout(w);const x=await pg.evaluate(()=>({...__p,lt:__lt.filter(e=>e[1]>__p.t0).reduce((a,e)=>a+e[1]-e[0],0)}));put(name,x)};
  const tap=async(pg,sel)=>{const el=pg.locator(sel).first();await el.scrollIntoViewIfNeeded();p.mobile?await el.tap():await el.click()};
  let pg=await open('');await info(pg,'처음 열기');
  for(const k of CO){if(!await pg.locator(`.hm a[href="#${k}"]`).count()){await pg.locator('.tb button').nth(2).click();await pg.waitForTimeout(500)}
   await act(pg,'누르기 '+k,k,()=>tap(pg,`.hm a[href="#${k}"]`));if(k==CO[0]&&n==0)console.log('화면',pn,v,await pg.evaluate(()=>document.querySelectorAll('#m svg').length+'그림 '+document.querySelectorAll('#m *').length+'칸 높이'+document.documentElement.scrollHeight));
   await act(pg,'뒤로','list',()=>tap(pg,'.nav a'),900);}
  await pg.close();pg=await open('');await info(pg,'다시 열기');const k0=CO[0];await act(pg,'다시 열고 '+k0,k0,()=>tap(pg,`.hm a[href="#${k0}"]`));
  const nx=await pg.evaluate(()=>document.querySelectorAll('.nav span a')[1].getAttribute('href').slice(1));await act(pg,'다음 회사',nx,()=>tap(pg,'.nav span a:nth-child(2)'));await pg.close();
  await ctx.clearCookies();pg=await open('');await act(pg,'열자마자 us-ROIV','us-ROIV',()=>tap(pg,'.hm a[href="#us-ROIV"]'));await pg.close();
  pg=await open('#'+k0);await info(pg,'주소로 '+k0);await pg.close();await ctx.close();}
 R[pn+' '+v]=S;for(const k in S){const m=f=>med(S[k].map(x=>x[f]));console.log(`잼 ${pn} ${v} ${k}: `+(k.includes('열기')||k.startsWith('주소로')?`보임 ${z(m('vis'))} 첫그림 ${z(m('fcp'))} | 그때까지 ${m('kb0')}KB 모두 ${m('kb')}KB 힙 ${m('heap')}MB`:`보임 ${z(m('vis'))} 차트 ${z(m('ch'))} 주가 ${z(m('px'))} 다그림 ${z(m('all'))} 멈춘시간 ${z(m('lt'))}`)+' | '+S[k].map(x=>z(x.vis)).join(' '))}
 const all=Object.keys(S).filter(k=>/^누르기/.test(k)).flatMap(k=>S[k].map(x=>x.vis));console.log(`★ ${pn} ${v} 누르기 가운데 ${z(med(all))} 가장 느림 ${z(Math.max(...all))} 오류 ${[...errs].join('|')||'없음'}`)}
fs.mkdirSync('/tmp/out',{recursive:true});fs.writeFileSync('/tmp/out/kc.json',JSON.stringify(R));await b.close();
