"""Zwei Versionen (1.59): einmal fragen „Einfach oder Komplett?“, je Person umschaltbar; Einfach = Start, Liste, Kalender, schlankes Blatt."""
import datetime
from common import DESKTOP, IPAD, PHONE, Page, Server, task

T = datetime.date.today()
D = lambda n: str(T + datetime.timedelta(n))
SICHTBAR = "id=>{const e=document.getElementById(id);return !!e&&getComputedStyle(e).display!=='none'&&!!e.getClientRects().length}"


def seed(s):
    s.seed([task("a", "Fenster", D(0), D(1), proj="Haus", prio=1, tags=["Garten"], who="Lasse"), task("b", "Keller", D(2), D(3))])


def test_einmal_fragen_und_einfach(t, browser):
    with Server() as s:
        seed(s)
        p = Page(browser, s.url, PHONE, mode=None)
        p.pg.wait_for_selector("#dmode", timeout=6000)
        t.check("Beim ersten Öffnen: Einfach oder Komplett", p.js("[...document.querySelectorAll('#dmode [data-mode] b')].map(b=>b.textContent)") == ["Einfach", "Komplett"])
        t.check("Statistik-Frage wartet, bis diese beantwortet ist", not p.js("!!document.getElementById('dstat')"))
        p.pg.click("#dmode [data-mode=einfach]")
        p.pg.wait_for_timeout(400)
        tabs = p.js("[...document.querySelectorAll('#tabs button')].filter(b=>b.offsetParent).map(b=>b.textContent.trim())")
        t.check("Einfach: drei Reiter Start, Aufgaben, Kalender", tabs == ["Start", "Aufgaben", "Kalender"], tabs)
        p.pg.click("[data-v=list]")
        p.pg.wait_for_timeout(300)
        t.check("Aufgaben ohne Umschalter Liste | Board", not p.js("!!document.querySelector('[data-lbm]')"))
        p.pg.click("[data-v=cal]")
        p.pg.wait_for_timeout(300)
        t.check("Kalender nur Monat, kein Planen", not p.js("!!document.querySelector('[data-calm]')") and not p.js("!!document.querySelector('.plan')"))
        p.js("openDlg('a')")
        p.pg.wait_for_timeout(400)
        vis = {i: p.js(SICHTBAR, i) for i in ["f_title", "f_range", "f_whoseg", "f_stseg", "d_ck", "f_prseg", "f_proj", "f_tpick", "d_pl", "f_filesec", "f_ms"]}
        t.check("Schlankes Blatt: Titel, Datum, Person, Status, Checkliste sichtbar", all(vis[i] for i in ["f_title", "f_range", "f_whoseg", "f_stseg", "d_ck"]), vis)
        t.check("Ausgeblendet: Priorität, Projekt, Tags, Wiederholen/Abhängigkeiten, Dateien, Meilenstein",
                not any(vis[i] for i in ["f_prseg", "f_proj", "f_tpick", "d_pl", "f_filesec", "f_ms"]), vis)
        p.pg.fill("#f_title", "Fenster putzen")
        p.pg.click("#b_save")
        p.pg.wait_for_timeout(600)
        a = s.task("a")
        t.check("Speichern im schlanken Blatt behält ausgeblendete Werte", a["title"] == "Fenster putzen" and a["proj"] == "Haus" and a["prio"] == 1 and a["tags"] == ["Garten"], a)
        p.js("()=>{view='gantt';render()}")
        t.check("Zeitstrahl nicht erreichbar (fällt auf Liste zurück)", p.js("view") == "list")
        p.pg.reload()
        p.pg.wait_for_timeout(3000)
        t.check("Nie wieder gefragt", not p.js("!!document.getElementById('dmode')") and p.js("document.documentElement.classList.contains('easy')"))
        p.settings()
        t.check("Einstellungen: Version Einfach", "Einfach" in p.js("document.querySelector('[data-act=mode]').textContent"))
        p.pg.click("[data-act=mode]")
        p.pg.wait_for_timeout(300)
        p.pg.click("#dsh button:has-text('Komplett')")
        p.pg.wait_for_timeout(400)
        p.js("document.getElementById('dls').close()")
        tabs = p.js("[...document.querySelectorAll('#tabs button')].filter(b=>b.offsetParent).map(b=>b.textContent.trim())")
        t.check("Komplett: wieder vier Reiter", tabs == ["Start", "Aufgaben", "Zeitstrahl", "Kalender"], tabs)
        t.check("keine Skriptfehler", not p.errors, p.errors)
        p.close()


def test_einfach_auf_dem_ipad(t, browser):
    with Server() as s:
        seed(s)
        p = Page(browser, s.url, {**IPAD, "viewport": {"width": 1180, "height": 820}}, mode="einfach")
        side = p.js("[...document.querySelectorAll('.side #tabs button')].filter(b=>b.offsetParent).map(b=>b.dataset.v)")
        t.check("iPad quer, Seitenleiste: kein Zeitstrahl", side == ["home", "list", "cal"], side)
        p.pg.click("[data-v=list]")
        p.pg.wait_for_timeout(300)
        p.js("()=>{$('more').click()}")
        p.pg.wait_for_timeout(300)
        items = p.js("[...document.querySelectorAll('#pop button,.pop button,#dsh button')].map(b=>b.textContent).join('|')")
        t.check("Menü ohne Gruppieren", "Gruppieren" not in items, items)
        t.check("keine Skriptfehler", not p.errors, p.errors)
        p.close()
