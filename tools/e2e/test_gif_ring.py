"""Fortschrittsring mit Farbverlauf (1.60.2; der GIF-Teil entfiel mit 1.62)."""
import datetime, json
from common import PHONE, Page, Server, task

T = datetime.date.today()
D = lambda n: str(T + datetime.timedelta(n))
GIF = "https://media1.giphy.com/media/abc/200.webp"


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
