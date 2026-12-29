// 실제 주소에서 회사를 다 눌러 본다.  node live.mjs <실제 주소> <몫 i/n>
import {createRequire} from 'module';const {chromium}=createRequire(import.meta.url)('playwright');
const [,,U,part]=process.argv,[pi,pn]=part.split('/').map(Number),W=+(process.env.W||390);
const b=await chromium.launch({channel:'chrome'}),c=await b.newContext({viewport:{width:W,height:850},locale:'ko-KR',timezoneId:'Asia/Seoul'}),p=await c.newPage(),E=new Set(),F=new Set();
p.on('pageerror',e=>E.add(String(e).slice(0,200)));p.on('response',r=>{if(r.status()>=400&&!/railway/.test(r.url()))F.add(r.status()+' '+r.url().slice(0,120))});p.on('requestfailed',r=>{if(!/railway|fonts/.test(r.url()))F.add('끊김 '+r.url().slice(0,120))});
await p.addInitScript(()=>{Object.defineProperty(navigator,'webdriver',{get:()=>false});const G=window.fetch.bind(window);window.fetch=(u,o)=>/railway\.app/.test(u)?Promise.resolve({ok:false,status:404}):G(u,o)});
await p.goto(U,{waitUntil:'load'});await p.waitForSelector('.hm .cd');
const ks=await p.evaluate(()=>JSON.parse(document.getElementById('data').textContent).cos.map(c=>c.k.replace(':','-')));
const size=await p.evaluate(()=>document.documentElement.outerHTML.length);let bad=[],nopx=[],n=0,sv=0;
for(const [i,k] of ks.entries()){if(i%pn!=pi)continue;n++;
 const r=await p.evaluate(async k=>{location.hash='#'+k;const t0=performance.now(),q=()=>document.querySelector('#m .co')&&document.querySelector('#m .co').textContent.includes(k.slice(3));while(!q()&&performance.now()-t0<8000)await new Promise(r=>setTimeout(r,10));const v=performance.now()-t0;let l=-1,s=0;while(s<8&&performance.now()-t0<9000){await new Promise(r=>setTimeout(r,40));const c=document.querySelectorAll('#m *').length;c==l?s++:s=0;l=c}
  return{ok:q(),v:Math.round(v),svg:document.querySelectorAll('#m svg').length,sec:document.querySelectorAll('#m section').length,px:!!document.querySelector('#ipx svg'),wide:document.documentElement.scrollWidth-innerWidth,un:/undefined|NaN/.test(document.getElementById('m').innerText)}},k);
 sv+=r.svg;if(!r.px)nopx.push(k);if(!r.ok||r.svg<5||r.wide>0||r.un)bad.push([k,r])}
console.log(`★ 실제 ${W} ${part} 전체 ${ks.length}곳 중 ${n}곳 그림 ${sv} 첫 글 ${Math.round(size/1024)}KB 주가 칸이 빈 곳 ${nopx.join(' ')||'없음'} 이상한 곳 ${JSON.stringify(bad)} 오류 ${[...E].join('|')||'없음'} 못 받은 것 ${[...F].join('|')||'없음'}`);await b.close();
