// 눌렀는데 안 열리는 일이 있나: PN=PC node stuck.mjs <주소> <변형> <번수>
import {createRequire} from 'module';const {chromium}=createRequire(import.meta.url)('playwright');
const [,,base,v,N]=process.argv,PN=process.env.PN||'PC',p={폰:{vp:{width:390,height:844},dsf:3,mobile:true,cpu:4,down:20,lat:80},PC:{vp:{width:1440,height:900},dsf:1,mobile:false,cpu:1,down:50,lat:40}}[PN];
const b=await chromium.launch({channel:'chrome',args:['--ignore-certificate-errors']});let n=0,bad=0;const CO='us-NET,us-ROIV,jp-3563,jp-7974,us-TWST,hk-01768'.split(',');
for(let r=0;r<+N;r++){const ctx=await b.newContext({viewport:p.vp,deviceScaleFactor:p.dsf,isMobile:p.mobile,hasTouch:p.mobile,ignoreHTTPSErrors:true,locale:'ko-KR'}),pg=await ctx.newPage(),E=[];pg.on('pageerror',e=>E.push(String(e).slice(0,200)));
 await ctx.addInitScript(b=>{Object.defineProperty(navigator,'webdriver',{get:()=>false});const F=window.fetch.bind(window);window.fetch=(u,o)=>/railway\.app/.test(u)?new Promise(r=>setTimeout(r,250)).then(()=>F(String(u).replace(/^https:\/\/[^/]+/,b),{signal:o&&o.signal})):F(u,o);window.__ck=[];addEventListener('click',e=>__ck.push(e.target.outerHTML.slice(0,120)+' @'+e.clientX+','+e.clientY),true)},base);
 const c=await ctx.newCDPSession(pg);await c.send('Network.enable');await c.send('Network.emulateNetworkConditions',{offline:false,latency:p.lat,downloadThroughput:p.down*125000,uploadThroughput:p.down*62500});await c.send('Emulation.setCPUThrottlingRate',{rate:p.cpu});
 await pg.goto(base+'/'+v+'/keychart-samurai/',{waitUntil:'commit'});await pg.waitForSelector('.hm .cd');await pg.waitForTimeout(r%2?3500:300);
 for(const k of CO){n++;if(!await pg.locator(`.hm a[href="#${k}"]`).count()){await pg.locator('.tb button').nth(2).click();await pg.waitForTimeout(500)}
  const el=pg.locator(`.hm a[href="#${k}"]`).first();await el.scrollIntoViewIfNeeded();p.mobile?await el.tap():await el.click();
  const ok=await pg.waitForFunction(k=>document.querySelector('.nav a')&&document.querySelector('#m .co')?.textContent.includes(' '+k.slice(3)+' '),k,{timeout:3000}).then(()=>1,()=>0);
  if(!ok){bad++;console.log('★안 열림',PN,v,'돌림',r,k,JSON.stringify(await pg.evaluate(k=>{const c=D.cos.find(x=>x.k==k.replace('-',':'));return{hash:location.hash,on:c.on,cof:!!COF[c.k],need:miss(c).map(x=>x.k),h1:document.querySelector('#m h1')?.textContent,cards:document.querySelectorAll('.hm .cd').length,ck:__ck.slice(-2),y:scrollY,net:performance.getEntriesByType('resource').filter(e=>e.name.includes(k)).map(e=>[e.name.slice(-30),Math.round(e.startTime),Math.round(e.duration)]),now:Math.round(performance.now()),box:(e=>e&&JSON.stringify(e.getBoundingClientRect()))(document.querySelector(`.hm a[href="#${k}"]`))}},k)),E.join('|'));await pg.evaluate(()=>{location.hash=''});await pg.waitForTimeout(600);continue}
  await pg.waitForTimeout(150);await pg.locator('.nav a').first().click();await pg.waitForTimeout(r%3?900:150)}
 await ctx.close()}
console.log(`★누름 ${PN} ${v} ${n}번 안 열림 ${bad}`);await b.close();
