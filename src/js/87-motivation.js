/* 1.62: Überblick ohne Spielerei. Serie, Abzeichen, Sprüche, GIFs, Konfetti und „BUSTED!“ sind entfernt (Wunsch von Lasse, 10.12.2026);
   geblieben ist, was die Startseite als Überblick braucht: erledigt diese Woche und wer wie viel geschafft hat. */
const doneOn=t=>{if(t.status!=="done")return Infinity;const d=doneDay(t);return isNaN(d)?dn(t.end):d};
const motScope=()=>{const hw=homeW();return RAW.filter(t=>!t.del&&!t.inbox&&(hw==="__all"||wl(t).includes(hw)))};
/* Erledigt diese Woche und in der Vorwoche bis zum selben Wochentag */
function motStats(L){const T=today(),mon=T-mo(fromDn(T).getUTCDay()),doneL=L.filter(isOk);
  return{wk:doneL.filter(t=>{const d=doneOn(t);return d>=mon&&d<=T}).length,wkPrev:doneL.filter(t=>{const d=doneOn(t);return d>=mon-7&&d<=T-7}).length}}
function weekHtml(s){const d=s.wk-s.wkPrev,cmp=s.wkPrev||s.wk?(d>0?d+" mehr als letzte Woche":d<0?-d+" weniger als letzte Woche":"so viele wie letzte Woche"):"";
  return`<span class="hwk" title="${cmp}"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg><span><b>${s.wk}</b> diese Woche erledigt</span></span>`}
/* Wer hat erledigt: Name aus dem Verlauf (auch „iPhone von Lasse“), sonst die einzige zuständige Person, sonst „Gemeinsam“ */
function doneBy(t){const names=allWho(),L=t.log||[];
  for(let i=L.length-1;i>=0;i--){const x=L[i];if(x.k==="h"&&DONE_RX.test(x.x||"")){const a=String(x.a||"").toLowerCase(),n=names.find(w=>a.includes(w.toLowerCase()));if(n)return n;break}}
  const w=wl(t);return w.length===1?w[0]:"Gemeinsam"}
const motCol=w=>/^melanie/i.test(w)?"var(--brick)":/^lasse/i.test(w)?"var(--sea)":w==="Gemeinsam"?"var(--mut)":"var(--sky)";
function motPanel(i){
  const T=today(),mon=T-mo(fromDn(T).getUTCDay()),all=RAW.filter(t=>!t.del&&isOk(t));
  const wk=all.filter(t=>{const d=doneOn(t);return d>=mon&&d<=T}),prev=all.filter(t=>{const d=doneOn(t);return d>=mon-7&&d<=T-7}).length;
  const by=new Map();wk.forEach(t=>{const w=doneBy(t);by.set(w,(by.get(w)||0)+1)});const parts=[...by].sort((a,b)=>(a[0]==="Gemeinsam")-(b[0]==="Gemeinsam")||b[1]-a[1]);
  const bar=wk.length?`<div class="wbar">${parts.map(([w,c])=>`<i style="flex:${c};background:${motCol(w)}" title="${esc(w)}: ${c}"></i>`).join("")}</div>`:`<div class="wbar"></div>`;
  const leg=parts.map(([w,c])=>`<span><i style="background:${motCol(w)}"></i>${esc(w)} ${c}</span>`).join("");
  const diff=wk.length-prev,wd=WDLONG[fromDn(T).getUTCDay()];
  const cmp=T===mon?`Letzte Woche insgesamt: ${all.filter(t=>{const d=doneOn(t);return d>=mon-7&&d<mon}).length}`:`Letzte Woche bis ${wd}: ${prev}`+(diff>0?`, ${diff} mehr`:diff<0?`, ${-diff} weniger`:", gleich viel");
  return`<section class="pnl mot" style="--i:${i}"><h3><span>Gemeinsam diese Woche</span><em>${wk.length} erledigt</em></h3>${bar}<div class="wleg">${leg||"<span>Noch nichts erledigt.</span>"}</div><p class="wcmp">${cmp}</p></section>`}
