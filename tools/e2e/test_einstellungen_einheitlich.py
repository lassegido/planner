"""Einstellungen einheitlich (1.60.1): Pfeil nur, wenn die Zeile woandershin führt; Aktionen in Akzentfarbe ohne Pfeil;
reine Anzeige ist kein Knopf; an/aus immer als Schalter (keine Auswahl „An“/„Aus“)."""
from common import PHONE, Page, Server, task

PAGES = ["main", "adv", "fun", "diag", "ki", "alexa", "show", "rem", "remd", "cal", "theme", "des", "font"]
PRUEF = """()=>[...document.querySelectorAll('#s_body .srow')].map(r=>{
  const btn=r.tagName==='BUTTON',attrs=[...r.attributes].map(a=>a.name).filter(n=>n.startsWith('data-')),chev=!!r.querySelector('.chev'),
    go=attrs.some(n=>['data-go','data-calw','data-nw'].includes(n))||['mode','daily','open'].includes(r.dataset.act);
  const txt=(r.querySelector('span')||r).textContent.trim();
  let f='';
  if(btn&&!attrs.length)f='Knopf ohne Funktion';
  else if(!btn&&chev)f='Anzeige mit Pfeil';
  else if(btn&&!r.classList.contains('opt')&&!r.classList.contains('tog')&&go!==chev)f=go?'führt woandershin, aber ohne Pfeil':'Aktion mit Pfeil';
  else if(r.classList.contains('opt')&&/^(An|Aus)$/.test(txt))f='An/Aus als Auswahl statt Schalter';
  else if(r.classList.contains('tog')&&!r.querySelector('.swi'))f='Schalter ohne Schalter';
  return f?txt+': '+f:''}).filter(Boolean)"""


def test_zeilen_einheitlich(t, browser):
    with Server() as s:
        s.seed([task("a", "X", "2026-12-02", "2026-12-02", status="done")])
        p = Page(browser, s.url, PHONE, stat="1")
        p.js("()=>{haInfo={...(haInfo||{}),api:true,cal:1,notify:['mobile_app_x'],time:'08:00',sensors:true,alexa:true}}")
        p.settings()
        fehler = []
        for pg in PAGES:
            p.js("x=>{sPage=x;drawSettings()}", pg)
            p.pg.wait_for_timeout(150)
            fehler += ["%s · %s" % (pg, f) for f in p.js(PRUEF)]
        t.check("Alle Einstellungsseiten folgen derselben Regel", not fehler, fehler)
        p.js("x=>{sPage=x;drawSettings()}", "main")
        p.pg.click("[data-act=stat]")
        p.pg.wait_for_timeout(500)
        t.check("Schalter schaltet um", p.js("document.querySelector('[data-act=stat]').getAttribute('aria-checked')") == "false")
        t.check("keine Skriptfehler", not p.errors, p.errors)
        p.close()
