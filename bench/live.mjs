// 실제 주소를 열어 오류가 없는지·언제 뜨는지.  JOBS: 이름|주소|있어야 할 것(CSS)|기다릴 글자
import {createRequire} from 'module';const {chromium}=createRequire(import.meta.url)('playwright');
const jobs=process.env.LIVE.split('\n').filter(Boolean);const b=await chromium.launch({channel:'chrome'});
for(const [pn,o] of [['폰',{viewport:{width:390,height:844},deviceScaleFactor:2,isMobile:true,hasTouch:true}],['PC',{viewport:{width:1440,height:900}}]])for(const j of jobs){const [nm,url,css]=j.split('|');const c=await b.newContext({...o,locale:'ko-KR',timezoneId:'Asia/Seoul'}),g=await c.newPage(),er=[],bad=[];let kb=0;
 g.on('pageerror',e=>er.push(String(e).slice(0,160)));g.on('response',r=>{if(r.status()>=400)bad.push(r.status()+' '+r.url().slice(-70))});
 const s=await c.newCDPSession(g);await s.send('Network.enable');s.on('Network.loadingFinished',e=>kb+=e.encodedDataLength/1024);const t=Date.now();
 try{await g.goto(url,{waitUntil:'commit',timeout:60000});await g.waitForSelector(css,{timeout:60000,state:'attached'});const a=Date.now()-t;await g.waitForTimeout(6000);
  console.log(`LIVE ${pn} ${nm} 뜬 때 ${a}ms 받은 양 ${Math.round(kb)}KB 오류 ${er.length?er.join(' / '):'없음'} 못 받은 것 ${bad.length?bad.join(' / '):'없음'}`);}catch(e){console.log(`LIVE ${pn} ${nm} 실패 ${String(e).slice(0,200)} ${er.join('/')}`)}
 await c.close();}
await b.close();
