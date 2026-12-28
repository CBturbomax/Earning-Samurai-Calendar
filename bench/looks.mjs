/* [이름, 새로 열 주소(없으면 이어서), 누를 것] */
const tab=(id)=>['#'+id,'beauty/#'+id,null];
export const L={
 beauty:['trade','imports','regions','earnings','calls','amazon','creatoriq','medical','trends'].map(tab).concat([
  ['처음','beauty/',null],
  ['컨콜 누르기',null,()=>{const t=[...document.querySelectorAll('[role=tab]')].find(x=>x.textContent==='컨콜 코멘트');t.dispatchEvent(new MouseEvent('mousedown',{bubbles:true,button:0}));t.click();}],
  ['의료관광 누르기',null,()=>{const t=[...document.querySelectorAll('[role=tab]')].find(x=>x.textContent==='의료관광');t.dispatchEvent(new MouseEvent('mousedown',{bubbles:true,button:0}));t.click();}],
  ['의료관광 분기',null,()=>{[...document.querySelectorAll('.seg-option')].find(x=>x.textContent.trim()==='분기').querySelector('button').click();}]]),
 tw:[['처음','tw/',null],['표로 가기',null,()=>{document.querySelector('#menu a[href="#s3"]').click();}],['종목 창',null,()=>{document.querySelector('.cbox[data-code]').click();}],
  ['주소로 바로','tw/#s2',null]],
 earn:[['처음','earn/',()=>new Promise(r=>{const t=()=>typeof D_FULL!=='undefined'&&D_FULL?setTimeout(r,800):setTimeout(t,50);t()})],
  ['엔비디아 창',null,()=>{openHit(fqSearch('NVDA')[0]);}],['미쓰비시중공업 창',null,()=>{closeModal();openHit(fqSearch('7011')[0]);}],['텐센트 창',null,()=>{closeModal();openHit(fqSearch('00700')[0]);}],
  ['닫고 다음 주',null,()=>{closeModal();document.getElementById('wNext').click();}],['월매출 오른쪽 끝',null,()=>{closeModal();document.getElementById('mnMeta').scrollIntoView();}],
  ['월매출 표로',null,()=>{const b=document.querySelector('[data-mnform="table"]');b&&b.click();}],
  ['월매출 많이 는 순',null,()=>{document.querySelector('[data-mnquick="up"]').click();}],
  ['월매출 칸 누름',null,()=>new Promise(r=>{document.querySelectorAll('#mnList .mncell')[30].click();setTimeout(r,1500)})],
  ['창 닫음',null,()=>{closeModal();}],
  ['월매출 중간까지 내림',null,()=>{document.querySelector('#mnList .mnboard').scrollTop=9000;}],
  ['월매출 맨 끝',null,()=>{const b=document.querySelector('#mnList .mnboard');b.scrollTop=1e7;}],
  ['월매출 줄 전부 글자',null,()=>{if(typeof mnMore!=='undefined'&&mnMore)mnMore(1e9);window.__mn=document.querySelector('#mnList .mnboard').innerHTML.replace(/<tr class="mnrest.*?<\/tr>/,'');}],
  ['SAP 창(연간 지역)',null,()=>{openHit(fqSearch('SAP')[0]);}],['알리바바 창',null,()=>{closeModal();openHit(fqSearch('09988')[0]);}],
  ['비교 셋',null,()=>new Promise(r=>{closeModal();for(const k of ['us:NVDA','us:AVGO','us:AMD'])cmpAddCo(k,'tot');document.getElementById('cmpSec').scrollIntoView();setTimeout(r,2500)})],
  ['주소로 회사','earn/?co=jp:3360',()=>new Promise(r=>{const t=()=>document.querySelector('#mdFin svg')?setTimeout(r,800):setTimeout(t,50);t()})]],
};
