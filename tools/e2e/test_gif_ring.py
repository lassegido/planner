"""1.60.2: GIF kommt nach einem gescheiterten ersten Abruf doch noch; Fortschrittsring mit Farbverlauf."""
import datetime, json
from common import PHONE, Page, Server, task

T = datetime.date.today()
D = lambda n: str(T + datetime.timedelta(n))
GIF = "https://media1.giphy.com/media/abc/200.webp"


def test_gif_nach_fehlschlag(t, browser):
    with Server() as s:
        s.seed([task("a", "Fenster", D(-2), D(-2), who="Lasse"), task("b", "Keller", D(0), D(0), who="Lasse")])
        n = {"get": 0}
        def gif(r):
            if r.request.method == "GET":
                n["get"] += 1
                if n["get"] == 1:  # wie beim Neustart von Home Assistant
                    return r.fulfill(status=502, body="Bad Gateway")
                return r.fulfill(json={"day": str(T), "by": {k: {"url": GIF, "name": "Test", "term": "lets do this", "title": "Lets Go"} for k in ("late", "start", "good", "done", "fast", "streak")}})
            r.continue_()
        p = Page(browser, s.url, PHONE, setup=lambda pg: (pg.add_init_script("window.PLANNER_GIF_RETRY=800;localStorage.setItem('haus-me','Lasse')"),
                 pg.add_init_script("window.__g=1"), pg.route("**/api/gif", gif)))
        p.js("()=>{haInfo={...(haInfo||{}),giphy:'k'};view='home';render()}")
        p.pg.wait_for_timeout(2500)
        t.check("Erster Abruf scheitert, zweiter klappt: GIF ist da", p.js("!!document.querySelector('.hero .gifbox img')") and n["get"] >= 2, n)
        t.check("keine Skriptfehler", not p.errors, p.errors)
        p.close()


def test_ring_mit_verlauf(t, browser):
    with Server() as s:
        s.seed([task("t%d" % i, "A%d" % i, D(0), D(0), who="Lasse", status="done" if i < 3 else "todo") for i in range(4)])
        p = Page(browser, s.url, PHONE, setup=lambda pg: pg.add_init_script("localStorage.setItem('haus-me','Lasse')"))
        p.pg.click("[data-v=home]")
        p.pg.wait_for_timeout(1600)
        bg = p.js("getComputedStyle(document.querySelector('.hero .rcone')).backgroundImage")
        t.check("Ring als Verlauf entlang des Bogens (conic-gradient)", bg.startswith("conic-gradient"), bg[:80])
        t.check("Füllstand 75 %", p.js("document.querySelector('.hero .rcone').dataset.p") == "75")
        t.check("Leuchtendes Ende vorhanden", p.js("!!document.querySelector('.hero .rcone .rcap1')"))
        t.check("keine Skriptfehler", not p.errors, p.errors)
        p.close()
