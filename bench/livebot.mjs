// 실제 주소에서 기계가 차트를 찍는 순서 그대로: 열기 → 0.3초 → 실적·사업부·지역 그림 찍기
import {createRequire} from 'module';const {chromium}=createRequire(import.meta.url)('playwright');
const b=await chromium.launch({channel:'chrome'}),c=await b.newContext({viewport:{width:1100,height:1300},deviceScaleFactor:1,locale:'ko-KR',timezoneId:'Asia/Seoul'}),p=await c.newPage(),er=[];p.on('pageerror',e=>er.push(String(e).slice(0,200)));
await p.goto('https://cbturbomax.github.io/Earning-Samurai-Calendar/',{waitUntil:'domcontentloaded'});await p.waitForFunction(()=>typeof openModal==='function'&&typeof ROWS!=='undefined'&&ROWS.length>1000);
const dp=await b.newPage();
for(const [k,re] of [['us:NVDA','사업부'],['jp:7203','실적|매출'],['us:META','지역']]){const t=Date.now();await p.evaluate(k=>{try{closeModal()}catch(e){}openModal(k)},k);await p.waitForFunction(()=>document.querySelector('#mdBack .finwrap, #mdBack .segwrap, #mdBack .finnote'),null,{timeout:20000});await p.waitForTimeout(300);
 const L=await p.evaluate(()=>[...document.querySelectorAll('#mdBack .finwrap, #mdBack .segwrap')].map(w=>(w.querySelector('.finhead')||{}).textContent||''));const i=L.findIndex(x=>new RegExp(re).test(x));console.log('LIVE 그림',k,'제목 '+L.map(x=>x.trim().slice(0,16)).join(' | '),'고른 것',i,Date.now()-t+'ms');
 if(i<0)continue;const s=await p.locator('#mdBack .finwrap, #mdBack .segwrap').nth(i).screenshot({type:'png'});
 const w=await dp.evaluate(async x=>{const i=await createImageBitmap(await (await fetch('data:image/png;base64,'+x)).blob());const c=new OffscreenCanvas(i.width,i.height);c.getContext('2d').drawImage(i,0,0);const b=await c.convertToBlob({type:'image/webp',quality:.5});return btoa([...new Uint8Array(await b.arrayBuffer())].map(z=>String.fromCharCode(z)).join(''))},s.toString('base64'));console.log('IMG '+k.replace(':','_')+' '+w);}
console.log('LIVE 그림 오류',er.length,er.slice(0,3).join('|'));
for(const u of ['/api/log'])try{const t=await (await fetch('https://earning-samurai-calendar-production.up.railway.app'+u)).text();for(const l of t.replace(/\\n/g,'\n').split(/\n|","/).filter(l=>/이력 새로|오류|실패|Error|못 읽/.test(l)).slice(-14))console.log('LIVE 서버 기록 '+l.slice(0,200));}catch(e){console.log('LIVE 서버 실패 '+e)}
await b.close();
