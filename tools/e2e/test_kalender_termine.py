"""Termine aus dem Kalender (1.55): Kalenderzeichen, „alle“ ohne Zuständigen, Termine zuweisen in Planen, Einstellungen."""
import datetime
from common import IPAD, PHONE, Page, Server, task

T = datetime.date.today()
D = lambda n: str(T + datetime.timedelta(n))
CALS = {"ok": True, "days": 28, "last": "2026-11-30T08:40", "cals": [
    {"id": "calendar.familie", "name": "Familie", "on": True, "who": "", "err": "", "stat": {"found": 23, "tasks": 22, "skip": 1, "why": "x"}},
    {"id": "calendar.feiertage", "name": "Feiertage", "on": False, "who": "", "err": ""}]}


def ct(i, title, a, b, who="", tm=""):
    return task(i, title, a, b, who=who, tags=["Kalender", "Familie"], cal={"src": "calendar.familie", "name": "Familie", "end": b, "loc": "", "time": tm})


def seed(s):
    s.seed([ct("c1", "14:30 Kinderarzt U4", D(2), D(2), tm="14:30"), ct("c2", "Oma zu Besuch", D(5), D(7)), ct("c3", "Später", D(20), D(20)),
            ct("c4", "18:00 Elternabend", D(0), D(0), tm="18:00"), task("n1", "Babyalbum", D(0), D(0), who="Melanie")])


def setup(pg, posted):
    pg.add_init_script("try{localStorage.setItem('haus-me','Lasse');localStorage.setItem('haus-calm','plan')}catch(e){}")
    def cal(route):
        if route.request.method == "POST":
            posted.append(route.request.post_data_json)
            return route.fulfill(json={"ok": True, "changed": 0})
        route.fulfill(json=CALS)
    pg.route("**/api/calendars", cal)


def test_termine_anzeigen_und_zuweisen(t, browser):
    with Server() as s:
        seed(s)
        posted = []
        p = Page(browser, s.url, IPAD, setup=lambda pg: setup(pg, posted))
        p.pg.click("[data-v=home]")
        p.pg.wait_for_timeout(400)
        t.check("Start „Meine“ (Lasse): Termin ohne Zuständigen steht auch bei mir", p.js("!!document.querySelector('.hrow[data-id=c4]')"))
        meta = p.js("document.querySelector('.hrow[data-id=c4] .hs').textContent")
        t.check("Metazeile: Kalendername und „alle“, Tag „Kalender“ steckt im Zeichen", meta == "Familie · alle", meta)
        t.check("Kalenderzeichen vor dem Titel", p.js("!!document.querySelector('.hrow[data-id=c4] .cali')"))
        t.check("Melanies Aufgabe steht nicht bei Lasse", not p.js("!!document.querySelector('.hrow[data-id=n1]')"))
        p.js("(()=>{const b=[...document.querySelectorAll('[data-v=cal]')].find(x=>x.offsetParent);b&&b.click()})()")
        p.pg.wait_for_timeout(400)
        ids = p.js("[...document.querySelectorAll('.pasg')].map(x=>x.dataset.id)")
        t.check("Planen: „Termine zuweisen“ – nächste 14 Tage, nach Datum", ids == ["c4", "c1", "c2"], ids)
        t.check("Enge Karte: Uhrzeit in der Metazeile statt im Titel", p.js("[...document.querySelector('.pasg[data-id=c1] b').childNodes].filter(n=>n.nodeType===3).map(n=>n.textContent).join('')") == "Kinderarzt U4"
                and "14:30 Uhr" in p.js("document.querySelector('.pasg[data-id=c1] small').textContent"))
        p.pg.click(".pasg[data-id=c1] [data-w=Melanie]")
        p.pg.wait_for_timeout(600)
        t.check("Kürzel antippen weist zu (Server)", s.task("c1")["who"] == "Melanie", s.task("c1"))
        t.check("Danach nicht mehr in der Liste, Blatt nicht geöffnet", not p.js("!!document.querySelector('.pasg[data-id=c1]')") and not p.js("document.getElementById('dlg').open"))
        t.check("Herkunft bleibt beim Speichern aus der App erhalten", s.task("c1").get("cal", {}).get("src") == "calendar.familie")
        p.pg.click("#toast button")
        p.pg.wait_for_timeout(600)
        t.check("Rückgängig: wieder ohne Zuständigen", s.task("c1")["who"] == "")
        p.pg.click(".pasg[data-id=c2] .pct")
        p.pg.wait_for_timeout(400)
        t.check("Termin antippen öffnet ihn", p.js("document.getElementById('dlg').open") and p.js("f_title.value") == "Oma zu Besuch")
        p.js("document.getElementById('dlg').close()")
        t.check("keine Skriptfehler", not p.errors, p.errors)
        p.close()


def test_einstellungen_kalender(t, browser):
    with Server() as s:
        seed(s)
        posted = []
        p = Page(browser, s.url, PHONE, setup=lambda pg: setup(pg, posted))
        p.js("haInfo={...(haInfo||{}),api:true,cal:1};openSettings()")
        p.pg.wait_for_timeout(300)
        t.check("Einstellungen: Zeile „Kalender“ unter Home Assistant", "1 Kalender" in p.js("document.querySelector('[data-go=cal]').textContent"))
        p.pg.click("[data-go=cal]")
        p.pg.wait_for_timeout(400)
        rows = p.js("[...document.querySelectorAll('[data-set^=\"cal:\"]')].map(b=>b.textContent+(b.classList.contains('on')?'✓':''))")
        t.check("Kalender aus Home Assistant mit Auswahl und Zählung", rows == ["Familie23 Termine in 4 Wochen, 1 übersprungen✓", "Feiertage"], rows)
        t.check("Anleitung für Outlook und Remote Calendar", "Remote Calendar" in p.js("document.getElementById('s_body').textContent"))
        p.pg.click("[data-set='cal:calendar.feiertage']")
        p.pg.wait_for_timeout(400)
        t.check("Einschalten speichert die Auswahl", posted and posted[-1] == {"cal": {"calendar.feiertage": {"on": True, "who": ""}}}, posted)
        p.pg.click("[data-calw='calendar.familie']")
        p.pg.wait_for_timeout(300)
        p.pg.click("#dsh button:has-text('Melanie')")
        p.pg.wait_for_timeout(400)
        t.check("Zuständige Person je Kalender", posted[-1] == {"cal": {"calendar.familie": {"on": True, "who": "Melanie"}}}, posted[-1])
        t.check("keine Skriptfehler", not p.errors, p.errors)
        p.close()


def test_diagnose_bericht(t, browser):
    """1.56: Diagnose für Claude – Bericht ohne Inhalte, kopierbar."""
    with Server() as s:
        seed(s)
        p = Page(browser, s.url, PHONE)
        p.pg.click("[data-v=list]")
        p.pg.wait_for_timeout(200)
        p.pg.click("[data-lbm=board]")
        p.pg.wait_for_timeout(300)
        p.js("openSettings()")
        p.pg.wait_for_timeout(300)
        p.pg.click("[data-go=adv]")
        p.pg.wait_for_timeout(200)
        p.pg.click("[data-go=diag]")
        p.pg.wait_for_function("document.querySelector('.diagpre')", timeout=5000)
        txt = p.js("diagTxt")
        r = __import__("json").loads(txt)
        t.check("Bericht: Browser- und Server-Teil", "/" in r["browser"]["geraet"] and r["server"]["aufgaben"]["gesamt"] == 5, (r["browser"]["geraet"], r["server"].get("aufgaben")))
        t.check("Bericht: Ansichtswechsel gezählt", r["browser"]["zaehler"]["ansichten"].get("board", 0) >= 1, r["browser"]["zaehler"])
        bad = [w for w in ["Kinderarzt", "Oma", "Babyalbum", "Melanie", "Familie", "Elternabend"] if w in txt]
        t.check("Bericht ohne Titel, Namen, Kalendernamen", not bad, bad)
        p.pg.context.grant_permissions(["clipboard-read", "clipboard-write"])
        p.pg.click("[data-act=diagcopy]")
        p.pg.wait_for_timeout(300)
        t.check("Kopieren mit Bestätigung", "kopiert" in (p.pg.text_content("#toast") or ""))
        t.check("keine Skriptfehler", not p.errors, p.errors)
        p.close()
