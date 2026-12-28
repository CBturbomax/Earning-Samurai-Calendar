// 실제 주소를 열어 오류가 없는지·언제 뜨는지.  JOBS: 이름|주소|있어야 할 것(CSS)|기다릴 글자
import {createRequire} from 'module';const {chromium}=createRequire(import.meta.url)('playwright');
const jobs=process.env.LIVE.split('\n').filter(Boolean);const b=await chromium.launch({channel:'chrome'});
for(const [pn,o] of [['폰',{viewport:{width:390,height:844},deviceScaleFactor:2,isMobile:true,hasTouch:true}],['PC',{viewport:{width:1440,height:900}}]])for(const j of jobs){const [nm,url,css]=j.split('|');const c=await b.newContext({...o,locale:'ko-KR',timezoneId:'Asia/Seoul'}),g=await c.newPage(),er=[],bad=[];let kb=0;
 g.on('pageerror',e=>er.push(String(e).slice(0,160)));g.on('response',r=>{if(r.status()>=400)bad.push(r.status()+' '+r.url().slice(-70))});
 const s=await c.newCDPSession(g);await s.send('Network.enable');s.on('Network.loadingFinished',e=>kb+=e.encodedDataLength/1024);const t=Date.now();
 try{await g.goto(url,{waitUntil:'commit',timeout:60000});await g.waitForSelector(css,{timeout:60000,state:'attached'});const a=Date.now()-t;await g.waitForTimeout(6000);
  console.log(`LIVE ${pn} ${nm} 뜬 때 ${a}ms 받은 양 ${Math.round(kb)}KB 오류 ${er.length?er.join(' / '):'없음'} 못 받은 것 ${bad.length?bad.join(' / '):'없음'}`);}catch(e){console.log(`LIVE ${pn} ${nm} 실패 ${String(e).slice(0,200)} ${er.join('/')}`)}
 if(nm==='어닝'){try{console.log('LIVE '+pn+' 어닝 눌러 보기 '+await g.evaluate(async()=>{const W=n=>new Promise(r=>setTimeout(r,n));const o={새화면:typeof mnFill==='function',판:typeof LZ!=='undefined'&&LZ?'가벼운 판':'통짜'};
   for(const k of ['us:NVDA','jp:7011','hk:700']){closeModal();openModal(k);let i=0;while(!document.querySelector('#mdFin .finwrap')&&i++<100)await W(50);o[k]=document.querySelectorAll('#mdFin .finwrap, #mdFin .segwrap').length+'칸';}
   closeModal();{const b=document.querySelector('[data-mnform="table"]');b&&b.click();}mnMore&&mnMore(1e9);o.월매출줄=document.querySelectorAll('#mnList tr').length;const c=document.querySelectorAll('#mnList .mncell')[30];c.click();await W(3000);o.칸=(document.querySelector('#mdFin .note')||{}).textContent;
   const q=document.getElementById('fq');if(q){closeModal();q.value='삼성';q.oninput();await W(500);}o.version=(await (await fetch('version.txt')).text()).trim();o.logo=(await fetch(document.querySelector('img[src*="logo.png"]')?.src||'logo.png')).status;return JSON.stringify(o)}));}catch(e){console.log('LIVE '+pn+' 어닝 눌러 보기 실패 오류 '+String(e).slice(0,300))}}
 await c.close();}
await b.close();
for(const u of ['/health','/api/log'])try{const r=await fetch('https://earning-samurai-calendar-production.up.railway.app'+u);const t=await r.text();console.log('LIVE 서버 '+u+' '+r.status+' '+t.length+'자');if(u==='/api/log')for(const l of t.replace(/\\n/g,'\n').split(/\n|","/).filter(l=>/이력 새로|이력:|payload|그림/.test(l)).slice(-12))console.log('LIVE 서버 기록 '+l.slice(0,160));}catch(e){console.log('LIVE 서버 '+u+' 실패 '+e)}
