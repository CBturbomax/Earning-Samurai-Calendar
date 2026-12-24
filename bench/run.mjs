// node run.mjs <주소 앞부분> <결과.json> 변형/사이트:경로 ...
import {createRequire} from 'module';import fs from 'fs';import {S} from './sites.mjs';
const {chromium}=createRequire(import.meta.url)('playwright');
const [,,base,out,...jobs]=process.argv,N=+(process.env.N||5);
const P={폰:{vp:{width:390,height:844},dsf:3,mobile:true,cpu:4,down:20,lat:80},PC:{vp:{width:1440,height:900},dsf:1,mobile:false,cpu:1,down:50,lat:40}};
const med=a=>{a=a.filter(x=>x!=null).sort((x,y)=>x-y);return a.length?a[Math.floor(a.length/2)]:null};
const b=await chromium.launch({channel:'chrome',args:['--ignore-certificate-errors']}),R={};
for(const [pn,p] of Object.entries(P))if(!process.env.PROF||process.env.PROF===pn)for(const j of jobs){const [vs,url]=j.split(':'),site=vs.split('/')[1],s=S[site];const runs=[];
 for(let n=0;n<N;n++){const ctx=await b.newContext({viewport:p.vp,deviceScaleFactor:p.dsf,isMobile:p.mobile,hasTouch:p.mobile,ignoreHTTPSErrors:true,locale:'ko-KR',timezoneId:'Asia/Seoul'});
  await ctx.route(/railway\.app/,r=>r.abort());if(vs.startsWith('nofont'))await ctx.route(/fonts\.(googleapis|gstatic)/,r=>r.abort());
  const r={};for(const k of ['처음','다시']){const pg=await ctx.newPage();const c=await ctx.newCDPSession(pg);await c.send('Network.enable');await c.send('Performance.enable');
   await c.send('Network.emulateNetworkConditions',{offline:false,latency:p.lat,downloadThroughput:p.down*125000,uploadThroughput:p.down*62500});await c.send('Emulation.setCPUThrottlingRate',{rate:p.cpu});
   let bytes=0,req=0,font=0;const ids=new Map();c.on('Network.responseReceived',e=>ids.set(e.requestId,e));c.on('Network.loadingFinished',e=>{bytes+=e.encodedDataLength;req++;const x=ids.get(e.requestId);if(x&&x.type==='Font')font++;});
   const errs=[];pg.on('pageerror',e=>errs.push(String(e).slice(0,200)));
   await pg.addInitScript(({a,f})=>{window.__m={};const A=eval('('+a+')'),F=eval('('+f+')');new PerformanceObserver(l=>{for(const e of l.getEntries())__m.long=(__m.long||0)+Math.max(0,e.duration-50)}).observe({type:'longtask',buffered:true});
     const t=()=>{try{if(__m.ready==null&&A())requestAnimationFrame(()=>setTimeout(()=>{__m.ready=__m.ready??performance.now()}))}catch(e){}try{if(__m.full==null&&__m.ready!=null&&F())__m.full=performance.now()}catch(e){}if(__m.full==null||__m.ready==null)setTimeout(t,15)};t()},{a:s.ready.toString(),f:s.full.toString()});
   await pg.goto(base+url,{waitUntil:'commit',timeout:90000});await pg.waitForFunction(()=>window.__m&&__m.full!=null,null,{timeout:90000,polling:50});
   let last=-1;while(last!==bytes){last=bytes;await pg.waitForTimeout(900);}
   const m=await pg.evaluate(()=>({...__m,fcp:performance.getEntriesByName('first-contentful-paint')[0]?.startTime}));
   const pm=Object.fromEntries((await c.send('Performance.getMetrics')).metrics.map(x=>[x.name,x.value]));
   r[k]={...m,kb:Math.round(bytes/1024),req,font,heap:Math.round(pm.JSHeapUsedSize/1e6),nodes:pm.Nodes,errs};
   if(s.act&&k==='처음'){const t=await pg.evaluate(async([g,d])=>{const G=eval('('+g+')'),D_=eval('('+d+')');const a=performance.now();G();while(!D_()){await new Promise(r=>setTimeout(r,5));if(performance.now()-a>30000)return null}await new Promise(r=>requestAnimationFrame(()=>setTimeout(r)));return performance.now()-a},[s.act.go.toString(),s.act.done.toString()]);r[k].act=t;
     if(n===0){await pg.waitForTimeout(1500);r[k].errs=errs;}}
   await pg.close();}
  runs.push(r);await ctx.close();console.log('.',pn,vs,n,Math.round(r['처음'].ready),Math.round(r['처음'].full),Math.round(r['다시'].full));}
 const o={};for(const k of ['처음','다시']){o[k]={};for(const f of ['fcp','ready','full','long','act','kb','req','font','heap','nodes'])o[k][f]=med(runs.map(r=>r[k][f]));o[k].errs=[...new Set(runs.flatMap(r=>r[k].errs))].slice(0,3);}
 R[pn+' '+vs]=o;const z=x=>x==null?'-':(x/1000).toFixed(2);
 for(const k of ['처음','다시']){const q=o[k];console.log(`${pn} ${vs} ${k}: 첫그림 ${z(q.fcp)} 볼것 ${z(q.ready)} 다참 ${z(q.full)} 버벅 ${z(q.long)} 누르기 ${z(q.act)} | ${q.kb}KB ${q.req}개 글꼴${q.font} 힙${q.heap}MB 칸${q.nodes} ${q.errs.join('|')}`);}}
fs.writeFileSync(out,JSON.stringify(R));await b.close();
