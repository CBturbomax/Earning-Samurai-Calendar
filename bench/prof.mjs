// CPU 를 어디에 쓰나: 열 때 · 회사 누를 때.  node prof.mjs <주소> <결과> 변형/사이트:경로 ...
import {createRequire} from 'module';import fs from 'fs';import {S} from './sites.mjs';
const {chromium}=createRequire(import.meta.url)('playwright');const [,,base,out,...jobs]=process.argv;
const b=await chromium.launch({channel:'chrome',args:['--ignore-certificate-errors']});
function sum(p,t0){const N=new Map(p.nodes.map(n=>[n.id,n])),par=new Map();for(const n of p.nodes)for(const c of n.children||[])par.set(c,n.id);
 const inc={},self={},first={},last={};let t=p.startTime;p.samples.forEach((id,i)=>{const dt=p.timeDeltas[i]/1000;t+=p.timeDeltas[i];const seen=new Set();let n=id,k0=null;while(n){const c=N.get(n).callFrame,k=(c.functionName||'(익명)')+(c.url?':'+c.url.split('/').pop().slice(0,14)+':'+c.lineNumber:'');if(!k0){k0=k;self[k]=(self[k]||0)+dt}if(!seen.has(k)){seen.add(k);inc[k]=(inc[k]||0)+dt;first[k]??=Math.round((t-p.startTime)/1000);last[k]=Math.round((t-p.startTime)/1000)}n=par.get(n)}});
 const top=(o,n)=>Object.entries(o).sort((a,b)=>b[1]-a[1]).slice(0,n);return {inc:top(inc,45).map(([k,v])=>`${k} ${Math.round(v)}ms [${first[k]}~${last[k]}]`),self:top(self,22).map(([k,v])=>`${k} ${Math.round(v)}ms`)}}
for(const j of jobs){const i=j.indexOf(':'),vs=j.slice(0,i),url=j.slice(i+1),s=S[vs.split('/')[1]];
 const ctx=await b.newContext({viewport:{width:390,height:844},deviceScaleFactor:3,isMobile:true,hasTouch:true,ignoreHTTPSErrors:true,locale:'ko-KR',timezoneId:'Asia/Seoul'});await ctx.route(/railway\.app/,r=>r.abort());
 const pg=await ctx.newPage();await pg.addInitScript(()=>Object.defineProperty(navigator,'webdriver',{get:()=>false}));const c=await ctx.newCDPSession(pg);await c.send('Network.enable');await c.send('Network.emulateNetworkConditions',{offline:false,latency:80,downloadThroughput:2.5e6,uploadThroughput:1.25e6});await c.send('Emulation.setCPUThrottlingRate',{rate:4});
 const net=[];let n0=Date.now();c.on('Network.requestWillBeSent',e=>net.push([Date.now()-n0,'→',e.request.url.slice(-46)]));c.on('Network.loadingFinished',e=>net.push([Date.now()-n0,'✓',e.requestId,Math.round(e.encodedDataLength/1024)+'KB']));
 await c.send('Profiler.enable');await c.send('Profiler.setSamplingInterval',{interval:500});await c.send('Profiler.start');n0=Date.now();
 await pg.goto(base+url,{waitUntil:'commit'});await pg.waitForTimeout(6000);
 let r=sum((await c.send('Profiler.stop')).profile);console.log('==== '+vs+' 열기 포함시간\n#'+r.inc.join('\n#')+'\n---- 혼자\n#'+r.self.join('\n#'));console.log(net.slice(0,70).map(x=>'@'+x.join(' ')).join('\n'));
 if(s.act){net.length=0;await c.send('Profiler.start');n0=Date.now();await pg.evaluate(g=>eval('('+g+')()'),s.act.go.toString());await pg.waitForTimeout(5000);r=sum((await c.send('Profiler.stop')).profile);console.log('==== '+vs+' 누르기 포함시간\n#'+r.inc.join('\n#')+'\n---- 혼자\n#'+r.self.join('\n#'));console.log(net.slice(0,20).map(x=>'@'+x.join(' ')).join('\n'));}
 await ctx.close();}
await b.close();
