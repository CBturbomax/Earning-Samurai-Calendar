/* 일본 수출 · 미국 수출입 화면이 같이 쓰는 「품목」 — 자료를 한 모양으로 맞추고 목록·검색을 계산한다. 화면(DOM)은 없다.
   까닭
   - 회원님 10/29 "뭐가 제일 수출 신고가인지, 신고가에 근접했는지 가독성 좋게. 뭐가 잘되나 한눈에."
     큰 품목(일본은 월 10억 엔 이상)만 목록에 세운다 — 몇천만 엔짜리가 맨 위에 서면 정작 볼 것을 가린다. 작은 것은 검색으로 찾는다.
   - HS6 는 상위 HS4 가 같은 목록이나 더 센 목록에 있으면 그 안의 「세부 품목」이 된다 — 같은 수출을 두 번 세우지 않는다.
     상위가 근접인데 세부가 신고가면 세부를 신고가 목록에 따로 세운다(전에는 상위 밑에 숨어 안 보였다).
   - 주요 품목과 코드가 같은 발굴 품목은 하나로 합친다 — 신고가 목록에서 눌러도 나라별·단가까지 볼 수 있다. */
import {standing} from './highlights.mjs?v=20261227b';

/** '반다이남코 7832 / 포켓몬 등 복수 IP' → '반다이남코 7832', 'ASML ASML' → 'ASML', '상장사 미확인' → '' */
export function companyText(...parts){
 const out=[];
 for(const part of parts)for(const raw of String(part??'').split(' · ')){
  const text=raw.replace(/\s+\/\s.*$/,'').trim(),twice=text.match(/^(\S+) \1$/),name=twice?twice[1]:text;
  if(name&&!/미확인|밸류체인/.test(name)&&!out.includes(name))out.push(name);
 }
 return out.join(' · ');
}

/** 달 이름표와 값 배열을 {달:{value,quantity,unit}} 로. 원자료 단위를 그대로 둔다(환산은 화면에서만). */
export function toRows(months,value,quantity=null,unit=null){
 return Object.fromEntries(months.map((m,i)=>[m,{value:value?.[i]??null,quantity:quantity?.[i]??null,unit:quantity?.[i]!=null?unit:null}]));
}
export const valueRows=values=>Object.fromEntries(Object.entries(values||{}).map(([m,value])=>[m,{value,quantity:null,unit:null}]));

export function makeItem({id,name,flow,codes,latest,rows,parent=null,group=null,note='',companies='',main=false,hit=false,unit=null,share=null,original=''}){
 return {id,name,flow,codes,latest,rows,parent,group,note,companies,main,hit,unit,share,original,stand:standing(rows,latest)};
}

/** 코드 하나짜리 주요 품목이 발굴 목록에도 있으면 주요 품목 쪽만 남기고 hit 표시를 단다. */
export function combine(mains,hits){
 const found=new Map(hits.map(h=>[h.flow+':'+h.codes[0],h])),used=new Set();
 const merged=mains.map(m=>{
  const key=m.codes.length===1?m.flow+':'+m.codes[0]:null,same=key&&found.get(key);
  if(!same)return m;
  used.add(key);
  return {...m,hit:true,original:m.original||same.original,companies:m.companies||same.companies};
 });
 return [...merged,...hits.filter(h=>!used.has(h.flow+':'+h.codes[0]))];
}

const rank=i=>!i.hit||!i.stand.complete?0:i.stand.record?2:i.stand.ratio>=95?1:0;
export function lists(items,{flow,floor=0}){
 const mine=items.filter(i=>i.flow===flow),level=new Map(mine.filter(i=>i.codes.length===1).map(i=>[i.codes[0],rank(i)]));
 const pick=want=>mine.filter(i=>rank(i)===want&&i.stand.now>=floor&&!(i.parent&&(level.get(i.parent)||0)>=want));
 return {record:pick(2),near:pick(1),main:mine.filter(i=>i.main)};
}
const bySize=(a,b)=>(b.stand.now??-1)-(a.stand.now??-1);
export function sorted(list,by='value'){
 return [...list].sort(by==='growth'?(a,b)=>(b.stand.yoy??-Infinity)-(a.stand.yoy??-Infinity)||bySize(a,b):bySize);
}
export const childrenOf=(items,item)=>items.filter(i=>i.hit&&i.flow===item.flow&&i.parent&&item.codes.includes(i.parent)).sort(bySize);
export const parentOf=(items,item)=>item.parent&&items.find(i=>i.flow===item.flow&&i.codes.length===1&&i.codes[0]===item.parent)||null;

const flat=s=>String(s??'').toLowerCase().replace(/[\s·.]/g,'');
/** 이름 · 회사 · 코드 · 영문 원이름. 이름이 맞는 것부터, 같은 자리면 금액 큰 순. */
export function search(items,query,limit=12){
 const q=flat(query);if(!q)return [];
 const score=i=>{
  const name=flat(i.name);
  if(i.codes.includes(q)||name===q)return 0;
  if(name.startsWith(q)||/^\d+$/.test(q)&&i.codes.some(c=>c.startsWith(q)))return 1;
  if(name.includes(q))return 2;
  if(flat(i.companies).includes(q))return 3;
  return q.length>2&&flat(i.original).includes(q)?4:9;
 };
 return items.map(i=>[score(i),i]).filter(([s])=>s<9).sort((a,b)=>a[0]-b[0]||bySize(a[1],b[1])).slice(0,limit).map(([,i])=>i);
}
