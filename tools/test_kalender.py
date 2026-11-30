#!/usr/bin/env python3
"""Kalender-Abgleich (1.55): Termine aus Home-Assistant-Kalendern werden Aufgaben. Home Assistant ist nachgebaut (ha_call ersetzt),
die Aufgaben liegen in einem Wegwerf-Ordner. Aufruf: python3 tools/test_kalender.py"""
import datetime, importlib.util, json, os, sys, tempfile
from zoneinfo import ZoneInfo

root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
d = tempfile.mkdtemp()
os.environ.update(DATA_DIR=d + "/d", SHARE_DIR=d + "/s", LEGACY_SHARE_DIR=d + "/l", SUPERVISOR_TOKEN="tok")
os.makedirs(d + "/d")
spec = importlib.util.spec_from_file_location("srv", root + "/planner/server.py")
srv = importlib.util.module_from_spec(spec)
spec.loader.exec_module(srv)
srv.ha["tz"] = ZoneInfo("Europe/Berlin")
TZ = srv.ha["tz"]
NOW = datetime.datetime(2026, 11, 30, 9, 0, tzinfo=TZ)
CALS = [{"entity_id": "calendar.familie", "name": "Familie"}, {"entity_id": "calendar.arbeit", "name": "Arbeit Lasse"},
        {"entity_id": "calendar.feiertage", "name": "Feiertage"}]
EV = {"calendar.familie": [
    {"uid": "u1", "summary": "Kinderarzt U4", "start": {"dateTime": "2026-12-02T14:30:00+01:00"}, "end": {"dateTime": "2026-12-02T15:00:00+01:00"}, "location": "Praxis Dr. Sonne, Hauptstr. 1"},
    {"uid": "u2", "summary": "Oma zu Besuch", "start": {"date": "2026-12-05"}, "end": {"date": "2026-12-08"}},
    {"uid": "u3", "summary": "Geburtstag Tom", "start": {"date": "2026-12-03"}, "end": {"date": "2026-12-04"}},
    {"uid": "u4", "summary": "Elternabend", "start": {"dateTime": "2026-11-30T07:00:00Z"}, "end": {"dateTime": "2026-11-30T07:45:00Z"}},
    {"uid": "u5", "summary": "Schwimmkurs", "start": {"dateTime": "2026-12-01T16:00:00+01:00"}, "end": {"dateTime": "2026-12-01T17:00:00+01:00"}, "recurrence_id": "20261201T160000"},
    {"uid": "u5", "summary": "Schwimmkurs", "start": {"dateTime": "2026-12-08T16:00:00+01:00"}, "end": {"dateTime": "2026-12-08T17:00:00+01:00"}, "recurrence_id": "20261208T160000"}],
    "calendar.arbeit": [{"uid": "a1", "summary": "Workshop", "start": {"dateTime": "2026-12-01T09:00:00+01:00"}, "end": {"dateTime": "2026-12-01T12:00:00+01:00"}}],
    "calendar.feiertage": [{"uid": "f1", "summary": "Nikolaus", "start": {"date": "2026-12-06"}, "end": {"date": "2026-12-07"}}]}
calls = []


def fake(method, path, body=None):
    calls.append(path)
    if path == "/calendars":
        return CALS
    ent = path.split("?")[0].split("/")[-1]
    if ent == "calendar.arbeit" and FAIL["on"]:
        raise OSError("Zeitüberschreitung")
    return EV.get(ent, [])


FAIL = {"on": False}
srv.ha_call = fake
ok = True


def check(name, cond, info=""):
    global ok
    print(("OK   " if cond else "FEHL ") + name + ("" if cond else "  → %s" % (info,)))
    ok = ok and cond


def conf(c):
    srv.save_app_settings({"cal": c})


def by_title():
    return {t["title"]: t for t in srv.state["tasks"].values() if not t.get("del")}


check("Ohne Auswahl: kein Abruf, keine Aufgaben", srv.cal_sync(NOW) == 0 and not calls and not srv.state["tasks"])
conf({"calendar.familie": {"on": True, "who": ""}, "calendar.arbeit": {"on": True, "who": "Lasse"}, "calendar.feiertage": {"on": False}})
n = srv.cal_sync(NOW)
T = by_title()
check("Nur gewählte Kalender werden abgerufen", not any("feiertage" in c for c in calls) and "Nikolaus" not in json.dumps(list(T)), calls)
check("Abruf über 4 Wochen ab heute (Ortszeit)", any("start=2026-11-30T00%3A00%3A00%2B01%3A00" in c and "end=2026-12-29" in c for c in calls), calls)
k = T.get("14:30 Kinderarzt U4")
check("Termin mit Uhrzeit: Uhrzeit vorn im Titel, ein Tag", k and k["start"] == k["end"] == "2026-12-02", list(T))
check("Tags „Kalender“ und Kalendername", k and k["tags"] == ["Kalender", "Familie"], k and k["tags"])
check("Ort steht in der Notiz", k and k["notes"] == "Ort: Praxis Dr. Sonne, Hauptstr. 1", k and k["notes"])
check("Ohne Zuweisung, offen, Herkunft gespeichert", k and k["who"] == "" and k["status"] == "todo" and k["cal"]["src"] == "calendar.familie" and k["cal"]["end"] == "2026-12-02T15:00")
o = T.get("Oma zu Besuch")
check("Mehrtägig ganztägig: 5.–7.12., ohne Uhrzeit", o and (o["start"], o["end"]) == ("2026-12-05", "2026-12-07"), o and (o["start"], o["end"]))
g = T.get("Geburtstag Tom")
check("Ganztägig ein Tag: Ende = Start", g and g["start"] == g["end"] == "2026-12-03")
e = T.get("08:00 Elternabend")
check("UTC-Zeit wird in Ortszeit umgerechnet", e is not None, list(T))
sw = [t for t in srv.state["tasks"].values() if t["title"] == "16:00 Schwimmkurs"]
check("Serientermin: jede Wiederholung eine eigene Aufgabe", len(sw) == 2 and len({t["id"] for t in sw}) == 2)
w = T.get("09:00 Workshop")
check("Kalender mit Person: direkt zugewiesen", w and w["who"] == "Lasse" and w["tags"] == ["Kalender", "Arbeit Lasse"])
check("Tag „Kalender“ in der Tag-Liste", any(x["n"] == "Kalender" for x in srv.state["tags"]))
check("Gespeichert (7 neu, der schon vorbei-gegangene Elternabend gleich erledigt)", json.load(open(d + "/d/tasks.json"))["rev"] >= 1 and n == 8 and e["status"] == "done", n)
check("Zweiter Abgleich ohne Änderung: nichts geändert", srv.cal_sync(NOW) == 0)

# Bearbeitung im Planner bleibt, Kalender zieht mit
kid = k["id"]
srv.state["tasks"][kid] = dict(srv.state["tasks"][kid], who="Melanie", notes="Ort: Praxis Dr. Sonne, Hauptstr. 1\nImpfpass mitnehmen",
                               checklist=[{"t": "Impfpass", "d": False}], tags=["Kalender", "Familie", "Baby"])
EV["calendar.familie"][0] = dict(EV["calendar.familie"][0], summary="Kinderarzt U4 + Impfung", start={"dateTime": "2026-12-03T10:00:00+01:00"},
                                 end={"dateTime": "2026-12-03T10:30:00+01:00"}, location="Praxis Dr. Mond")
srv.cal_sync(NOW)
k = srv.state["tasks"][kid]
check("Verschoben und umbenannt: Aufgabe folgt (gleiche Aufgabe)", k["title"] == "10:00 Kinderarzt U4 + Impfung" and k["start"] == "2026-12-03", k["title"])
check("Zuweisung, eigene Notiz, Checkliste und eigener Tag bleiben", k["who"] == "Melanie" and k["notes"] == "Ort: Praxis Dr. Mond\nImpfpass mitnehmen"
      and k["checklist"] and k["tags"] == ["Kalender", "Familie", "Baby"], (k["notes"], k["tags"]))
check("Verlauf: im Kalender verschoben", "Termin im Kalender verschoben" in k["log"][-1]["x"])

# Gelöscht im Kalender → Papierkorb; Fehler beim Abruf → nichts löschen
gid = g["id"]
EV["calendar.familie"] = [x for x in EV["calendar.familie"] if x["uid"] != "u3"]
FAIL["on"] = True
srv.cal_sync(NOW)
check("Im Kalender gelöscht: offene Aufgabe in den Papierkorb", srv.state["tasks"][gid].get("del") is True)
check("Abruf fehlgeschlagen: Aufgaben dieses Kalenders bleiben", not srv.state["tasks"][w["id"]].get("del") and "calendar.arbeit" in srv.CAL_STATE["err"])
FAIL["on"] = False
srv.state["tasks"][gid] = dict(srv.state["tasks"][gid], **{"del": False})  # (Kontrolle: Wiederherstellen ist möglich)
EV["calendar.familie"].append({"uid": "u3", "summary": "Geburtstag Tom", "start": {"date": "2026-12-03"}, "end": {"date": "2026-12-04"}})
g_ = srv.state["tasks"][gid]
srv.state["tasks"][gid] = dict(g_, **{"del": True, "log": g_["log"] + [{"t": "2026-11-30T08:00", "a": "Lasse", "k": "h", "x": "In den Papierkorb gelegt"}]})
srv.cal_sync(NOW)
check("Vom Nutzer gelöscht: kommt nicht zurück", srv.state["tasks"][gid].get("del") is True)

# Nach dem Ende: ohne Zuständigen automatisch erledigt, mit Zuständigem nicht
later = datetime.datetime(2026, 11, 30, 9, 30, tzinfo=TZ)
eid = e["id"]
srv.cal_sync(later)
check("Ohne Zuständigen nach dem Ende automatisch erledigt (Verlauf)", srv.state["tasks"][eid]["status"] == "done" and "Termin vorbei" in srv.state["tasks"][eid]["log"][-1]["x"])
srv.state["tasks"][w["id"]] = dict(srv.state["tasks"][w["id"]])
srv.cal_sync(datetime.datetime(2026, 12, 1, 13, 0, tzinfo=TZ))
check("Zugewiesener Termin bleibt nach dem Ende offen (abhaken)", srv.state["tasks"][w["id"]]["status"] == "todo")
check("Abgeschlossen: Kalender ändert nichts mehr", srv.state["tasks"][eid]["status"] == "done")

# Kalender abgewählt → künftige offene Termine weg, Vergangenes bleibt
conf({"calendar.familie": {"on": True, "who": ""}, "calendar.arbeit": {"on": False, "who": "Lasse"}})
srv.cal_sync(datetime.datetime(2026, 11, 30, 10, 0, tzinfo=TZ))
check("Kalender abgewählt: seine künftigen offenen Termine liegen im Papierkorb", srv.state["tasks"][w["id"]].get("del") is True)

# 1.55.2: kurz ab- und wieder angewählt → Termine kommen zurück; ein kaputter Termin bricht den Abgleich nicht ab
conf({"calendar.familie": {"on": True, "who": ""}, "calendar.arbeit": {"on": True, "who": "Lasse"}})
EV["calendar.arbeit"] = [{"uid": "kaputt", "summary": "Ohne Datum", "start": {}, "end": {}}] + EV["calendar.arbeit"] + [
    {"uid": "a2", "summary": "Freitagstermin", "start": {"dateTime": "2026-12-04T10:00:00+01:00"}, "end": {"dateTime": "2026-12-04T11:00:00+01:00"}}]
srv.cal_sync(datetime.datetime(2026, 11, 30, 10, 0, tzinfo=TZ))
w2 = srv.state["tasks"][w["id"]]
check("Kalender wieder angewählt: vom Abgleich entfernte Termine kommen zurück", not w2.get("del") and w2["log"][-1]["x"] == "Termin wieder im Kalender", w2.get("log", [])[-1:])
check("Kaputter Termin wird übersprungen, alle anderen kommen an", any(t["title"] == "10:00 Freitagstermin" for t in srv.state["tasks"].values()))
# Serie ohne recurrence_id (gleiche UID mehrfach): trotzdem jede Wiederholung eine Aufgabe
EV["calendar.arbeit"] += [{"uid": "serie", "summary": "Yoga", "rrule": "FREQ=WEEKLY", "start": {"dateTime": "2026-12-%02dT19:00:00+01:00" % d},
                           "end": {"dateTime": "2026-12-%02dT20:00:00+01:00" % d}} for d in (2, 9, 16)]
EV["calendar.arbeit"] += [{"uid": "dopp", "summary": "Gleiche UID", "start": {"date": "2026-12-%02d" % d}, "end": {"date": "2026-12-%02d" % (d + 1)}} for d in (3, 10)]
srv.cal_sync(datetime.datetime(2026, 11, 30, 10, 0, tzinfo=TZ))
yoga = sorted(t["start"] for t in srv.state["tasks"].values() if t["title"] == "19:00 Yoga" and not t.get("del"))
check("Serie ohne recurrence_id: jede Wiederholung eine Aufgabe", yoga == ["2026-12-02", "2026-12-09", "2026-12-16"], yoga)
check("Gleiche UID zweimal im Abruf: beide da", len([t for t in srv.state["tasks"].values() if t["title"] == "Gleiche UID" and not t.get("del")]) == 2)
EV["calendar.arbeit"] = EV["calendar.arbeit"][:3]
srv.cal_sync(datetime.datetime(2026, 11, 30, 10, 0, tzinfo=TZ))
st = srv.CAL_STATE["stat"]["calendar.arbeit"]
check("Zählung je Kalender: gefunden, übernommen, übersprungen mit Grund", st["found"] == 3 and st["tasks"] == 2 and st["skip"] == 1 and "Datum" in st["why"], st)

# clean() lässt die Herkunft durch, verwirft Unsinn
c = srv.clean({"id": "x1", "title": "X", "start": "2026-12-01", "end": "2026-12-01", "cal": {"src": "calendar.familie", "end": "2026-12-01T10:00", "time": "09:00"}})
check("Herkunft bleibt beim Speichern aus der App erhalten", c["cal"]["src"] == "calendar.familie" and c["cal"]["time"] == "09:00")
c = srv.clean({"id": "x2", "title": "X", "start": "2026-12-01", "end": "2026-12-01", "cal": {"src": "../../etc", "end": "x"}})
check("Ungültige Herkunft wird verworfen", "cal" not in c)
check("Mitternacht-Ende gehört zum Vortag", srv.cal_task_fields({"summary": "Party", "start": {"dateTime": "2026-12-31T20:00:00+01:00"},
                                                                  "end": {"dateTime": "2027-01-01T00:00:00+01:00"}}, "F")["end"] == "2026-12-31")
check("Über Nacht (mehrtägig mit Uhrzeit): ohne Uhrzeit im Titel", srv.cal_task_fields({"summary": "Dienstreise", "start": {"dateTime": "2026-12-01T08:00:00+01:00"},
                                                                                     "end": {"dateTime": "2026-12-03T18:00:00+01:00"}}, "F")["title"] == "Dienstreise")
# 1.56: Diagnosebericht – anonym, aber aussagekräftig
srv.diag("error", "browser", 'Cannot read „Kinderarzt U4“ of undefined https://x.y/z token=abc123 lasse@example.org', wo="app.js:12:3")
H = next(c for c in vars(srv).values() if isinstance(c, type) and hasattr(c, "diag_report"))
rep = json.dumps(H.diag_report(None), ensure_ascii=False)
geheim = ["Kinderarzt", "Praxis", "Oma", "Workshop", "Melanie", "Lasse", "Familie", "Arbeit", "calendar.", "abc123", "example.org", "https://", "Impfpass", "Yoga"]
check("Diagnose: keine Titel, Orte, Namen, Kalendernamen, Links, Schlüssel", not [g for g in geheim if g in rep], [g for g in geheim if g in rep])
r = json.loads(rep)
check("Diagnose: Zahlen zu Aufgaben und Kalendern", r["aufgaben"]["aus_kalender"] > 5 and r["kalender"] and r["kalender"][0]["kalender"].startswith("Kalender#"), r["kalender"][:1])
form = json.dumps(r["kalender"], ensure_ascii=False)
check("Diagnose: Aufbau der Termine (Format, Zeitzone) ohne Inhalt", "JJJJ-MM-TTThh:mm:ss+01:00" in form and "text(" in form, form[:300])
check("Diagnose: Personen als Kürzel, gleich innerhalb des Berichts", all(x.startswith("Person#") for x in r["personen"]) and len(r["personen"]) == 2)
check("Diagnose: Ereignisse des Abgleichs mit Dauer", any(e["a"] == "kalender" and e["m"] == "Abgleich" and "gefunden" in e for e in r["ereignisse"]))
check("Diagnose: Browser-Fehler entschärft", any("‹text›" in e["m"] and "‹link›" in e["m"] and "‹mail›" in e["m"] for e in r["ereignisse"]), r["ereignisse"][-1])
sys.exit(0 if ok else 1)
