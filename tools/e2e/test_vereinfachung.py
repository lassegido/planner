"""Vereinfachung (1.58): vier Reiter, „Aufgaben“ mit Umschalter Liste | Board (gemerkt), Zoom hinter der Lupe, Startseite unten eine Zeile."""
import datetime
from common import DESKTOP, IPAD, PHONE, Page, Server, task

T = datetime.date.today()
D = lambda n: str(T + datetime.timedelta(n))


def test_vier_reiter_und_umschalter(t, browser):
    with Server() as s:
        s.seed([task("a", "Fenster", D(0), D(1)), task("b", "Keller", D(2), D(3), status="doing")])
        for dev in (PHONE, IPAD):
            p = Page(browser, s.url, dev)
            tabs = p.js("[...document.querySelectorAll('#tabs button')].map(b=>b.textContent.trim())")
            t.check("Vier Reiter: Start, Aufgaben, Zeitstrahl, Kalender", tabs == ["Start", "Aufgaben", "Zeitstrahl", "Kalender"], tabs)
            p.pg.click("[data-v=list]")
            p.pg.wait_for_timeout(300)
            t.check("Aufgaben öffnet die Liste mit Umschalter", p.js("view") == "list" and p.js("[...document.querySelectorAll('[data-lbm]')].map(b=>b.textContent)") == ["Liste", "Board"])
            p.pg.click("[data-lbm=board]")
            p.pg.wait_for_timeout(300)
            t.check("Umschalter zeigt das Board, Reiter bleibt markiert", p.js("view") == "board" and p.js("!!document.querySelector('.board')")
                    and p.js("document.querySelector('#tabs .on').dataset.v") == "list")
            p.pg.click("[data-v=home]")
            p.pg.wait_for_timeout(200)
            p.pg.click("[data-v=list]")
            p.pg.wait_for_timeout(300)
            t.check("Wahl wird gemerkt: Aufgaben öffnet wieder das Board", p.js("view") == "board")
            p.pg.click("[data-lbm=list]")
            p.pg.wait_for_timeout(200)
            t.check("Zurück zur Liste", p.js("view") == "list" and p.js("prefGet('lbm')") == "list")
            t.check("keine Skriptfehler", not p.errors, p.errors)
            p.close()


def test_startseite_unten_eine_zeile(t, browser):
    with Server() as s:
        s.seed([task("a", "Fenster", D(0), D(0))])
        p = Page(browser, s.url, IPAD)
        p.pg.click("[data-v=home]")
        p.pg.wait_for_timeout(400)
        y = p.js("[...document.querySelectorAll('.hfoot>details')].map(d=>Math.round(d.getBoundingClientRect().top))")
        t.check("Abzeichen und Überblick nebeneinander", len(y) == 2 and abs(y[0] - y[1]) < 4, y)
        p.pg.click(".hfoot .ovw summary")
        p.pg.wait_for_timeout(300)
        t.check("Aufgeklappt: volle Breite", p.js("document.querySelector('.hfoot .ovw').getBoundingClientRect().width") > p.js("document.querySelector('.hfoot').getBoundingClientRect().width") - 4)
        t.check("keine Skriptfehler", not p.errors, p.errors)
        p.close()
