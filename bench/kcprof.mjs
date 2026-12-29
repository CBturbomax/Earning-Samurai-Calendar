// 누를 때 CPU 를 어디에 쓰나.  node kcprof.mjs <주소> <변형>
import {createRequire} from 'module';
const {chromium}=createRequire(import.meta.url)('playwright');const [,,base,...vs]=process.argv;
const b=await chromium.launch({channel:'chrome',args:['--ignore-certificate-errors']});
function sum(p){const N=new Map(p.nodes.map(n=>[n.id,n])),par=new Map();for(const n of p.nodes)for(const c of n.children||[])par.set(c,n.id);const inc={},self={};p.samples.forEach((id,i)=>{const dt=p.timeDeltas[i]/1000,seen=new Set();let n=id,k0=null;while(n){const c=N.get(n).callFrame,k=(c.functionName||'(익명)')+(c.url?':'+c.lineNumber+':'+c.columnNumber:'');if(!k0){k0=k;self[k]=(self[k]||0)+dt}if(!seen.has(k)){seen.add(k);inc[k]=(inc[k]||0)+dt}n=par.get(n)}});
 const top=(o,n)=>Object.entries(o).sort((a,b)=>b[1]-a[1]).slice(0,n).map(([k,v])=>`${k} ${Math.round(v)}ms`);return {inc:top(inc,40),self:top(self,22)}}
for(const v of vs)for(const [pn,mob] of [['폰',1],['PC',0]]){const ctx=await b.newContext({viewport:mob?{width:390,height:844}:{width:1440,height:900},deviceScaleFactor:mob?3:1,isMobile:!!mob,hasTouch:!!mob,ignoreHTTPSErrors:true,locale:'ko-KR',timezoneId:'Asia/Seoul'});await ctx.route(/railway\.app/,r=>r.abort());
 const pg=await ctx.newPage();await pg.addInitScript(()=>Object.defineProperty(navigator,'webdriver',{get:()=>false}));const c=await ctx.newCDPSession(pg);await c.send('Emulation.setCPUThrottlingRate',{rate:mob?4:1});await c.send('Profiler.enable');await c.send('Profiler.setSamplingInterval',{interval:300});
 await c.send('Profiler.start');await pg.goto(base+'/'+v+'/keychart-samurai/',{waitUntil:'load'});await pg.waitForSelector('.hm .cd');await pg.waitForTimeout(1500);let r=sum((await c.send('Profiler.stop')).profile);console.log(`== ${pn} ${v} 열기 포함\n#`+r.inc.slice(0,22).join('\n#')+'\n-- 혼자\n#'+r.self.slice(0,14).join('\n#'));
 for(const k of ['us-NET','jp-7974']){const m0=Object.fromEntries((await (await c.send('Performance.enable'),c.send('Performance.getMetrics'))).metrics.map(x=>[x.name,x.value]));await c.send('Profiler.start');await pg.evaluate(k=>{location.hash=k},k);await pg.waitForTimeout(3500);r=sum((await c.send('Profiler.stop')).profile);const m1=Object.fromEntries((await c.send('Performance.getMetrics')).metrics.map(x=>[x.name,x.value]));
  console.log(`== ${pn} ${v} 누르기 ${k} | 셈(초) `+['ScriptDuration','LayoutDuration','RecalcStyleDuration','TaskDuration','LayoutCount','RecalcStyleCount'].map(q=>q+' '+(m1[q]-m0[q]).toFixed(3)).join(' ')+'\n#'+r.inc.join('\n#')+'\n-- 혼자\n#'+r.self.join('\n#'))}
 await ctx.close()}
await b.close();
