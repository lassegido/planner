#!/usr/bin/env python3
"""Alle Prüfungen in einem Lauf. Aufruf: python3 tools/check.py [--ohne-browser]

Reihenfolge: erzeugte Dateien aktuell? → Versionsnummer und Änderungsprotokoll passen? → Server-Tests →
Home-Assistant-/Alexa-Tests → Browser-Tests. Läuft genauso im GitHub-Prüflauf (.github/workflows/check.yml).
"""
import os, re, subprocess, sys, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY = sys.executable


def version_and_changelog():
    cfg = open(os.path.join(ROOT, "planner", "config.yaml"), encoding="utf-8").read()
    ver = re.search(r'^version:\s*"?([^"\n]+)"?\s*$', cfg, re.M).group(1).strip()
    log = open(os.path.join(ROOT, "planner", "CHANGELOG.md"), encoding="utf-8").read()
    top = re.search(r"^## (\S+)", log, re.M)
    if not top or top.group(1) != ver:
        print("Version %s in config.yaml, oberster Eintrag im CHANGELOG: %s" % (ver, top.group(1) if top else "keiner"))
        return False
    print("Version %s, CHANGELOG-Eintrag vorhanden" % ver)
    return True


def sicherheit():
    """1.64.2: Der Port ohne Anmeldung bleibt standardmäßig zu, Fremdcode kommt nur mit bekannter Prüfsumme."""
    cfg = open(os.path.join(ROOT, "planner", "config.yaml"), encoding="utf-8").read()
    ok = True
    if not re.search(r"^  8099/tcp: null\b", cfg, re.M):
        print("config.yaml: Port 8099 ist standardmäßig offen (ohne Anmeldung)")
        ok = False
    summen = dict(re.findall(r'"([a-z.]+\.js)": "([0-9a-f]{64})"', open(os.path.join(ROOT, "tools", "vendor.py"), encoding="utf-8").read()))
    for zeile in open(os.path.join(ROOT, "planner", "vendor", "MANIFEST.txt"), encoding="utf-8"):
        teile = zeile.split()
        if len(teile) > 2 and teile[2].endswith(".js") and summen.get(teile[2]) != teile[0]:
            print("%s: Prüfsumme in vendor.py und MANIFEST.txt verschieden" % teile[2])
            ok = False
    print("Port ohne Anmeldung zu, Prüfsummen stimmen" if ok else "Sicherheit: siehe oben")
    return ok


def run(args):
    return subprocess.run([PY] + args, cwd=ROOT).returncode == 0


def main():
    steps = [("Erzeugte Dateien aktuell und Vertrag eingehalten", lambda: run(["tools/build.py", "--check"])),
             ("Versionsnummer und Änderungsprotokoll", version_and_changelog),
             ("Sicherheit", sicherheit),
             ("Gestaltungssystem: Abstände, Schriftgrößen, Rundungen nur aus den Stufen (1.65)", lambda: run(["tools/abstaende.py", "--pruefen"])),
             ("Python-Syntax Server", lambda: run(["-m", "py_compile", "planner/server.py"])),
             ("Server-Tests", lambda: run(["tools/test_server.py"])),
             ("Home Assistant, Erinnerungen, Alexa", lambda: run(["tools/test_ha.py"])),
             ("Kalender-Abgleich", lambda: run(["tools/test_kalender.py"])),
             ("Wochenerinnerung", lambda: run(["tools/test_erinnerung.py"]))]
    if "--ohne-browser" not in sys.argv:
        steps.append(("Browser-Tests (Handy, iPad, Desktop)", lambda: run(["tools/test_browser.py"])))
    results = []
    for name, fn in steps:
        print("\n=== " + name)
        t0 = time.time()
        ok = fn()
        results.append((name, ok, time.time() - t0))
    print("\n=== Ergebnis")
    for name, ok, dt in results:
        print("%s  %-45s %5.0f s" % ("OK  " if ok else "FEHL", name, dt))
    sys.exit(0 if all(ok for _, ok, _ in results) else 1)


if __name__ == "__main__":
    main()
