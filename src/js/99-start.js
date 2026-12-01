$("ftog").onclick=()=>{const f=$("filters");f.classList.toggle("open");if(f.classList.contains("open"))$("q").focus()};
$("main").addEventListener("click",e=>{const t=e.target.closest("[data-ht]");if(!t)return;hap(6);prefSet("htile",t.dataset.ht);render()});
$("main").addEventListener("input",e=>{if(e.target.id==="qadd"){const v=e.target.value;$("qprev").innerHTML=v.trim()?qChips(parseQuick(v)):"";$("qsug").innerHTML=v.trim()?sugHtml(sugFind(v)):""}});
$("main").addEventListener("click",e=>{const b=e.target.closest&&e.target.closest("#qsug [data-sid]");if(b)sugOpen(b.dataset.sid)});
$("main").addEventListener("keydown",async e=>{if(e.target.id!=="qadd")return;if(e.key==="ArrowDown")return sugDown(e,$("qsug"));if(e.key!=="Enter")return;e.preventDefault();const v=e.target.value;if(!v.trim())return;
  qaddKeep=true;e.target.value="";$("qprev").innerHTML="";$("qsug").innerHTML="";if(!await quickAdd(v)){e.target.value=v}});
/* Startseite: Ist der Filter „Verantwortlich“ aktiv, schalten die Knöpfe oben genau diesen Filter um (1.51) */
$("main").addEventListener("click",e=>{const b=e.target.closest("[data-hw]");if(!b)return;const v=b.dataset.hw;
  if(fwho.size){if(v==="__all")fwho.clear();else fwho.has(v)?fwho.delete(v):fwho.add(v)}else prefSet("hwho",v);render()});
$("q").oninput=render;
$("chips").onclick=e=>{const b=e.target.closest("button");if(!b)return;if("cw" in b.dataset){const v=b.dataset.cw;if(!v)fwho.clear();else fwho.has(v)?fwho.delete(v):fwho.add(v)}render()};
/* 1.58: vier Reiter. „Aufgaben“ öffnet Liste oder Board, je nachdem, was zuletzt gewählt war (Umschalter oben in der Ansicht) */
$("tabs").onclick=e=>{const bt=e.target.closest("button");let v=bt&&bt.dataset.v;if(!v)return;if(v==="list"&&prefGet("lbm")==="board"&&!isEasy())v="board";view=v;render()};
(function(){const s=$("splash");let seen=false;try{seen=sessionStorage.getItem("hp-start")}catch(e){}
  if(seen||reduced()){s.remove();return}
  try{sessionStorage.setItem("hp-start","1")}catch(e){}
  
  const close=()=>{s.classList.add("out");setTimeout(()=>s.remove(),700)};setTimeout(close,1100);s.onclick=close})();
init();
/* 1.54: Seitenleiste einklappen (iPad quer, Computer): schmale Symbolleiste, Wahl bleibt gespeichert */
{const set=on=>{document.documentElement.classList.toggle("mini",on);const b=$("sidetog");if(b){b.setAttribute("aria-label",on?"Seitenleiste ausklappen":"Seitenleiste einklappen");b.setAttribute("aria-pressed",on)}};
 let on=false;try{on=localStorage.getItem("haus-mini")==="1"}catch(_){}set(on);
 $("sidetog").onclick=()=>{on=!document.documentElement.classList.contains("mini");set(on);try{localStorage.setItem("haus-mini",on?"1":"0")}catch(_){}render()}}
/* 1.56: Ansichtswechsel zählen, langsame Darstellung (> 200 ms) für die Diagnose merken */
{const r0=render;let lastV=null;render=function(){const a=performance.now();r0.apply(this,arguments);const ms=Math.round(performance.now()-a);
  if(view!==lastV){lastV=view;CSTAT.ansichten[view]=(CSTAT.ansichten[view]||0)+1}
  if(document.visibilityState!=="hidden")sViewChange(view);if(ms>200){CSTAT.langsam++;clog("Darstellung langsam",{ansicht:view,ms,aufgaben:RAW.length})}}}
/* 1.57: Hinweis zur Nutzungsstatistik einmal nach dem Start (wenn Anmeldung und Einstellungen geladen sind) */
setTimeout(modeMaybe,2000);setTimeout(statMaybe,6000);setTimeout(statMaybe,15000);setTimeout(statMaybe,40000);
