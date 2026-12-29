// 브라우저가 배치·색칠에 쓰는 시간.  node trace.mjs <주소> <결과> 변형/사이트:경로 ...
import {createRequire} from 'module';import {S} from './sites.mjs';
const {chromium}=createRequire(import.meta.url)('playwright');const [,,base,out,...jobs]=process.argv;
const b=await chromium.launch({channel:'chrome',args:['--ignore-certificate-errors']});
async function tr(pg,fn){const c=await b.newBrowserCDPSession();const ev=[];c.on('Tracing.dataCollected',e=>ev.push(...e.value));const done=new Promise(r=>c.once('Tracing.tracingComplete',r));
 await c.send('Tracing.start',{categories:'devtools.timeline,disabled-by-default-devtools.timeline,blink.user_timing,loading',options:'sampling-frequency=1000'});await fn();await c.send('Tracing.end');await done;await c.detach();
 const ns=ev.filter(e=>e.ph==='X'&&e.dur>0);const t0=Math.min(...ns.map(e=>e.ts));const agg={};for(const e of ns){const a=agg[e.name]??=[0,0];a[0]+=e.dur/1000;a[1]++;}
 console.log('# 합계 '+Object.entries(agg).sort((a,b)=>b[1][0]-a[1][0]).slice(0,22).map(([k,v])=>`${k} ${Math.round(v[0])}ms/${v[1]}`).join(' · '));
 for(const e of ns.filter(e=>['Layout','UpdateLayoutTree','Paint','PrePaint','Layerize','Commit','FunctionCall','EvaluateScript','ParseHTML','TimerFire','FireAnimationFrame','HitTest','IntersectionObserverController::computeIntersections'].includes(e.name)&&e.dur>25000).sort((a,b)=>a.ts-b.ts).slice(0,60)){const a=e.args||{},bd=a.beginData||a.data||{};
  console.log(`# @${Math.round((e.ts-t0)/1000)} ${e.name} ${Math.round(e.dur/1000)}ms`+(e.name==='Layout'?` 바뀐칸${bd.dirtyObjects}/${bd.totalObjects}`:e.name==='UpdateLayoutTree'?` 칸${a.elementCount}`:'')+(bd.functionName?' '+bd.functionName+':'+bd.lineNumber:'')+(bd.stackTrace?' ← '+bd.stackTrace.slice(0,3).map(x=>x.functionName+':'+x.lineNumber).join(' ← '):''));}}
for(const j of jobs){const i=j.indexOf(':'),vs=j.slice(0,i),url=j.slice(i+1),s=S[vs.split('/')[1]];
 const ctx=await b.newContext({viewport:{width:390,height:844},deviceScaleFactor:3,isMobile:true,hasTouch:true,ignoreHTTPSErrors:true,locale:'ko-KR',timezoneId:'Asia/Seoul'});await ctx.route(/railway\.app/,r=>r.abort());
 const pg=await ctx.newPage();await pg.addInitScript(()=>Object.defineProperty(navigator,'webdriver',{get:()=>false}));const c=await ctx.newCDPSession(pg);await c.send('Network.enable');await c.send('Network.emulateNetworkConditions',{offline:false,latency:80,downloadThroughput:2.5e6,uploadThroughput:1.25e6});await c.send('Emulation.setCPUThrottlingRate',{rate:4});
 console.log('==== '+vs+' 열기');await tr(pg,async()=>{await pg.goto(base+url,{waitUntil:'commit'});await pg.waitForTimeout(6000);});
 if(s.act){console.log('==== '+vs+' 누르기');await tr(pg,async()=>{await pg.evaluate(g=>eval('('+g+')()'),s.act.go.toString());await pg.waitForTimeout(4000);});}
 await ctx.close();}
await b.close();
