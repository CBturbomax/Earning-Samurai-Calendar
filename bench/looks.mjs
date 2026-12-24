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
};
