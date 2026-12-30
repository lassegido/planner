#!/usr/bin/env python3
"""Abstände, Schriftgrößen und Rundungen des Planners auf ein festes System bringen (1.65, 30.12., Lasse: „Abstände von Texten,
Boxen, Schaltern … sollen einer Logik entsprechen, auch Absätze und Zeilenabstände, dynamisch auf Handy, iPad und künftigen
Geräten, für alle Seiten, Fenster und Dashboards“). Gleiche Stufen wie im Home Assistant (tools/abstaende.py dort).

Vorher: 42 Innenabstände, 25 Lückenmaße, 43 Schriftgrößen, 26 Rundungen. Nachher: Abstandsreihe auf dem 4-px-Raster
(2 4 6 8 12 16 20 24 32 40 48 64 px), acht Schriftstufen (12 13 15 17 20 24 28 34 px), Rundungen 4 8 12 16 24 32 px.
Alles in rem: die Grundschrift (html, 15–17 px je nach Breite) macht das System dynamisch für Handy, iPad und Desktop.

Ausnahmen bleiben fest: Werte in px (z. B. 16px in Eingabefeldern gegen das Zoomen in iOS, Haarlinien), em-Angaben,
calc/clamp/max und alles in der Systemschicht. Aufruf: python3 tools/abstaende.py [--pruefen]
"""
import re
import sys
from pathlib import Path

DATEI = Path(__file__).resolve().parent.parent / "src" / "style.css"
REIHE = [2, 4, 6, 8, 12, 16, 20, 24, 32, 40, 48, 64]
SCHRIFT = {"fuss": 12, "hinweis": 13, "text": 15, "zeile": 17, "abschnitt": 20, "titel": 24, "gross": 28, "seite": 34}
RUND = [4, 8, 12, 16, 24, 32]
MARKE = "/* ── Gestaltungssystem-Ende ── */"
SCHICHT = """/* ── Gestaltungssystem (1.65, 30.12., wie im Home Assistant): Abstände auf dem 4-px-Raster, feste Schriftstufen, feste Rundungen.
   Alles in rem, damit es mit der Grundschrift (15–17 px je nach Breite) mitwächst. Nähe-Regel: was zusammengehört, steht enger.
   Neue feste rem-Werte stellt tools/abstaende.py um; tools/check.py meldet sie. ── */
:root{%s
  %s
  %s}
%s
""".rstrip("\n")


def rem(px: float) -> str:
    return f"{px / 16:g}rem".replace("0.", ".")


def schicht() -> str:
    abst = "".join(f"--abst-{b}:{rem(b)};" for b in REIHE)
    schrift = "".join(f"--schrift-{k}:{'max(12px,.75rem)' if k == 'fuss' else rem(v)};" for k, v in SCHRIFT.items())
    rund = "".join(f"--rund-{r}:{rem(r)};" for r in RUND)
    return SCHICHT % (abst, schrift, rund, MARKE)


def naechste(px: float, stufen: list[int]) -> int:
    return min(stufen, key=lambda s: (abs(s - px), -s))


def ersetzen(text: str) -> tuple[str, dict]:
    z = {"abstand": 0, "schrift": 0, "rund": 0}
    teile = text.split(MARKE)
    kopf, rest = (teile[0] + MARKE, teile[1]) if len(teile) == 2 else ("", text)

    def werte(wert: str, f) -> str:
        if re.search(r"\b(calc|clamp|max|min|var)\(", wert):
            return wert
        return re.sub(r"(?<![\w.(-])(-?)(\d*\.?\d+)rem\b", f, wert)

    def abst(m: re.Match) -> str:
        eig, wert = m.group(1), m.group(2)
        def f(mm: re.Match) -> str:
            px = float(mm.group(2)) * 16
            if px < 1.5 or px > 72:
                return mm.group(0)
            v = f"var(--abst-{naechste(px, REIHE)})"
            return f"calc(-1 * {v})" if mm.group(1) == "-" else v
        neu = werte(wert, f)
        if neu != wert: z["abstand"] += 1
        return f"{eig}:{neu}"

    def schrift(m: re.Match) -> str:
        wert = m.group(1)
        mm = re.fullmatch(r"\s*(\d*\.?\d+)rem\s*", wert)
        if not mm:
            return m.group(0)
        px = float(mm.group(1)) * 16
        if px > 40:
            return m.group(0)
        stufe = naechste(max(px, 12), list(SCHRIFT.values()))
        name = next(k for k, v in SCHRIFT.items() if v == stufe)
        z["schrift"] += 1
        return f"font-size:var(--schrift-{name})"

    def rund(m: re.Match) -> str:
        wert = m.group(1)
        def f(mm: re.Match) -> str:
            px = float(mm.group(2)) * 16
            if px > 40:
                return mm.group(0)
            return f"var(--rund-{naechste(px, RUND)})"
        neu = werte(wert, f)
        if neu != wert: z["rund"] += 1
        return f"border-radius:{neu}"

    eig = r"(?:padding|margin|gap|row-gap|column-gap|padding-(?:top|right|bottom|left|inline|block)|margin-(?:top|right|bottom|left|inline|block))"
    rest = re.sub(rf"(?<![\w-])({eig}):([^;{{}}!]+)", abst, rest)
    rest = re.sub(r"(?<![\w-])font-size:([^;{}!]+)", schrift, rest)
    rest = re.sub(r"(?<![\w-])border-radius:([^;{}!]+)", rund, rest)
    return kopf + rest, z


def main() -> int:
    text = DATEI.read_text()
    if MARKE not in text:
        # Systemschicht nach den Grundfarben (erste :root-Regeln) einsetzen
        i = text.index("html{font-size:")
        text = text[:i] + schicht() + "\n" + text[i:]
    else:
        a = text.index("/* ── Gestaltungssystem (1.65"); b = text.index(MARKE) + len(MARKE)
        text = text[:a] + schicht() + text[b:]
    neu, z = ersetzen(text)
    if "--pruefen" in sys.argv:
        print("Noch umzustellen:", z)
        return 1 if any(z.values()) else 0
    DATEI.write_text(neu)
    print("Umgestellt:", z)
    return 0


if __name__ == "__main__":
    sys.exit(main())
