// 고치기 전·후를 같은 순서로 눌러 가며 찍어 점 하나까지 견준다.  node look.mjs <주소> <결과> 사이트 ...
import {createRequire} from 'module';import fs from 'fs';import {L} from './looks.mjs';
const {chromium}=createRequire(import.meta.url)('playwright');
const [,,base,out,...sites]=process.argv;const b=await chromium.launch({channel:'chrome',args:['--ignore-certificate-errors']});
const P={폰:{viewport:{width:390,height:844},deviceScaleFactor:1,isMobile:true,hasTouch:true},PC:{viewport:{width:1440,height:900},deviceScaleFactor:1}};
const dp=await b.newPage();
const diff=(x,y)=>dp.evaluate(async([x,y])=>{const f=async s=>{const i=await createImageBitmap(await (await fetch('data:image/png;base64,'+s)).blob());const c=new OffscreenCanvas(i.width,i.height),g=c.getContext('2d');g.drawImage(i,0,0);return g.getImageData(0,0,i.width,i.height)};const a=await f(x),b=await f(y);if(a.width!==b.width||a.height!==b.height)return {size:[a.width,a.height,b.width,b.height]};let n=0,y0=1e9,y1=-1;for(let i=0;i<a.data.length;i+=4)if(Math.abs(a.data[i]-b.data[i])+Math.abs(a.data[i+1]-b.data[i+1])+Math.abs(a.data[i+2]-b.data[i+2])>24){n++;const q=Math.floor(i/4/a.width);y0=Math.min(y0,q);y1=Math.max(y1,q)}return {n,y0,y1,h:a.height}},[x.toString('base64'),y.toString('base64')]);
const VV=(process.env.VV&&/,/.test(process.env.VV)?process.env.VV:'before,after').split(',');const R={};let bad=0;
for(const [pn,p] of Object.entries(P))for(const s of sites){const pg={};for(const v of [VV[0],VV[1]]){const c=await b.newContext({...p,ignoreHTTPSErrors:true,locale:'ko-KR',timezoneId:'Asia/Seoul',reducedMotion:'reduce'});if(process.env.PROF==='사람')await c.addInitScript(()=>Object.defineProperty(navigator,'webdriver',{get:()=>false}));await c.route(/railway\.app/,r=>r.abort());pg[v]=await c.newPage();pg[v].errs=[];pg[v].on('pageerror',e=>pg[v].errs.push(String(e).slice(0,200)));}
 for(const [nm,path,act] of L[s]){const im={},tx={};for(const v of [VV[0],VV[1]]){const g=pg[v];if(path!=null){await g.goto('about:blank');await g.goto(base+'/'+v+'/'+path,{waitUntil:'load',timeout:120000});}
   if(act)await g.evaluate(act);await g.waitForTimeout(400);
   try{await g.waitForLoadState('networkidle',{timeout:15000})}catch(e){}
   await g.evaluate(()=>document.fonts.ready);await g.waitForTimeout(1500);
   await g.mouse.move(0,0);
   im[v]=await g.screenshot({fullPage:true,animations:'disabled',timeout:120000});tx[v]=await g.evaluate(()=>{const m=document.getElementById('mnList');if(m)m.style.visibility='hidden';const t=document.body.innerText+(window.__mn||'');if(m)m.style.visibility='';return t;});}
  let d=im[VV[0]].equals(im[VV[1]])?{n:0}:await diff(im[VV[0]],im[VV[1]]);if(d.size||d.n){const d0=d;for(let k=0;k<3&&(d.size||d.n);k++){await pg[VV[0]].waitForTimeout(1500);for(const v of [VV[0],VV[1]])im[v]=await pg[v].screenshot({fullPage:true,animations:'disabled'});d=im[VV[0]].equals(im[VV[1]])?{n:0}:await diff(im[VV[0]],im[VV[1]]);}console.log('   다시 찍어 봄',JSON.stringify(d0),'→',JSON.stringify(d));if(d.n){const cr=async x=>dp.evaluate(async([x,y0,y1])=>{const i=await createImageBitmap(await (await fetch('data:image/png;base64,'+x)).blob());const h=Math.min(700,y1-y0+40),c=new OffscreenCanvas(i.width,h);c.getContext('2d').drawImage(i,0,-Math.max(0,y0-20));const b=await c.convertToBlob({type:'image/webp',quality:.5});return btoa(String.fromCharCode(...new Uint8Array(await b.arrayBuffer())))},[x.toString('base64'),d.y0,d.y1]);for(const v of [VV[0],VV[1]])console.log('IMG '+pn+s+nm.replace(/\W/g,'')+v+' '+await cr(im[v]));}}const same=tx[VV[0]]===tx[VV[1]];if(d.size||d.n||!same)bad++;
  R[pn+' '+s+' '+nm]={d,same};console.log(pn,s,nm,'다른 점',JSON.stringify(d),'글',same?'같음('+tx[VV[1]].length+'자)':'다름');
  const key=(pn==='폰'?'m':'p')+'-'+s+'-'+Object.keys(R).length;if(d.size||d.n>50||path!=null&&s!=='x'){fs.writeFileSync('/tmp/out/'+key+'-b.png',im[VV[0]]);fs.writeFileSync('/tmp/out/'+key+'-a.png',im[VV[1]]);}
  if(!same){const A=tx[VV[0]].split('\n'),B=tx[VV[1]].split('\n');for(let i=0;i<Math.max(A.length,B.length);i++)if(A[i]!==B[i]){console.log('   ',i,JSON.stringify(A[i]),'→',JSON.stringify(B[i]));break;}}}
 for(const v of [VV[0],VV[1]])if(pg[v].errs.length)console.log(pn,s,v,'오류',pg[v].errs.slice(0,4).join(' | '));
 for(const v of [VV[0],VV[1]])await pg[v].context().close();}
fs.writeFileSync(out,JSON.stringify(R));console.log(bad?'달라진 화면 '+bad:'모두 같음');await b.close();
