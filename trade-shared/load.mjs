/** 자료 한 장 받기. 15초 안에 못 받거나 모양이 다르면 실패로 돌려준다 — 빈 자료를 정상처럼 그리지 않는다. */
export async function loadJson(path,check=()=>true,cache='no-cache'){
 const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),15000);
 try{
  const r=await fetch(path,{cache,signal:controller.signal});
  if(!r.ok)throw Error('자료를 받지 못했습니다: '+path);
  const data=await r.json();
  if(!check(data))throw Error('자료 모양이 다릅니다: '+path);
  return data;
 }finally{clearTimeout(timer)}
}
export const isSnapshot=d=>Array.isArray(d?.items)&&d.items.length>0&&/^\d{4}-\d{2}$/.test(d.latestMonth);
export const isStatus=d=>typeof d?.ok==='boolean';
/** 여러 장을 같이 받는다. 실패한 것은 null — 무엇이 빠졌는지는 화면이 말한다. */
export async function loadAll(jobs){
 const names=Object.keys(jobs),done=await Promise.allSettled(Object.values(jobs));
 return Object.fromEntries(names.map((n,i)=>[n,done[i].status==='fulfilled'?done[i].value:null]));
}
const short=m=>`${+m.slice(0,4)}년 ${+m.slice(5)}월`;
/** 화면 맨 위 경고. 갱신 실패 · 상태 모름 · 발표월 어긋남 · 못 받은 자료를 저마다 다르게 말한다. */
export function notices({mains,hits,status,hitStatus,names,companies,tab}){
 const out=[];
 if(!hits)out.push(`${tab} 자료를 불러오지 못했습니다. 새로고침해 주세요.`);
 if(!mains)out.push('주요 품목 자료를 불러오지 못했습니다. 새로고침해 주세요.');
 if((hits&&hitStatus?.ok===false)||(mains&&status?.ok===false))out.push('최근 갱신에 실패해 마지막으로 받은 자료를 보여 줍니다.');
 else if((hits&&!hitStatus)||(mains&&!status))out.push('자료가 제때 갱신됐는지 확인하지 못했습니다.');
 if(hits&&mains&&hits.latestMonth!==mains.latestMonth)out.push(`발표월이 다릅니다. ${tab} ${short(hits.latestMonth)}, 주요 품목 ${short(mains.latestMonth)} 자료입니다.`);
 if((hits||mains)&&(!names||!companies))out.push('품목 이름이나 관련 회사 자료 일부를 불러오지 못했습니다.');
 return out;
}
/** 두 수집 가운데 더 이른 확인 시각 — 늦은 쪽을 쓰면 멈춘 수집이 가려진다. */
export function checkedText(statuses){
 const times=statuses.map(s=>Date.parse(s?.checkedAt)).filter(Number.isFinite);if(!times.length)return '';
 return new Intl.DateTimeFormat('ko-KR',{timeZone:'Asia/Seoul',month:'long',day:'numeric',hour:'2-digit',minute:'2-digit',hourCycle:'h23'}).format(Math.min(...times));
}
