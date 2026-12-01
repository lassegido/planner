/* 1.57: Nutzungsstatistik – nur mit Zustimmung (Einstellung „stat“, je Person, einmal gefragt). Gezählt wird, WAS benutzt wird:
   Ansicht und Verweildauer, Knopf (feste Kennung, nie Text aus Aufgaben), Art einer Änderung (z. B. „status:done“, „datum“).
   Keine Titel, Notizen, Namen, Tags oder Projekte. Wird gebündelt an api/usage geschickt (alle 20 s und beim Verlassen). */
const statOn=()=>prefGet("stat")==="1",statAddon=()=>!!haInfo&&!KIOSK;
let SQ=[],sFlushT=null,sView=null,sViewAt=0;const SID=Math.random().toString(16).slice(2,10);
function devId(){try{let v=localStorage.getItem("haus-dev");if(!v){v=[...crypto.getRandomValues(new Uint8Array(8))].map(b=>b.toString(16).padStart(2,"0")).join("");localStorage.setItem("haus-dev",v)}return v}catch(_){return""}}
const fKind=()=>innerWidth<700?"handy":innerWidth<1000?"tablet":"gross";
function track(k,n,o){if(!statOn()||!statAddon())return;SQ.push({k,n:String(n).replace(/[^\wäöüÄÖÜß .:=/+#‹›-]/g,"").slice(0,60)||"?",v:view,s:SID,g:devKind(),f:fKind(),...(o||{})});
  if(SQ.length>150)SQ.shift();if(!sFlushT)sFlushT=setTimeout(sFlush,20000)}
function sFlush(keep){clearTimeout(sFlushT);sFlushT=null;if(!SQ.length)return;const e=SQ.splice(0);
  fetch("api/usage",{method:"POST",keepalive:!!keep,headers:{"Content-Type":"application/json","X-Planner":"1"},body:JSON.stringify({e,dev:devId(),ok:statOn()})}).catch(()=>{})}
function sDwell(){if(sView&&sViewAt)track("dauer",sView,{ms:Math.round(performance.now()-sViewAt)});sView=null}
function sViewChange(v){if(v===sView)return;sDwell();sView=v;sViewAt=performance.now();track("ansicht",v)}
addEventListener("pagehide",()=>{sDwell();sFlush(true)});
document.addEventListener("visibilitychange",()=>{if(document.visibilityState==="hidden"){sDwell();sFlush(true)}else{sViewChange(view);track("sitzung","zurück")}});
/* Klicks: Name aus festen Kennungen der Oberfläche. Werte nur bei Attributen, deren Werte selbst Kennungen sind. */
const SATTR=[["data-a","filterchip",1],["data-fa","filter",1],["data-pasg","planen-zuweisen"],["data-pgrip","planen-griff"],["data-padd","planen-plus"],["data-pin","planen-eingabe"],
  ["data-planw","planen-wochen",1],["data-pnav","planen-blättern",1],["data-calm","kalender",1],["data-gm","zeitstrahl",1],["data-gtoday","zeitstrahl-heute"],["data-h","zeitstrahl-griff",1],
  ["data-hw","start-person"],["data-act","aktion",1],["data-go","einst",1],["data-set","einst-wert",2],["data-s","status",1],["data-v","tab",1]];
function clickName(e){
  const sh=e.target.closest("#dsh button");
  if(sh){const l=(sh.textContent||"").trim(),bad=new Set([...allWho(),...allTags(),...allProjs()].map(x=>x.toLowerCase()));
    return sh.classList.contains("cancel")?"menü:abbrechen":!l||l.length>32||bad.has(l.toLowerCase())||RAW.some(t=>t.title&&l.includes(t.title))?"menü:‹eintrag›":"menü:"+l}
  for(const[a,n,val]of SATTR){const el=e.target.closest("["+a+"]");if(el&&!(a==="data-v"&&el.closest("#tchips"))){const v=el.getAttribute(a)||"";return n+(val===1&&v?":"+v:val===2?":"+v.split(":")[0]:"")}}
  const ide=e.target.closest("[id]");const card=e.target.closest("[data-id]");
  if(card&&(!ide||card.contains(ide)||!card.contains(ide)&&ide.contains(card)))return"aufgabe:"+((card.className||"").split(" ")[0]||card.tagName.toLowerCase());
  return ide?"id:"+ide.id:null}
document.addEventListener("click",e=>{if(!statOn()||!statAddon())return;try{const n=clickName(e);if(n)track("klick",n)}catch(_){}},true);
/* Art einer Änderung an einer Aufgabe */
function sChange(o,n){if(!o)return"neu";const c=[];
  if(o.status!==n.status||!!o.fail!==!!n.fail)c.push("status:"+(n.fail?"nicht-geschafft":n.status));
  [["start","datum"],["end","datum"],["who","zuweisung"],["title","titel"],["notes","notiz"],["proj","projekt"],["prio","prio"],["ord","reihenfolge"],["del","papierkorb"],["arch","archiv"],["inbox","sammelkorb"],["ms","meilenstein"]]
    .forEach(([k,l])=>{if(JSON.stringify(o[k]??"")!==JSON.stringify(n[k]??"")&&!c.includes(l))c.push(l)});
  [["tags","tags"],["checklist","checkliste"],["deps","abhängigkeit"],["rec","wiederholung"],["files","dateien"]].forEach(([k,l])=>{if(JSON.stringify(o[k]||[])!==JSON.stringify(n[k]||[]))c.push(l)});
  return c.slice(0,3).join("+")||"ohne-änderung"}
{const s0=saveTask;saveTask=function(t,o){try{if(!(o&&o.sched))track("aktion",sChange(RAW.find(x=>x.id===t.id),t))}catch(_){}return s0.apply(this,arguments)}}
/* Einmal fragen (je Person; mit Home-Assistant-Anmeldung über alle Geräte), danach nur noch in den Einstellungen */
let statAsked=false;
function statMaybe(){if(statAsked||!statAddon()||!loaded||prefGet("stat")||document.querySelector("dialog[open]"))return;statAsked=true;
  const d=document.createElement("dialog");d.className="consent";d.id="dstat";
  d.innerHTML=`<h2>Kurzer Hinweis</h2><p>Damit wir den Planner einfacher machen können, würde er gern mitzählen, <b>welche Ansichten und Knöpfe</b> du benutzt und wie lange – <b>ohne Inhalte</b>: keine Titel, Notizen, Namen oder Termine.</p><p>Du kannst das jederzeit in den Einstellungen ändern.</p><div class="cbtn"><button type="button" class="btn ghost" data-st="0">Nein danke</button><button type="button" class="btn" data-st="1">Einverstanden</button></div>`;
  document.body.appendChild(d);d.showModal();
  d.onclick=e=>{const b=e.target.closest("[data-st]");if(!b)return;prefSet("stat",b.dataset.st);d.close();d.remove();if(b.dataset.st==="1"){track("sitzung","zustimmung");sViewChange(view)}toast(b.dataset.st==="1"?"Danke! Änderbar unter Einstellungen.":"Alles klar, es wird nichts gezählt.")};
  d.addEventListener("cancel",e=>e.preventDefault())}
async function statSet(on){prefSet("stat",on?"1":"0");if(on){track("sitzung","zustimmung");sViewChange(view)}
  else{SQ=[];try{await api("api/usage",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({clear:true,dev:devId()})})}catch(_){}}}
/* 1.59: einmal fragen, welche Version die Person möchte (vor der Statistik-Frage) */
let modeAsked=false;
function modeMaybe(){if(modeAsked||KIOSK||!loaded||prefGet("mode")||document.querySelector("dialog[open]"))return;modeAsked=true;
  const d=document.createElement("dialog");d.className="consent modeask";d.id="dmode";
  d.innerHTML=`<h2>Wie viel Planner darf es sein?</h2><p>Du kannst jederzeit in den Einstellungen wechseln. Die Aufgaben sind in beiden Versionen dieselben.</p>
  <button type="button" class="mopt" data-mode="einfach"><b>Einfach</b><span>Start, Liste und Kalender. Aufgaben mit Datum, Person, Status, Notiz und Checkliste.</span></button>
  <button type="button" class="mopt" data-mode="komplett"><b>Komplett</b><span>Alles: Board, Zeitstrahl mit Abhängigkeiten, Planen, Projekte, Prioritäten, Wiederholungen.</span></button>`;
  document.body.appendChild(d);d.showModal();
  d.onclick=e=>{const b=e.target.closest("[data-mode]");if(!b)return;prefSet("mode",b.dataset.mode);d.close();d.remove();track("aktion","version:"+b.dataset.mode);render();toast("Version „"+(b.dataset.mode==="einfach"?"Einfach":"Komplett")+"“ – änderbar unter Einstellungen.");setTimeout(statMaybe,1500)};
  d.addEventListener("cancel",e=>e.preventDefault())}
