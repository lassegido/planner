#!/usr/bin/env python3
"""Erinnerung (1.63.2): Standard einmal die Woche (Samstag), Inhalt = nächste 7 Tage + überfällig; „täglich“ bleibt wählbar.
Home Assistant ist nachgebaut (notify/services ersetzt). Aufruf: python3 tools/test_erinnerung.py"""
import datetime, importlib.util, os, sys, tempfile
from zoneinfo import ZoneInfo

root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
d = tempfile.mkdtemp()
os.environ.update(DATA_DIR=d + "/d", SHARE_DIR=d + "/s", LEGACY_SHARE_DIR=d + "/l", SUPERVISOR_TOKEN="tok")
os.makedirs(d + "/d")
spec = importlib.util.spec_from_file_location("srv", root + "/planner/server.py")
srv = importlib.util.module_from_spec(spec)
spec.loader.exec_module(srv)
TZ = srv.ha["tz"] = ZoneInfo("Europe/Berlin")
sent = []
srv.services = lambda: ["mobile_app_test"]
srv.notify_who = lambda: {"mobile_app_test": ""}
srv.notify = lambda msg, data=None, only=None: sent.append(msg)
srv.put_sensor = lambda *a, **k: None
srv.panel_url = lambda: ""
srv.HASTATE = d + "/d/hastate.json"
ok = True


def check(name, cond, info=""):
    global ok
    print(("OK   " if cond else "FEHL ") + name + ("" if cond else "  → %s" % (info,)))
    ok = ok and cond


MO = datetime.datetime(2026, 12, 19, 9, 0, tzinfo=TZ)  # ein Samstag
D = lambda n: (MO.date() + datetime.timedelta(days=n)).isoformat()
srv.state["tasks"] = {t["id"]: t for t in [
    srv.clean({"id": "a", "title": "Garage", "start": D(2), "end": D(4)}),
    srv.clean({"id": "b", "title": "Steuer", "start": D(-3), "end": D(-2)}),
    srv.clean({"id": "c", "title": "Später", "start": D(10), "end": D(12)}),
    srv.clean({"id": "e", "title": "Erledigt", "start": D(1), "end": D(1), "status": "done"})]}
srv.save_app_settings({"time": "08:00"})

check("Standard: einmal die Woche, Samstag", srv.remind_day() == "5" and srv.ha_info()["remday"] == "5")
srv.ha["last"] = ""
srv.ha_tick(datetime.datetime(2026, 12, 18, 9, 0, tzinfo=TZ))  # Freitag
check("Freitag: keine Erinnerung", sent == [], sent)
srv.ha_tick(datetime.datetime(2026, 12, 19, 7, 59, tzinfo=TZ))
check("Samstag vor der Uhrzeit: keine", sent == [], sent)
srv.ha_tick(MO)
check("Samstag ab 8 Uhr: genau eine Erinnerung", len(sent) == 1, sent)
check("Inhalt: diese Woche fällig + überfällig, nichts Späteres oder Erledigtes",
      sent and "1 diese Woche fällig" in sent[0] and "1 überfällig" in sent[0] and "Garage" in sent[0] and "Steuer" in sent[0]
      and "Später" not in sent[0] and "Erledigt" not in sent[0], sent)
srv.ha_tick(MO + datetime.timedelta(hours=3))
check("Am selben Tag nicht noch einmal", len(sent) == 1)
srv.save_app_settings({"time": "08:00", "remday": "daily"})
srv.ha_tick(datetime.datetime(2026, 12, 20, 9, 0, tzinfo=TZ))
check("„Jeden Tag“: Sonntag wieder eine, mit „heute fällig“-Logik", len(sent) == 2 and "überfällig" in sent[1] and "Woche" not in sent[1], sent)
srv.save_app_settings({"time": "08:00", "remday": "x"})
check("Unsinniger Wert → Samstag", srv.remind_day() == "5")
sys.exit(0 if ok else 1)
