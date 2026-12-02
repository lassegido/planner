"""Nutzungsstatistik (1.57) und gespeicherte Filter: einmal fragen, nur mit Zustimmung zählen, ohne Inhalte, CSV; Filter bleiben je Gerät."""
import datetime, json
from common import DESKTOP, IPAD, PHONE, Page, Server, task

T = datetime.date.today()
D = lambda n: str(T + datetime.timedelta(n))
GEHEIM = ["Kinderzimmer", "Babyalbum", "Melanie", "Lasse", "Baby", "Haus"]


def seed(s):
    s.seed([task("a", "Babyalbum", D(0), D(2), proj="Baby", who="Melanie", tags=["Familie"]),
            task("b", "Kinderzimmer streichen", D(1), D(4), proj="Haus", who="Lasse")])


def usage(s):
    try:
        return [json.loads(l) for l in open(s.dir + "/d/usage.jsonl", encoding="utf-8")]
    except OSError:
        return []


def test_einmal_fragen_und_zaehlen(t, browser):
    with Server() as s:
        seed(s)
        p = Page(browser, s.url, IPAD, stat=None)
        p.pg.wait_for_selector("#dstat", timeout=6000)
        t.check("Beim ersten Öffnen: Hinweis mit zwei Möglichkeiten", p.js("[...document.querySelectorAll('#dstat [data-st]')].map(b=>b.textContent)") == ["Nein danke", "Einverstanden"])
        p.pg.click("#dstat [data-st='1']")
        p.pg.wait_for_timeout(300)
        t.check("Zustimmung gespeichert", p.js("prefGet('stat')") == "1")
        p.pg.click("[data-v=gantt]")
        p.pg.wait_for_timeout(400)
        p.pg.click("[data-gm=week]")
        p.js("void setStatus(byId('b'),'done')")
        p.pg.wait_for_timeout(300)
        p.js("()=>{taskMenu('a')}")
        p.pg.wait_for_timeout(300)
        p.pg.keyboard.press("Escape")
        p.js("sFlush()")
        p.pg.wait_for_timeout(600)
        rows = usage(s)
        names = [r["k"] + ":" + r["n"] for r in rows]
        t.check("Gezählt: Ansicht, Knopf, Art der Änderung", "ansicht:gantt" in names and "klick:zeitstrahl:week" in names and "aktion:status:done" in names, names)
        t.check("Person als Kürzel, Gerätetyp, Sitzung", all(r["p"].startswith(("Person#", "Geraet#")) and r.get("s") for r in rows), rows[:2])
        raw = open(s.dir + "/d/usage.jsonl", encoding="utf-8").read()
        t.check("Keine Titel, Namen, Projekte, Tags in den Daten", not [g for g in GEHEIM if g in raw], [g for g in GEHEIM if g in raw])
        p.pg.reload()
        p.pg.wait_for_timeout(4000)
        t.check("Danach nie wieder gefragt", not p.js("!!document.getElementById('dstat')"))
        csv = p.js("fetch('api/usage.csv').then(r=>r.text())")
        t.check("CSV-Datensatz mit Kopfzeile", csv.startswith("t;p;g;s;k;n;v;f;ms") and csv.count("\n") >= 4)
        p.settings()
        t.check("Einstellungen: Nutzungsstatistik als Schalter, an", p.js("document.querySelector('[data-act=stat]').getAttribute('aria-checked')") == "true")
        p.pg.click("[data-act=stat]")
        p.pg.wait_for_timeout(600)
        t.check("Ausschalten löscht die eigenen Einträge", usage(s) == [] and p.js("prefGet('stat')") == "0", len(usage(s)))
        p.js("document.getElementById('dls').close()")
        p.pg.click("[data-v=list]")
        p.js("sFlush()")
        p.pg.wait_for_timeout(500)
        t.check("Aus: nichts mehr gezählt", usage(s) == [])
        t.check("keine Skriptfehler", not p.errors, p.errors)
        p.close()


def test_ablehnen(t, browser):
    with Server() as s:
        seed(s)
        p = Page(browser, s.url, PHONE, stat=None)
        p.pg.wait_for_selector("#dstat", timeout=6000)
        p.pg.click("#dstat [data-st='0']")
        p.pg.click("[data-v=list]")
        p.js("sFlush()")
        # auch ein Versuch ohne Zustimmung wird vom Server verworfen
        r = p.js("fetch('api/usage',{method:'POST',headers:{'Content-Type':'application/json','X-Planner':'1'},body:JSON.stringify({e:[{k:'klick',n:'x'}],dev:'0123456789abcdef'})}).then(r=>r.json())")
        p.pg.wait_for_timeout(400)
        t.check("Abgelehnt: nichts gespeichert, Server verwirft ohne Zustimmung", usage(s) == [] and r["n"] == 0, r)
        t.check("Kein Hinweis mehr", p.js("prefGet('stat')") == "0" and not p.js("!!document.getElementById('dstat')"))
        t.check("keine Skriptfehler", not p.errors, p.errors)
        p.close()


def test_filter_bleiben_auf_dem_geraet(t, browser):
    with Server() as s:
        seed(s)
        p = Page(browser, s.url, DESKTOP)
        p.pg.click("[data-v=gantt]")
        p.pg.wait_for_timeout(300)
        p.js("fToggle('p','Baby');fToggle('w','Melanie');render()")
        p.pg.wait_for_timeout(300)
        p.pg.reload()
        p.pg.wait_for_timeout(1200)
        t.check("Nach Neuladen: Filter noch gesetzt", p.js("[...fprojs]") == ["Baby"] and p.js("[...fwho]") == ["Melanie"])
        p.pg.click("[data-v=gantt]")
        p.pg.wait_for_timeout(400)
        t.check("Zeitstrahl zeigt nur Gefiltertes", p.js("[...document.querySelectorAll('.gl .gr[data-id]')].map(r=>r.dataset.id)") == ["a"])
        t.check("Ein Knopf „Filter entfernen“", p.js("!!document.querySelector('#tchips .tclr')"))
        p.pg.click("#tchips .tclr")
        p.pg.wait_for_timeout(300)
        p.pg.reload()
        p.pg.wait_for_timeout(1200)
        t.check("Entfernt bleibt entfernt", p.js("fCount()") == 0)
        q = Page(browser, s.url, PHONE)
        t.check("Anderes Gerät: eigene Filter (leer)", q.js("fCount()") == 0)
        q.close()
        t.check("keine Skriptfehler", not p.errors, p.errors)
        p.close()
