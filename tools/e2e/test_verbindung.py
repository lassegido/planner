"""Verbindung (1.58.1): Nach einer Pause meldet die HA-App kurz 401. Kein Schreck-Hinweis in der Schonfrist, Änderungen gehen nicht verloren."""
import datetime
from common import PHONE, Page, Server, task

T = datetime.date.today()
D = lambda n: str(T + datetime.timedelta(n))


def test_kurzer_ausfall_ohne_datenverlust(t, browser):
    with Server() as s:
        s.seed([task("a", "Fenster putzen", D(0), D(0), who="Lasse")])
        aus = {"on": False}
        def route(r):
            if aus["on"]:
                return r.fulfill(status=401, body="401: Unauthorized")
            r.continue_()
        p = Page(browser, s.url, PHONE, setup=lambda pg: (pg.add_init_script("window.PLANNER_NET_GRACE=2500"), pg.route("**/api/task*", route)))
        p.pg.click("[data-v=list]")
        p.pg.wait_for_timeout(400)
        aus["on"] = True
        p.js("void setStatus(byId('a'),'done')")
        p.pg.wait_for_timeout(1000)
        note = p.js("document.getElementById('note').textContent")
        t.check("Schonfrist: kein „Keine Verbindung“, nur ruhiger Hinweis", "Keine Verbindung" not in note and "nachgereicht" in note, note)
        t.check("Änderung bleibt sichtbar und ist gemerkt", p.js("byId('a').status") == "done" and p.js("PEND.size") == 1)
        p.pg.wait_for_timeout(3500)
        note = p.js("document.getElementById('note').textContent")
        t.check("Nach der Schonfrist: Hinweis mit wartenden Änderungen und „Neu laden“", "Keine Verbindung" in note and "1 Änderung wartet" in note
                and p.js("!!document.getElementById('noteRe')"), note)
        t.check("Änderung wird nicht vom alten Stand überschrieben", p.js("byId('a').status") == "done")
        aus["on"] = False
        p.pg.wait_for_timeout(6500)
        t.check("Verbindung wieder da: Änderung nachgereicht, Hinweis weg", s.task("a")["status"] == "done" and p.js("PEND.size") == 0
                and p.js("document.getElementById('note').textContent") == "", (s.task("a")["status"], p.js("document.getElementById('note').textContent")))
        t.check("keine Skriptfehler", not p.errors, p.errors)
        p.close()


def test_gemerkte_aenderung_ueberlebt_neu_laden(t, browser):
    with Server() as s:
        s.seed([task("a", "Fenster putzen", D(0), D(0), who="Lasse")])
        aus = {"on": True}
        def route(r):
            if aus["on"] and r.request.method == "POST":
                return r.fulfill(status=401, body="401")
            r.continue_()
        p = Page(browser, s.url, PHONE, setup=lambda pg: pg.route("**/api/task", route))
        p.js("void setStatus(byId('a'),'doing')")
        p.pg.wait_for_timeout(800)
        aus["on"] = False
        p.pg.reload()
        p.pg.wait_for_timeout(2500)
        t.check("Nach Neuladen nachgereicht", s.task("a")["status"] == "doing", s.task("a")["status"])
        t.check("keine Skriptfehler", not p.errors, p.errors)
        p.close()
