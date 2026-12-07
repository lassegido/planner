"""Gemeinsames Gerät (1.61.5): Ein Home-Assistant-Benutzer ohne Personennamen (z. B. „Tablet“ an der Wand) wird nie gefragt,
wer das Gerät nutzt, und sieht alle Aufgaben."""
from common import PHONE, Page, Server, task

TABLET = {"X-Remote-User-Id": "tablet0001", "X-Remote-User-Display-Name": "Tablet"}


def test_tablet_fragt_nicht(t, browser):
    with Server(TRUST_USER_HEADERS=1) as s:
        s.seed([task("a", "Für Lasse", "2026-12-02", "2026-12-02", who="Lasse"), task("b", "Für Melanie", "2026-12-02", "2026-12-02", who="Melanie")])
        p = Page(browser, s.url, PHONE, onboarded=False, headers=TABLET)
        p.pg.wait_for_function("USER!==null", timeout=5000)
        p.pg.wait_for_timeout(2200)
        t.check("Tablet wird erkannt", p.js("USER") == "Tablet")
        t.check("Kein Willkommensblatt auf dem gemeinsamen Gerät", "Wer nutzt" not in (p.js("document.getElementById('dsh').open?document.getElementById('dsh').textContent:''") or ""), p.js("document.getElementById('dsh').textContent"))
        t.check("Keine Person gesetzt (= alle)", p.js("prefGet('me')") in ("", None))
        t.check("keine Skriptfehler", not p.errors, p.errors)
        p.close()
        # Zweiter Start: wieder keine Frage
        p = Page(browser, s.url, PHONE, onboarded=False, headers=TABLET)
        p.pg.wait_for_timeout(2200)
        t.check("Auch beim nächsten Öffnen keine Frage", not p.js("document.getElementById('dsh').open"))
        p.close()
