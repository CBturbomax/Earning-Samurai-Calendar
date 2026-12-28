// 화면을 기계가 여는 경우(그림 찍기): 닫기 → 열기 → 차트가 보이면 바로 읽기. 조각이 늦게 와도 앞 회사 것을 읽지 않는지 본다.
import {createRequire} from 'module';const {chromium}=createRequire(import.meta.url)('playwright');
const base=process.argv[2];const b=await chromium.launch({channel:'chrome',args:['--ignore-certificate-errors']});const got={};
for(const v of ['before','after']){const c=await b.newContext({viewport:{width:1100,height:1300},ignoreHTTPSErrors:true,locale:'ko-KR',timezoneId:'Asia/Seoul'});const p=await c.newPage();await p.route(/railway\.app/,r=>r.abort());
 await p.route(/data\/co\//,async r=>{await new Promise(z=>setTimeout(z,500+Math.random()*700));r.continue();});
 await p.goto(base+'/'+v+'/earn/',{waitUntil:'domcontentloaded',timeout:60000});await p.waitForFunction(()=>typeof openModal==='function'&&typeof ROWS!=='undefined'&&ROWS.length>1000);
 const keys=await p.evaluate(()=>[...new Set(ROWS.concat(NODATE).map(keyOf))].filter((_,i)=>i%113===7));got[v]={};
 for(const k of keys){await p.evaluate(k=>{try{closeModal()}catch(e){}openModal(k)},k);
  let ok=1;try{await p.waitForFunction(()=>document.querySelector('#mdBack .finwrap, #mdBack .segwrap, #mdBack .finnote'),null,{timeout:8000})}catch(e){ok=0}
  await p.waitForTimeout(300);got[v][k]=ok+'|'+await p.evaluate(()=>[document.querySelector('#mdBack .md').firstElementChild.textContent,...[...document.querySelectorAll('#mdBack .finwrap, #mdBack .segwrap')].map(w=>w.textContent).filter(t=>!/^주가/.test(t.trim()))].join(' ').replace(/\s+/g,' '));}
 await c.close();}
const ks=Object.keys(got.before);const bad=ks.filter(k=>got.before[k]!==got.after[k]);
console.log('기계가 연 회사',ks.length,'다른 곳',bad.length,'차트 없던 곳',ks.filter(k=>got.before[k][0]==='0').length);
for(const k of bad.slice(0,5)){const A=got.before[k],B=got.after[k];let i=0;while(A[i]===B[i])i++;console.log(' ',k,i,JSON.stringify(A.slice(i,i+60)),'→',JSON.stringify(B.slice(i,i+60)));}
// 월매출 칸 → 창 맨 위 한 줄이 남는가
const c=await b.newContext({viewport:{width:1440,height:900},ignoreHTTPSErrors:true});const o={};
for(const v of ['before','after']){const p=await c.newPage();await p.route(/railway\.app/,r=>r.abort());await p.route(/data\/co\//,async r=>{await new Promise(z=>setTimeout(z,600));r.continue();});await p.goto(base+'/'+v+'/earn/',{waitUntil:'load'});
 await p.waitForFunction(()=>typeof D_FULL!=='undefined'&&D_FULL);await p.waitForTimeout(1500);await p.evaluate(()=>{const b=document.querySelector('[data-mnform="table"]');b&&b.click();});await p.waitForFunction(()=>document.querySelectorAll('#mnList .mncell').length>40,null,{timeout:30000});
 await p.evaluate(()=>[...document.querySelectorAll('#mnList .mncell')][30].click());await p.waitForTimeout(2500);
 o[v]=await p.evaluate(()=>({top:document.getElementById('mdFin').firstElementChild?.textContent.slice(0,120),all:document.querySelector('#mdBack .md').textContent.length}));
 await p.evaluate(()=>closeModal());await p.waitForTimeout(1500);o[v].closed=await p.evaluate(()=>document.getElementById('mdBack').hidden);}
console.log('월매출 칸',JSON.stringify(o.before)===JSON.stringify(o.after)?'같음':'다름',JSON.stringify(o));
await b.close();
