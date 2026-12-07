/* Speicher: Server im Home-Assistant-Add-on (relative Pfade wegen Ingress) */
let rev=-1;
function prefGet(k){try{return localStorage.getItem("haus-"+k)}catch(e){return null}}
function prefSet(k,v){try{localStorage.setItem("haus-"+k,v)}catch(e){}if(typeof prefSync==="function")prefSync(k,v)}
let USER=null;
async function api(path,opt){opt=opt||{};if(opt.method&&opt.method!=="GET")opt={...opt,headers:{...(opt.headers||{}),"X-Planner":"1"}};const r=await fetch(path,opt).catch(e=>{CSTAT.fehler++;clog("Server nicht erreichbar",{pfad:path.split("?")[0]});throw e});if(r.status===409){CSTAT.konflikte++;clog("Speicherkonflikt, Code 409",{pfad:path.split("?")[0].replace(/[A-Za-z0-9_-]{12,}/,"‹id›")});const e=new Error("409");e.conflict=await r.json().catch(()=>({}));throw e}if(!r.ok){CSTAT.fehler++;clog(r.status===401?"Anmeldung abgelaufen, Code 401 (Home Assistant erneuert sie)":"Serverfehler "+r.status,{pfad:path.split("?")[0].replace(/[A-Za-z0-9_-]{12,}/,"‹id›")});throw new Error(r.status)}if(opt.method&&opt.method!=="GET")CSTAT.speichern++;return r.json()}
/* 1.58.1: Verbindung. Die Home-Assistant-App meldet nach längerer Pause kurz 401 (Ingress-Anmeldung abgelaufen, HA erneuert sie
   selbst nach etwa einer Minute). Darum: erst nach NET_GRACE ohne Verbindung einen Hinweis zeigen, solange schneller neu versuchen,
   und Änderungen nie verlieren – was nicht gespeichert werden konnte, liegt in PEND (auch im Browser gesichert) und wird nachgereicht. */
const NET_GRACE=window.PLANNER_NET_GRACE||45000;
let netFail=0,netRetry=null;
const PEND=new Map((()=>{try{return JSON.parse(localStorage.getItem("haus-pend")||"[]").map(t=>[t.id,t])}catch(_){return[]}})());
function pendSave(){try{localStorage.setItem("haus-pend",JSON.stringify([...PEND.values()]))}catch(_){}}
function netNote(){const n=$("note");if(!netFail){n.textContent=PEND.size?"Wird gespeichert …":"";return}
  if(Date.now()-netFail<NET_GRACE){n.textContent=PEND.size?"Verbindung wird wiederhergestellt – deine Änderungen werden nachgereicht.":"";return}
  n.innerHTML='Keine Verbindung zum Server'+(PEND.size?' – '+PEND.size+(PEND.size===1?' Änderung wartet':' Änderungen warten')+' und werden nachgereicht.':'.')+' <button type="button" class="btn ghost sm" id="noteRe">Neu laden</button>';
  $("noteRe").onclick=()=>location.reload()}
async function flushPend(){for(const t of[...PEND.values()]){
  try{await api("api/task",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(t)});PEND.delete(t.id)}
  catch(e){if(e.conflict){PEND.delete(t.id);const s=e.conflict.task;if(s)toast("„"+s.title+"“ wurde zwischenzeitlich geändert. Deine Änderung ist nicht gespeichert.",()=>saveTask({...t,v:s.v}),"Trotzdem speichern",10000)}else{pendSave();throw e}}}
  pendSave()}
async function pull(force){
  try{if(PEND.size){await flushPend();force=true}
    const j=await api("api/tasks"+(force?"":"?rev="+rev));
    if(netFail)clog("Verbindung wieder da",{sek:Math.round((Date.now()-netFail)/1000)});
    netFail=0;clearTimeout(netRetry);netRetry=null;netNote();
    if(j.version)$("ver").textContent="Add-on-Version "+j.version;
    haInfo=j.ha||null;
    if(j.tasks){const sg=a=>JSON.stringify(a.map(t=>{const {v,...r}=t;return r})),same=loaded&&sg(RAW)===sg(j.tasks)&&JSON.stringify(reg)===JSON.stringify(j.tags||[]);
      RAW=j.tasks;reg=j.tags||[];regLoaded=true;rev=j.rev;loaded=true;if(!same)render()}
  }catch(e){if(!netFail)netFail=Date.now();netNote();
    if(!netRetry)netRetry=setTimeout(()=>{netRetry=null;pull()},3000)}
}
async function saveTask(t,o){
  const i=RAW.findIndex(x=>x.id===t.id);i>=0?RAW[i]=t:RAW.push(t);render();depLater(t,o);
  try{await api("api/task",{method:"POST",headers:{"Content-Type":"application/json",...(o&&o.check?{"X-Check":"1"}:{})},body:JSON.stringify(t)});PEND.delete(t.id);pendSave()}
  catch(e){
    if(e.conflict&&e.conflict.task){const s=e.conflict.task,j=RAW.findIndex(x=>x.id===s.id);if(j>=0)RAW[j]=s;render();
      toast("„"+s.title+"“ wurde zwischenzeitlich geändert. Deine Änderung ist nicht gespeichert.",()=>saveTask({...t,v:s.v}),"Trotzdem speichern",10000);return}
    /* keine Verbindung: merken und nachreichen, nicht vom Server-Stand überschreiben lassen */
    PEND.set(t.id,t);pendSave();if(!netFail)netFail=Date.now();netNote();if(!netRetry)netRetry=setTimeout(()=>{netRetry=null;pull()},3000);return}
  pull(true);
}
async function delTask(id){
  RAW=RAW.filter(t=>t.id!==id).map(t=>({...t,deps:(t.deps||[]).filter(x=>x!==id)}));render();
  try{await api("api/task/"+id,{method:"DELETE"})}catch(e){$("note").textContent="Löschen fehlgeschlagen."}
  pull(true);
}
async function saveReg(l){
  reg=l;render();
  try{await api("api/tags",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({tags:l})})}
  catch(e){$("note").textContent="Tags speichern fehlgeschlagen."}
  pull(true);
}
async function saveMany(list){
  list.forEach(t=>{const i=RAW.findIndex(x=>x.id===t.id);i>=0?RAW[i]=t:RAW.push(t)});render();
  try{await api("api/import",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({tasks:list})})}
  catch(e){$("note").textContent="Speichern fehlgeschlagen."}
  pull(true);
}
const aiAvail=()=>!!(haInfo&&haInfo.ai);
async function aiJson(prompt,raw){const r=await api("api/ai",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({prompt,raw:!!raw})});if(!r.ok)throw new Error(r.error||"KI-Fehler");return r.data}
const PK=["theme","design","font","me","sort","glw","hwho","htile","fun","stat","mode","daily"];
function prefSync(k,v){if(!USER||!PK.includes(k))return;fetch("api/me",{method:"POST",headers:{"Content-Type":"application/json","X-Planner":"1"},body:JSON.stringify({[k]:v||""})}).catch(()=>{})}
async function initUser(){
  try{const r=await fetch("api/me",{cache:"no-store"}),j=await r.json();if(!j.user)return;USER=j.user;const sp=j.prefs||{};
    if(Object.keys(sp).length){PK.forEach(k=>{try{if(sp[k])localStorage.setItem("haus-"+k,sp[k]);else localStorage.removeItem("haus-"+k)}catch(_){}})}
    else{const up={};PK.forEach(k=>{const v=prefGet(k);if(v)up[k]=v});if(Object.keys(up).length)fetch("api/me",{method:"POST",headers:{"Content-Type":"application/json","X-Planner":"1"},body:JSON.stringify(up)}).catch(()=>{})}
    if(!prefGet("me")){const first=USER.split(/\s+/)[0].toLowerCase(),m=["Lasse","Melanie",...allWho()].find(n=>n.toLowerCase()===first);if(m){prefSet("me",m);prefSet("onb","1")}
      /* 1.61.5: Benutzer ohne Personenname, etwa „Tablet“ an der Wand, ist ein gemeinsames Gerät: nie fragen, immer alle zeigen */
      else prefSet("onb","1")}
    applyTheme();applyFont();render()}catch(_){}}
function init(){
  window.USER_P=initUser();
  pull(true);setInterval(()=>pull(),5000);
  document.addEventListener("visibilitychange",()=>{if(!document.hidden)pull()});
}

