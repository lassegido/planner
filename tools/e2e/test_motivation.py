"""Startseite ohne Spielerei (1.62): kein Startbildschirm, keine Serie, keine Abzeichen, keine Sprüche, GIFs, kein Konfetti,
kein „BUSTED!“. Geblieben: Ring, was offen ist, erledigt diese Woche, Überblick mit „Gemeinsam diese Woche“."""
import datetime
from common import PHONE, Page, Server, task

T = datetime.date.today()
D = lambda n: str(T + datetime.timedelta(n))
ALS_LASSE = lambda pg: pg.add_init_script("try{localStorage.setItem('haus-me','Lasse')}catch(e){}")


def erledigt(tid, title, due, done, who="Lasse", actor="Lasse"):
    return task(tid, title, D(due), D(due), who=who, status="done",
                log=[{"t": D(done) + "T10:00", "a": actor, "k": "h", "x": "Status: Offen → Erledigt"}])


def daten():
    return [erledigt("a1", "Gestern", -1, -1), erledigt("a2", "Vorgestern", -2, -2), erledigt("a4", "Vor vier Tagen", -4, -4),
            erledigt("m1", "Melanies", -1, -1, who="Melanie", actor="iPhone von Melanie"),
            erledigt("g1", "Gemeinsam", -2, -2, who="Lasse, Melanie", actor="Alexa"),
            task("h1", "Heute fällig", D(0), D(0), who="Lasse")]


def test_startseite_sachlich(t, browser):
    with Server(settings={"giphy_key": "TestGiphyKey1234567890abcd"}) as s:
        s.seed(daten())
        calls = []
        p = Page(browser, s.url, PHONE, setup=lambda pg: (ALS_LASSE(pg), pg.route("https://api.giphy.com/**", lambda r: (calls.append(r.request.url), r.abort()))))
        t.check("Kein Startbildschirm", not p.js("!!document.getElementById('splash')"))
        p.pg.click("[data-v=home]")
        p.pg.wait_for_timeout(500)
        order = p.js("[...document.querySelector('.home').children].map(e=>e.className.split(' ')[0])")
        foot = p.js("[...document.querySelector('.hfoot').children].map(e=>e.className)")
        t.check("Reihenfolge: Tageskarte, Eingabe, Umschalter, Liste, unten nur der Überblick (zugeklappt)",
                [x for x in order if x != "hpick"] == ["hero", "qadd", "hseg", "pnl", "hfoot"] and len(foot) == 1 and "ovw" in foot[0]
                and p.js("!document.querySelector('.ovw').open"), (order, foot))
        t.check("Keine Serie, keine Abzeichen, kein Spruch, kein GIF",
                not p.js("!!document.querySelector('.hstreak,.bdx,.bdg,.hmeme,.meme,.gifbox,.mwhy')"))
        t.check("Keine GIPHY-Abfrage, auch mit Schlüssel", calls == [], calls)
        t.check("Erledigt diese Woche steht in der Karte", "diese Woche erledigt" in p.js("document.querySelector('.hero .hwk').textContent"))
        p.js("document.querySelector('.ovw').open=true")
        mon = T - datetime.timedelta(T.weekday())
        wk = [x for x in daten() if x["status"] == "done" and mon <= datetime.date.fromisoformat(x["log"][0]["t"][:10]) <= T]
        h = p.js("document.querySelector('.mot h3 em').textContent")
        t.check("Gemeinsame Woche zählt alle Erledigten seit Montag (%d)" % len(wk), h == "%d erledigt" % len(wk), h)
        leg = p.js("document.querySelector('.mot .wleg').textContent")
        if any(x["id"] == "m1" for x in wk):
            t.check("Anteil nach Verlauf: „iPhone von Melanie“ zählt für Melanie", "Melanie 1" in leg, leg)
        cmp_ = p.js("document.querySelector('.mot .wcmp').textContent")
        t.check("Vergleich zur Vorwoche ohne Punkt-Kette", "Letzte Woche" in cmp_ and " · " not in cmp_, cmp_)
        p.js("void setStatus(byId('h1'),'done')")
        p.pg.wait_for_timeout(700)
        t.check("Letzte Aufgabe des Tages: kein Konfetti, kein GIF, kein Glückwunsch-Feuerwerk",
                not p.js("!!document.querySelector('.confetti,.gifpop')") and "Alles für heute erledigt" not in (p.pg.text_content("#toast") or ""))
        t.check("Einstellungen ohne „Sprüche und GIFs“", (p.settings() or True) and not p.js("!!document.querySelector('[data-go=fun]')"))
        t.check("keine Skriptfehler", not p.errors, p.errors)
        p.close()
