"""Tägliche Aufgaben aus (1.60, Standard): Start zeigt die Woche, Termine und Projekte; umschaltbar; tägliche Wiederholungen beenden."""
import datetime
from common import IPAD, PHONE, Page, Server, task

T = datetime.date.today()
D = lambda n: str(T + datetime.timedelta(n))
MON = T - datetime.timedelta(T.weekday())
SUN = MON + datetime.timedelta(6)
ALS_LASSE = lambda pg: pg.add_init_script("try{localStorage.setItem('haus-me','Lasse');localStorage.setItem('haus-hwho','__all')}catch(e){}")


def seed(s):
    s.seed([task("w1", "Garage aufräumen", str(MON), str(SUN), proj="Haus", who="Lasse"),
            task("w2", "Steuer", D(-3), D(-2), who="Lasse"),
            task("w3", "Erledigt diese Woche", str(MON), str(MON), proj="Haus", status="done",
                 log=[{"t": str(MON) + "T09:00", "a": "Lasse", "k": "h", "x": "Status: Offen → Erledigt"}]),
            task("n1", "Nächsten Monat", D(40), D(45), proj="Baby"),
            task("c1", "14:30 Kinderarzt", D(3), D(3), tags=["Kalender", "Familie"], cal={"src": "calendar.familie", "name": "Familie", "end": D(3) + "T15:00", "loc": "", "time": "14:30"}),
            task("d1", "Müll rausbringen", D(0), D(0), rec={"n": 1, "u": "d"}, who="Lasse"),
            task("d2", "Wäsche", D(0), D(0), rec={"n": 1, "u": "w", "wd": [1, 2, 3, 4, 5]})])


def test_standard_woche_statt_tag(t, browser):
    with Server() as s:
        seed(s)
        p = Page(browser, s.url, PHONE, daily=None, setup=ALS_LASSE)
        p.pg.click("[data-v=home]")
        p.pg.wait_for_timeout(500)
        hh = p.js("document.querySelector('.hero .hh').textContent")
        open_ = 4 + (1 if MON <= T <= SUN else 0)  # w1, w2 (überfällig), d1, d2 offen in dieser Woche; w3 erledigt
        t.check("Standard aus: Ring zeigt die Woche", hh.endswith("diese Woche") and hh.startswith("1 von"), hh)
        sub = p.js("document.querySelector('.hero .hsub').textContent")
        t.check("Zeile darunter: bis Sonntag, überfällig, nächster Termin", "bis Sonntag" in sub and "überfällig" in sub and "Nächster Termin" in sub and "14:30" in sub, sub)
        t.check("Keine Tages-Serie", not p.js("!!document.querySelector('.hero .hstreak')"))
        tabs = p.js("[...document.querySelectorAll('.hseg [data-ht]')].map(b=>b.dataset.ht)")
        t.check("Umschalter: Diese Woche, Termine, In Arbeit, Überfällig", tabs == ["woche", "termine", "doing", "late"], tabs)
        t.check("Termin-Aufgabe zählt nicht im Ring, steht unter Termine",
                "c1" not in p.js("[...document.querySelectorAll('.hlist .hrow')].map(r=>r.dataset.id)"))
        p.pg.click(".hseg [data-ht=termine]")
        p.pg.wait_for_timeout(300)
        t.check("Termine: Kalender der nächsten 14 Tage", p.js("[...document.querySelectorAll('.hlist .hrow')].map(r=>r.dataset.id)") == ["c1"])
        t.check("Projekte sichtbar unter der Liste", p.js("[...document.querySelectorAll('.hproj .prg span')].map(x=>x.textContent)") == ["Baby", "Haus"]
                or p.js("[...document.querySelectorAll('.hproj .prg span')].map(x=>x.textContent)") == ["Haus", "Baby"])
        t.check("Eingabe-Beispiel ohne Alltagsaufgabe", "Garage aufräumen" in p.js("document.getElementById('qadd').placeholder"))
        t.check("keine Skriptfehler", not p.errors, p.errors)
        p.close()


def test_umschalten_und_taegliche_beenden(t, browser):
    with Server() as s:
        seed(s)
        p = Page(browser, s.url, IPAD, daily=None, setup=ALS_LASSE)
        p.settings()
        t.check("Einstellungen: Tägliche Aufgaben Nein", "Nein" in p.js("document.querySelector('[data-act=daily]').textContent"))
        p.pg.click("[data-act=daily]")
        p.pg.wait_for_timeout(300)
        p.pg.click("#dsh button:has-text('Ja')")
        p.pg.wait_for_timeout(400)
        p.js("document.getElementById('dls').close()")
        p.pg.click("[data-v=home]")
        p.pg.wait_for_timeout(400)
        t.check("Ja: wieder Tagesansicht mit Heute/Morgen und Serie", p.js("[...document.querySelectorAll('.hseg [data-ht]')].map(b=>b.dataset.ht)")[:2] == ["heute", "morgen"]
                and p.js("!!document.querySelector('.hero .hstreak')"))
        p.settings()
        p.pg.click("[data-act=daily]")
        p.pg.wait_for_timeout(300)
        p.pg.click("#dsh button:has-text('Nein')")
        p.pg.wait_for_timeout(500)
        q = p.js("document.querySelector('#dsh .sht')?.textContent||''")
        t.check("Beim Ausschalten: Angebot, tägliche Wiederholungen zu beenden (täglich und werktags)", "2 Aufgaben wiederholen sich täglich" in q, q)
        p.pg.click("#dsh button:has-text('Beenden und archivieren')")
        p.pg.wait_for_timeout(700)
        d1, d2 = s.task("d1"), s.task("d2")
        t.check("Beendet und im Archiv, Aufgabe selbst bleibt", d1.get("arch") and not d1.get("rec") and d2.get("arch") and not d2.get("rec"), (d1, d2))
        t.check("Andere Aufgaben unberührt", not s.task("w1").get("arch") and s.task("c1").get("cal"))
        t.check("keine Skriptfehler", not p.errors, p.errors)
        p.close()
