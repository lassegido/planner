import base64, collections, datetime, hashlib, ipaddress, json, math, os, re, secrets, shutil, socket, struct, threading, time, traceback, urllib.error, urllib.request
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs, unquote, quote

# /data bleibt bei Updates und Neu-Bauen des Add-ons erhalten.
# Zusätzlich wird jede Änderung nach /share/planner gespiegelt (überlebt sogar Deinstallation).
D = os.environ.get("DATA_DIR", "/data")
SHARE = os.environ.get("SHARE_DIR", "/share/planner")
LEGACY_SHARE = os.environ.get("LEGACY_SHARE_DIR", "/share/haus_planer")  # alter Spiegel (bis 1.13)
INDEX = os.environ.get("INDEX", "/app/index.html")
VERFILE = os.environ.get("VERSION_FILE", "/app/VERSION")
PORT = int(os.environ.get("PORT", "8099"))
DATA = os.path.join(D, "tasks.json")
BK = os.path.join(D, "backups")
FILES = os.path.join(D, "files")
ICONS = os.environ.get("ICONS_DIR", os.path.join(os.path.dirname(INDEX), "icons"))
VENDOR = os.environ.get("VENDOR_DIR", os.path.join(os.path.dirname(INDEX), "vendor"))  # Bibliotheken und Schriften (tools/vendor.py)
STATIC_TYPES = {"png": "image/png", "js": "text/javascript; charset=utf-8", "css": "text/css; charset=utf-8", "woff2": "font/woff2"}
FID = re.compile(r"[a-f0-9]{12}")
SAFE = ("image/jpeg", "image/png", "image/gif", "image/webp", "application/pdf")
LOCK = threading.RLock()  # wiedereintrittsfähig: ha_info() fragt Personen ab, auch wenn ein Handler die Sperre hält
state = {"rev": 0, "tasks": {}, "tags": []}
COLORS = ("sky", "sun", "sea", "brick", "mint", "rose", "lilac", "sand", "slate", "lemon")
DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
ID = re.compile(r"[A-Za-z0-9_-]{1,40}")
DAILY = re.compile(r"tasks-\d{4}-\d{2}-\d{2}\.json")
MONTHLY = re.compile(r"tasks-monat-\d{4}-\d{2}\.json")
SCHEMA = 2  # Datenformat-Version; neuere Dateien werden nie abwärts beschnitten, ältere beim Lesen ergänzt
ICON = re.compile(r"[a-z]{2,20}")
OPTS = os.path.join(D, "options.json")
HASTATE = os.path.join(D, "ha_state.json")
SETTINGS = os.path.join(D, "settings.json")  # Auswahl aus der App (Erinnerung), hat Vorrang vor der Add-on-Konfiguration
SUP = os.environ.get("SUPERVISOR_URL", "http://supervisor/core/api")
SUPBASE = os.environ.get("SUPERVISOR_BASE", "http://supervisor")
WS_URL = os.environ.get("HA_WS_URL", "ws://supervisor/core/websocket")
TOKEN = os.environ.get("SUPERVISOR_TOKEN", "")
ha = {"tz": None, "last": ""}


def ua_kind(ua):
    """Nur Gerätetyp und Browserfamilie, nie die ganze Kennung."""
    u = (ua or "").lower()
    dev = "iPad" if "ipad" in u or ("macintosh" in u and "mobile" in u) else "iPhone" if "iphone" in u else "Android" if "android" in u else "Mac" if "mac" in u else "Windows" if "windows" in u else "anderes"
    app = "HA-App" if "home assistant" in u or "homeassistant" in u else "Safari" if "safari" in u and "chrome" not in u else "Chrome" if "chrome" in u else "anderer Browser"
    return dev + "/" + app


def version():
    try:
        with open(VERFILE, encoding="utf-8") as f:
            return f.read().strip()
    except Exception:
        return "?"


def read_file(path):
    with open(path, encoding="utf-8") as f:
        j = json.load(f)
    tasks = {t["id"]: t for t in j.get("tasks", [])}
    for t in tasks.values():
        t.setdefault("v", 0)  # Dateien aus älteren Versionen haben noch keine Versionsnummer
    return tasks, j.get("rev", 0), clean_tags(j.get("tags", []))


def load():
    os.makedirs(D, exist_ok=True)
    if os.path.exists(DATA):
        try:
            state["tasks"], state["rev"], state["tags"] = read_file(DATA)
            return
        except Exception as e:
            print("Datendatei defekt, wird beiseite gelegt:", e, flush=True)
            shutil.copyfile(DATA, DATA + ".defekt-" + time.strftime("%Y%m%d%H%M%S"))
    for src in (SHARE, LEGACY_SHARE):
        mirror = os.path.join(src, "tasks-latest.json")
        if not os.path.exists(mirror):
            continue
        try:
            state["tasks"], state["rev"], state["tags"] = read_file(mirror)
            print("Daten aus dem Share-Spiegel %s wiederhergestellt (%d Aufgaben)" % (src, len(state["tasks"])), flush=True)
            if src != SHARE:
                legacy_files = os.path.join(src, "files")
                if os.path.isdir(legacy_files):
                    try:
                        shutil.copytree(legacy_files, os.path.join(SHARE, "files"), dirs_exist_ok=True)
                        shutil.copytree(legacy_files, FILES, dirs_exist_ok=True)
                    except Exception as e:
                        print("Dateianhänge nicht übernommen:", e, flush=True)
            save()
            return
        except Exception as e:
            print("Share-Spiegel nicht lesbar:", e, flush=True)


def prune(folder, keep=30, keep_months=24):
    files = sorted(f for f in os.listdir(folder) if DAILY.fullmatch(f))
    for old in files[:-keep]:
        os.remove(os.path.join(folder, old))
    months = sorted(f for f in os.listdir(folder) if MONTHLY.fullmatch(f))
    for old in months[:-keep_months]:
        os.remove(os.path.join(folder, old))


def snapshot(folder):
    """Je Monat eine Sicherung (die erste Speicherung im Monat), damit auch ältere Stände erreichbar bleiben."""
    p = os.path.join(folder, "tasks-monat-%s.json" % time.strftime("%Y-%m"))
    if not os.path.exists(p):
        shutil.copyfile(DATA, p)


# 1.61.4: Nach jeder Änderung die Zahlen sofort an Home Assistant melden (Startseite „Zuhause“),
# nicht erst beim nächsten Minutentakt.
HA_WAKE = threading.Event()


def save():
    HA_WAKE.set()
    os.makedirs(BK, exist_ok=True)
    tmp = DATA + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"schema": SCHEMA, "rev": state["rev"], "tasks": list(state["tasks"].values()), "tags": state["tags"]}, f, ensure_ascii=False)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, DATA)
    day = "tasks-%s.json" % time.strftime("%Y-%m-%d")
    shutil.copyfile(DATA, os.path.join(BK, day))
    snapshot(BK)
    prune(BK)
    try:
        os.makedirs(SHARE, exist_ok=True)
        shutil.copyfile(DATA, os.path.join(SHARE, "tasks-latest.json"))
        shutil.copyfile(DATA, os.path.join(SHARE, day))
        snapshot(SHARE)
        prune(SHARE)
    except Exception as e:
        print("Share-Spiegel nicht möglich:", e, flush=True)


def clean_tags(lst):
    out, seen = [], set()
    for x in lst if isinstance(lst, list) else []:
        if not isinstance(x, dict):
            continue
        n = str(x.get("n", "")).strip()[:30]
        key = (bool(x.get("p")), n.lower())
        if not n or key in seen:
            continue
        seen.add(key)
        c = x.get("c")
        ic = str(x.get("i", ""))
        out.append({"n": n, "c": c if c in COLORS else "", **({"p": 1} if x.get("p") else {}), **({"i": ic} if ICON.fullmatch(ic) and not x.get("p") else {})})
    return out[:100]


def clean_rec(r):
    """Wiederholung: n, u (d/w/m/y); ab 1.34 optional wd (Wochentage 0–6, nur w), mw "nth" (nur m), until (Datum)."""
    if isinstance(r, dict) and r.get("u") in ("d", "w", "m", "y"):
        try:
            n = int(r.get("n", 1))
        except (TypeError, ValueError):
            return None
        if 1 <= n <= 60:
            out = {"n": n, "u": r["u"]}
            wd = r.get("wd")
            if r["u"] == "w" and isinstance(wd, list):
                days = sorted({d for d in wd if isinstance(d, int) and not isinstance(d, bool) and 0 <= d <= 6}, key=lambda d: (d + 6) % 7)
                if days:
                    out["wd"] = days
            if r["u"] == "m" and r.get("mw") == "nth":
                out["mw"] = "nth"
            if isinstance(r.get("until"), str) and real_date(r["until"]):
                out["until"] = r["until"]
            return out
    return None


def clean_log(lst):
    out = []
    for x in lst if isinstance(lst, list) else []:
        if isinstance(x, dict) and x.get("k") in ("c", "h") and str(x.get("x", "")).strip():
            out.append({"t": str(x.get("t", ""))[:16], "a": str(x.get("a", "") or "")[:30], "k": x["k"], "x": str(x["x"])[:500]})
    return out[-120:]


def clean_files(lst):
    out = []
    for f in lst if isinstance(lst, list) else []:
        if isinstance(f, dict) and FID.fullmatch(str(f.get("id", ""))):
            try:
                size = int(f.get("s", 0))
            except (TypeError, ValueError):
                size = 0
            out.append({"id": f["id"], "n": str(f.get("n", "Datei"))[:120], "s": size, "ty": str(f.get("ty", ""))[:60]})
    return out[:30]


def file_path(tid, fid):
    for base in (FILES, os.path.join(SHARE, "files")):
        p = os.path.join(base, tid, fid)
        if os.path.isfile(p):
            return p
    return None


def drop_files(tid, fid=None):
    for base in (FILES, os.path.join(SHARE, "files")):
        p = os.path.join(base, tid) if fid is None else os.path.join(base, tid, fid)
        try:
            shutil.rmtree(p) if fid is None else os.remove(p)
        except Exception:
            pass


def as_list(x):
    return x if isinstance(x, list) else []


def real_date(x):
    # Format JJJJ-MM-TT und ein echtes Kalenderdatum (kein 2026-13-45)
    if not DATE.fullmatch(x):
        return False
    try:
        datetime.date.fromisoformat(x)
        return True
    except ValueError:
        return False


CAL_ENT = re.compile(r"calendar\.[a-z0-9_]{1,80}")
CAL_END = re.compile(r"\d{4}-\d{2}-\d{2}(T\d{2}:\d{2})?")


def clean_cal(c):
    if not isinstance(c, dict) or not CAL_ENT.fullmatch(str(c.get("src", ""))):
        return None
    end = str(c.get("end", ""))
    return {"src": c["src"], "name": str(c.get("name", ""))[:30], "end": end if CAL_END.fullmatch(end) else "",
            "loc": str(c.get("loc", ""))[:200], "time": str(c.get("time", ""))[:5] if re.fullmatch(r"\d{2}:\d{2}", str(c.get("time", ""))) else ""}


def clean(t):
    if not isinstance(t, dict):
        return None
    i = str(t.get("id", ""))
    s, e = str(t.get("start", "")), str(t.get("end", ""))
    if not ID.fullmatch(i) or not real_date(s) or not real_date(e):
        return None
    if e < s:
        e = s
    title = str(t.get("title", "")).strip()[:200]
    if not title:
        return None
    st = t.get("status")
    deps = [str(x) for x in as_list(t.get("deps")) if isinstance(x, str) and ID.fullmatch(x) and x != i][:50]
    ck = [{"t": str(c.get("t", ""))[:200], "d": bool(c.get("d"))}
          for c in as_list(t.get("checklist")) if isinstance(c, dict)][:100]
    tags = t.get("tags")
    if not isinstance(tags, list):
        tags = [t.get("area")] if t.get("area") else []
    tags = [n for n in dict.fromkeys(str(x).strip()[:30] for x in tags if isinstance(x, str)) if n][:20]
    return {"id": i, "title": title, "area": (tags[0] if tags else str(t.get("area", ""))[:60]), "tags": tags, "proj": str(t.get("proj", "") or "")[:30], "ms": bool(t.get("ms")), "rec": clean_rec(t.get("rec")), "spawned": str(t.get("spawned", "") or "")[:40], "who": str(t.get("who", "") or "")[:200],
            "status": st if st in ("todo", "doing", "done") else "todo", "prio": (t.get("prio") if t.get("prio") in (1, 2, 3) else 0), "start": s, "end": e,
            "notes": str(t.get("notes", ""))[:4000], "deps": deps, "checklist": ck,
            "arch": bool(t.get("arch")), "del": bool(t.get("del")), "delAt": str(t.get("delAt", "") or "")[:10],
            "log": clean_log(t.get("log")), "files": clean_files(t.get("files")), "v": 0,
            # 1.42: „Nicht geschafft“ = erledigt + fail (abgeschlossen, zählt aber nicht als geschafft)
            **({"fail": True} if st == "done" and t.get("fail") is True else {}),
            # 1.46: Sammelkorb = noch ohne festen Tag; zählt nirgends als fällig oder überfällig
            **({"inbox": True} if st != "done" and t.get("inbox") is True else {}),
            # 1.52: „frühestens ab“ bei abhängigen Aufgaben
            **({"snet": t["snet"]} if isinstance(t.get("snet"), str) and real_date(t["snet"]) else {}),
            # 1.55: Termin aus einem Home-Assistant-Kalender (Herkunft und Ende, damit der Abgleich ihn wiederfindet und nach dem Ende abschließt)
            **({"cal": clean_cal(t["cal"])} if clean_cal(t.get("cal")) else {}),
            # 1.48: eigene Reihenfolge (Zahl; fehlt sie, gilt das Startdatum)
            **({"ord": round(float(t["ord"]), 3)} if isinstance(t.get("ord"), (int, float)) and not isinstance(t.get("ord"), bool) and math.isfinite(t["ord"]) and abs(t["ord"]) < 1e9 else {})}


# ---- Home Assistant: Erinnerungen und Sensoren (nur im Add-on, über die Supervisor-Schnittstelle)
LOGGED = set()


def log_once(key, msg):
    """Meldung nur einmal je Serverlauf ins Add-on-Protokoll (verhindert Flut bei Fehlern, die bei jeder Abfrage auftreten)."""
    if key not in LOGGED:
        LOGGED.add(key)
        print(msg, flush=True)
        diag("warn", "server", msg)


# ---- 1.56: Diagnose, anonym. Ein Ringpuffer der letzten Ereignisse und ein Bericht (api/diag), den man ohne Sorge weitergeben kann:
# keine Titel, Notizen, Namen, Orte, Links oder Schlüssel. Wiederkehrende Werte (Kalender, Personen, Tags) werden zu Kürzeln wie
# „Kalender#3fa2c1“, gebildet mit einem zufälligen Salz dieser Installation – gleich innerhalb eines Berichts, nicht umkehrbar.
DIAG = collections.deque(maxlen=300)


def diag_salt():
    p = os.path.join(D, "diag_salt")
    try:
        with open(p, encoding="utf-8") as f:
            v = f.read().strip()
            if len(v) >= 16:
                return v
    except OSError:
        pass
    v = secrets.token_hex(16)
    try:
        with open(p, "w", encoding="utf-8") as f:
            f.write(v)
    except OSError:
        pass
    return v


def anon(value, kind="x"):
    v = str(value or "")
    if not v:
        return ""
    if not hasattr(anon, "salt"):
        anon.salt = diag_salt()
    return "%s#%s" % (kind, hashlib.sha256((anon.salt + v).encode()).hexdigest()[:6])


_SCRUB = [(re.compile(r"(?i)\b(bearer|token|key|apikey|api_key|password|secret)[=: ]+\S+"), r"\1=‹geheim›"),
          (re.compile(r"https?://\S+"), "‹link›"), (re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+"), "‹mail›"),
          (re.compile(r"„[^“]{0,300}“|\"[^\"]{0,300}\"|'[^']{0,300}'|«[^»]{0,300}»"), "‹text›"),
          (re.compile(r"\b(AIza|AQ\.)[\w-]{10,}"), "‹schlüssel›")]


def scrub(text):
    """Freitext für die Diagnose entschärfen: Anführungen, Links, Mailadressen und Schlüssel raus."""
    t = re.sub(r"[\x00-\x1f\x7f]+", " ", str(text or ""))
    for rx, rpl in _SCRUB:
        t = rx.sub(rpl, t)
    return t[:300]


def diag(level, area, msg, **data):
    """Ereignis merken. data nur mit unbedenklichen Werten (Zahlen, Wahrheitswerte, Kürzel aus anon())."""
    e = {"t": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "l": level, "a": area, "m": scrub(msg)}
    for k, v in data.items():
        e[k] = v if isinstance(v, (int, float, bool)) or v is None else scrub(v)
    DIAG.append(e)


def shape(v, depth=0):
    """Aufbau eines Werts ohne Inhalt: Text → „text(12)“, Datum/Zeit → Format mit echter Zeitzone, Zahl → „zahl“."""
    if depth > 3:
        return "…"
    if isinstance(v, dict):
        return {str(k)[:30]: shape(x, depth + 1) for k, x in list(v.items())[:20]}
    if isinstance(v, list):
        return [shape(x, depth + 1) for x in v[:2]] + (["+%d" % (len(v) - 2)] if len(v) > 2 else [])
    if isinstance(v, bool) or v is None:
        return v
    if isinstance(v, (int, float)):
        return "zahl"
    t = str(v)
    m = re.fullmatch(r"\d{4}-\d{2}-\d{2}(T\d{2}:\d{2}(:\d{2})?(\.\d+)?)?(Z|[+-]\d{2}:?\d{2})?", t)
    if m:
        return "JJJJ-MM-TT" + ("Thh:mm" + (":ss" if m.group(2) else "") if m.group(1) else "") + (m.group(4) or "")
    if re.fullmatch(r"\d{8}(T\d{6}Z?)?", t):
        return "JJJJMMTT" + ("Thhmmss" if "T" in t else "") + ("Z" if t.endswith("Z") else "")
    return "text(%d)" % len(t)


def read_json(path, what):
    """JSON-Objekt lesen. Fehlt die Datei: {}. Ist sie defekt: {} und eine Meldung im Protokoll statt still zu schweigen."""
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except FileNotFoundError:
        return {}
    except Exception as e:
        log_once("read:" + path, "%s nicht lesbar (%s): %s" % (what, os.path.basename(path), e))
        return {}


def options():
    return read_json(OPTS, "Add-on-Konfiguration")


def app_settings():
    return read_json(SETTINGS, "Einstellungen aus der App")


def save_app_settings(d):
    tmp = SETTINGS + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False)
    try:
        os.chmod(tmp, 0o600)  # enthält ggf. den KI-Schlüssel
    except OSError:
        pass  # Dateisystem ohne Rechteverwaltung: Datei liegt trotzdem nur im Add-on-Ordner
    os.replace(tmp, SETTINGS)


REMDAYS = ("daily", "0", "1", "2", "3", "4", "5", "6")
WDN = ("Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag")


def remind_day():
    """1.63.2: Standard einmal die Woche am Samstag (Wunsch von Lasse); "daily" = jeden Tag, "0".."6" = Wochentag (Montag = 0)."""
    d = str(app_settings().get("remday", "5"))
    return d if d in REMDAYS else "5"


def remind_time():
    t = app_settings().get("time")
    if isinstance(t, str) and re.fullmatch(r"([01][0-9]|2[0-3]):[0-5][0-9]", t):
        return t
    return str(options().get("reminder_time") or "08:00")


def services():
    out = []
    st = app_settings()
    raw = st["notify"] if isinstance(st.get("notify"), list) else str(options().get("notify_service") or "").split(",")
    for x in raw:
        x = str(x)
        x = x.strip()
        if x.startswith("notify."):
            x = x[7:]
        if re.fullmatch(r"[A-Za-z0-9_]+", x):
            out.append(x)
    return out


def notify_who():
    """Welche Person zu welchem Gerät gehört. Ohne Angabe: aus dem Gerätenamen erraten (z. B. iphone_von_lasse → Lasse)."""
    st = app_settings()
    m = st.get("notify_who") if isinstance(st.get("notify_who"), dict) else {}
    with LOCK:
        people = known_people(list(state["tasks"].values()))
    out = {}
    for sv in services():
        v = m.get(sv)
        if v is None:
            v = next((p for p in people if p.lower() in sv.lower()), "")
        out[sv] = str(v)[:30]
    return out


def ha_info():
    o = options()
    return {"api": bool(TOKEN), "notify": services(), "nwho": notify_who(), "time": remind_time(), "remday": remind_day(),
            "sensors": bool(o.get("sensors", True)),
            "ai": bool(ai_key()), "model": ai_model(), "aiapp": bool(app_settings().get("ai_key")),
            "aicfg": bool(str(o.get("gemini_api_key") or "").strip()), "aiuse": ai_usage_info(),
            "alexa": bool(app_settings().get("alexa")), "cal": sum(1 for c in cal_conf().values() if c["on"]), "echos": ALEXA["n"], "wsok": wsok["ok"],
            # GIPHY-Schlüssel ist ein öffentlicher Browser-Schlüssel: GIPHY verlangt, dass die Suche im Browser läuft
            "giphy": str(app_settings().get("giphy_key") or ""), "gifterms": app_settings().get("gif_terms") or []}


AI_MODELS = ("gemini-flash-lite-latest", "gemini-flash-latest")
AI_KEY = re.compile(r"[A-Za-z0-9._\-]{20,200}")  # altes Format AIza…, neues Format AQ.…


def ai_key():
    k = str(app_settings().get("ai_key") or "").strip()
    return k or str(options().get("gemini_api_key") or "").strip()


def ai_model():
    m = app_settings().get("ai_model")
    if m in AI_MODELS:
        return m
    m = str(options().get("ai_model") or "")
    return m if m in AI_MODELS else AI_MODELS[0]


GEMINI = os.environ.get("GEMINI_URL", "https://generativelanguage.googleapis.com/v1beta/models")
AI_SYSTEM = "Du bist ein sachkundiger Helfer für Heim- und Gartenprojekte. Antworte immer auf Deutsch und genau im verlangten JSON-Format."
AI_CALLS = []


AI_DAY = {"gemini-flash-lite-latest": 100, "gemini-flash-latest": 15}  # deutlich unter Googles Gratis-Kontingent
AI_USAGE = os.path.join(D, "ai_usage.json")
AI_LOCK = threading.Lock()


def ai_today():
    now = datetime.datetime.now(ha["tz"]) if ha["tz"] else datetime.datetime.now()
    return now.strftime("%Y-%m-%d")


def ai_usage():
    try:
        with open(AI_USAGE, encoding="utf-8") as f:
            u = json.load(f)
    except Exception:
        u = {}
    if u.get("day") != ai_today():
        u = {"day": ai_today(), "n": 0, "blocked": False}
    return u


def ai_usage_info():
    u = ai_usage()
    return {"used": u.get("n", 0), "limit": AI_DAY.get(ai_model(), 15), "blocked": bool(u.get("blocked"))}


def ai_limit():
    # Schutz vor Kosten und gesperrtem Gratis-Kontingent: max. 20 pro Stunde und ein Tageslimit je Modell.
    # Meldet Google „Limit erreicht“ (429), ruht die KI bis zum nächsten Tag.
    with AI_LOCK:
        now = time.time()
        AI_CALLS[:] = [x for x in AI_CALLS if now - x < 3600]
        u = ai_usage()
        if u.get("blocked"):
            raise RuntimeError("Google meldet das Tageslimit. Die KI ruht bis morgen.")
        if u["n"] >= AI_DAY.get(ai_model(), 15):
            raise RuntimeError("Tageslimit des Planners erreicht (%d Anfragen). Morgen geht es weiter." % u["n"])
        if len(AI_CALLS) >= 20:
            raise RuntimeError("Zu viele KI-Anfragen in einer Stunde, bitte später erneut versuchen")
        AI_CALLS.append(now)
        u["n"] += 1
        ai_usage_save(u)


def ai_usage_save(u):
    try:
        tmp = AI_USAGE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(u, f)
        os.replace(tmp, AI_USAGE)
    except Exception as e:
        print("KI-Zähler nicht gespeichert:", e, flush=True)


def ai_call(prompt, raw=False):
    d = ai_request(prompt)
    if raw:  # freie Zuordnungen (z. B. Tag -> Symbol), nur kurze Texte
        return {str(k)[:60]: str(v)[:40] for k, v in list(d.items())[:100]}
    items = [str(x).strip()[:120] for x in d.get("checklist", []) if str(x).strip()] if isinstance(d.get("checklist"), list) else []
    return {"notes": str(d.get("notes", "")).strip()[:1000], "checklist": items[:10]}


HA_AI_COUNTER = "counter.gemini_anfragen"


def ha_ai_count():
    """Meldet eine Gemini-Anfrage an Home Assistant (gemeinsamer Tageszähler aller KI-Anfragen,
    angezeigt im Koch-Chat). Fehlt der Zähler oder HA, passiert nichts."""
    if not TOKEN:
        return False
    def los():
        try:
            ha_call("POST", "/services/counter/increment", {"entity_id": HA_AI_COUNTER})
        except Exception:
            pass
    threading.Thread(target=los, daemon=True).start()
    return True


def ai_request(prompt, system=AI_SYSTEM, max_out=2000, max_in=4000):
    """Eine Gemini-Anfrage (zählt fürs Limit), Antwort als JSON-Objekt."""
    ai_limit()
    if ai_key():
        ha_ai_count()  # Google zählt auch abgelehnte Anfragen, darum schon vor dem Senden
    key = ai_key()
    if not key:
        raise RuntimeError("Kein Gemini-Schlüssel eingetragen")
    model = ai_model()
    body = {"system_instruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": prompt[:max_in]}]}],
            "generationConfig": {"maxOutputTokens": max_out, "responseMimeType": "application/json"}}
    req = urllib.request.Request("%s/%s:generateContent" % (GEMINI, model), method="POST", data=json.dumps(body).encode(),
                                 headers={"x-goog-api-key": key, "content-type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            j = json.load(r)
    except urllib.error.HTTPError as e:
        try:
            msg = json.load(e).get("error", {}).get("message", "")
        except Exception:
            msg = ""
        if e.code == 429:
            with AI_LOCK:
                u = ai_usage()
                u["blocked"] = True
                ai_usage_save(u)
            raise RuntimeError("Google meldet das Limit. Die KI ruht bis morgen.")
        if e.code in (400, 401, 403) and "key" in msg.lower():
            raise RuntimeError("Der Gemini-Schlüssel wird nicht akzeptiert")
        raise RuntimeError("Gemini %s %s" % (e.code, msg[:120]))
    text = ""
    for c in (j.get("candidates") or [])[:1]:
        text = "".join(x.get("text", "") for x in (c.get("content") or {}).get("parts", []) if isinstance(x, dict))
    a, z = text.find("{"), text.rfind("}")
    if a < 0 or z < a:
        raise RuntimeError("Unerwartete Antwort")
    d = json.loads(text[a:z + 1])
    if not isinstance(d, dict):
        raise RuntimeError("Unerwartete Antwort")
    return d


# 1.35: Memes für die Startseite. Es werden keine Memes erfunden: Gemini wählt höchstens einmal am Tag zu jeder Lage
# bekannte, bestehende Memes aus und liefert GIPHY-Suchbegriffe dafür; die App sucht damit bei GIPHY und zeigt das GIF.
# Nur wenn weniger als die Hälfte des Tageslimits verbraucht ist. Ohne Schlüssel nutzt die App ihre eingebaute Auswahl.
MEMES = os.path.join(D, "sprueche.json")
GIF_FILE = os.path.join(D, "gif.json")
MEME_KINDS = ("done", "streak", "late", "start", "good", "frueh", "frueh_gut", "mittag", "mittag_gut", "abend", "abend_gut", "fast")
MEME_VER = 2  # 1.45: neue Lagen nach Tageszeit; ältere Tagesauswahl wird einmal neu geholt
MEME_TRY = {"day": ""}
MEME_SYSTEM = "Du kennst Memes, GIFs und Popkultur sehr gut. Antworte nur im verlangten JSON-Format."
# Themen (übergeordnet; Beispiele nur zur Orientierung). Hier ergänzen, wenn sich der Geschmack ändert.
MEME_THEMES = [
    "Büro- und Arbeitsplatz-Comedy (z. B. Stromberg, The Office)",
    "US-Zeichentrick-Sitcoms (z. B. Die Simpsons, Family Guy)",
    "Videospiele (z. B. GTA: Mission Passed, Wasted)",
    "Fußball-Memes",
    "Tier-Memes, vor allem Hunde (z. B. „This is fine“, Doge), auch Katzen und andere Tiere",
    "bekannte amerikanische und deutsche Internet-Memes",
    "bekannte Polit-Meme-Momente aus Deutschland und der Welt, quer durch alle Parteien",
]
MEME_PROMPT = """Ein Paar um die 30 nutzt eine Aufgaben-App für Haushalt, Haus und Garten. Auf der Startseite soll je nach Lage ein
BESTEHENDES, bekanntes Meme als GIF erscheinen (nichts erfinden). Wähle aus diesen Bereichen: %s.
Lagen (die App wählt je nach Tageszeit und Fortschritt):
frueh = morgens, viel vor, noch nichts erledigt (aufbauend: „Das schaffst du“); frueh_gut = morgens schon etwas erledigt (starker Start);
mittag = mittags, noch nichts erledigt (frech anstupsen: „Willst du nicht mal loslegen?“, Warten, Ungeduld); mittag_gut = mittags gut dabei (Bestätigung: „Du bist auf einem guten Weg“);
abend = abends, noch (fast) alles offen (IRONISCH-frech: „Digga, das wird knapp“, Panik, Schwitzen, „This is fine“ ist hier ausdrücklich erlaubt, aber nichts Gemeines);
abend_gut = abends gut dabei (Endspurt); fast = nur noch wenig offen (fast geschafft);
done = alles für heute erledigt (feiern); streak = mehrere Tage in Folge geschafft (stolz); late = etwas ist liegen geblieben
(anspornen: aufholen, Comeback, „packen wir’s an“; KEIN Scheitern, keine Niederlage, kein Tod, kein „Wasted“, kein „This is fine“); start = heute noch nichts erledigt (Motivation, Anpfiff); good = schon etwas geschafft, aber noch offen (weiter so).
Gib je Lage 4 verschiedene bekannte Memes an, jeweils mit einem kurzen GIPHY-Suchbegriff (englisch oder deutsch, 2 bis 4 Wörter,
so dass genau dieses Meme gefunden wird) und einer kurzen DEUTSCHEN Beschreibung, was im GIF passiert (höchstens 40 Zeichen,
z. B. „DiCaprio prostet euch zu“, „Hund im brennenden Zimmer“; keine englischen Titel).
Jede Lage außer abend ist eine positive, anspornende Botschaft (die App soll motivieren, nie herunterziehen). Bevorzuge, was gerade aktuell und bekannt ist, und wechsle die Bereiche ab. Nichts Anzügliches oder Herabwürdigendes, bei Politik ausgewogen.
Heute ist der %s. Nimm nicht wieder diese von gestern: %s
Antworte als JSON mit genau diesen Schlüsseln: {"done": [{"q": "...", "n": "..."}, ...], "streak": [...], "late": [...], "start": [...], "good": [...], "frueh": [...], "frueh_gut": [...], "mittag": [...], "mittag_gut": [...], "abend": [...], "abend_gut": [...], "fast": [...]}"""


def memes():
    d = read_json(MEMES, "Meme-Auswahl")
    today = ai_today()
    if (d.get("day") != today or d.get("v") != MEME_VER) and MEME_TRY["day"] != today and ai_key():
        u = ai_usage_info()
        if not u["blocked"] and u["used"] < u["limit"] // 2:
            MEME_TRY["day"] = today
            threading.Thread(target=memes_fetch, args=(today,), daemon=True).start()
    gifs = d.get("gifs") if isinstance(d.get("gifs"), dict) else None
    return {"day": d.get("day", ""), "gifs": gifs}


def memes_fetch(today):
    try:
        old = read_json(MEMES, "Meme-Auswahl").get("gifs") or {}
        prev = ", ".join(x.get("n", "") for v in old.values() if isinstance(v, list) for x in v if isinstance(x, dict))[:600] or "keine"
        r = ai_request(MEME_PROMPT % ("; ".join(MEME_THEMES), today, prev), MEME_SYSTEM, max_out=6000, max_in=8000)
        gifs = {}
        for k in MEME_KINDS:
            items = [{"q": re.sub(r"\s+", " ", str(x.get("q", ""))).strip()[:50], "n": re.sub(r"\s+", " ", str(x.get("n", ""))).strip()[:40]}
                     for x in (r.get(k) or []) if isinstance(x, dict) and str(x.get("q", "")).strip()]
            if items:
                gifs[k] = items[:6]
        if len(gifs) < 3:
            raise RuntimeError("zu wenige Vorschläge")
        tmp = MEMES + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"day": today, "v": MEME_VER, "gifs": gifs}, f, ensure_ascii=False)
        os.replace(tmp, MEMES)
    except Exception as e:
        print("Meme-Auswahl nicht erneuert (eingebaute bleibt):", e, flush=True)


def ha_call(method, path, body=None):
    req = urllib.request.Request(SUP + path, method=method, data=None if body is None else json.dumps(body).encode(),
                                 headers={"Authorization": "Bearer " + TOKEN, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as r:
        raw = r.read()
        return json.loads(raw) if raw else None


def init_tz():
    name = None
    if TOKEN:
        try:
            cfg = ha_call("GET", "/config") or {}
            name = cfg.get("time_zone")
            for k in ("internal_url", "external_url"):
                hn = urlparse(str(cfg.get(k) or "")).hostname
                if hn:
                    TRUSTED_HOSTS.add(hn.lower())
        except Exception as e:
            print("HA-Zeitzone nicht lesbar:", e, flush=True)
    name = name or os.environ.get("TZ")
    if name:
        try:
            from zoneinfo import ZoneInfo
            ha["tz"] = ZoneInfo(name)
        except Exception as e:
            print("Zeitzone nicht verfügbar:", e, flush=True)
    try:
        with open(HASTATE, encoding="utf-8") as f:
            ha["last"] = json.load(f).get("last", "")
    except Exception:
        pass


def stats(tasks, today):
    act = [t for t in tasks if not t.get("del") and not t.get("arch") and not t.get("inbox") and t["status"] != "done"]
    due = [t for t in act if t["end"] == today]
    late = [t for t in act if t["end"] < today]
    doing = [t for t in act if t["status"] == "doing"]
    return act, due, late, doing


def reminder_text(due, late, week=False):
    parts = []
    if due:
        parts.append(("%d diese Woche fällig" if week else "%d heute fällig") % len(due))
    if late:
        parts.append("%d überfällig" % len(late))
    names = [t["title"] for t in sorted(late + due, key=lambda t: t.get("prio") or 9)]
    txt = ", ".join(parts) + ": " + ", ".join(names[:4]) + (" …" if len(names) > 4 else "")
    return txt


def notify(message, data=None, only=None):
    sv = [only] if only else services()
    if not sv:
        raise RuntimeError("Kein Benachrichtigungsdienst eingetragen")
    for s in sv:
        body = {"title": "Planner", "message": message}
        if data:
            body["data"] = data
        ha_call("POST", "/services/notify/" + s, body)


NTAG = "planner-faellig"
panel = {"url": None}


def panel_url():
    # Adresse des Planner-Bereichs in Home Assistant, damit ein Antippen der Mitteilung direkt dorthin führt
    if panel["url"] is None:
        panel["url"] = ""
        try:
            req = urllib.request.Request(SUPBASE + "/addons/self/info", headers={"Authorization": "Bearer " + TOKEN})
            with urllib.request.urlopen(req, timeout=10) as r:
                slug = (json.load(r).get("data") or {}).get("slug", "")
            if re.fullmatch(r"[A-Za-z0-9_]+", slug):
                panel["url"] = "/hassio/ingress/" + slug
        except Exception as e:
            print("Planner-Adresse nicht lesbar:", e, flush=True)
    return panel["url"]


def can_complete(t, tasks):
    # Wiederkehrende Aufgaben (legen die nächste an) und blockierte Aufgaben werden nur in der App erledigt
    if t.get("rec") and not t.get("spawned"):
        return False
    return all(tasks.get(d, {}).get("status") == "done" or d not in tasks for d in t.get("deps", []))


def reminder_data(due, late, tasks, quiet=False):
    cand = sorted(late + due, key=lambda t: (t.get("prio") or 9, t["end"]))
    acts = [{"action": "PLANNER_DONE_" + t["id"], "title": ("Erledigt: " + t["title"])[:30]} for t in cand if can_complete(t, tasks)][:4]
    d = {"tag": NTAG, "actions": acts}
    u = panel_url()
    if u:
        d["url"] = u
        d["clickAction"] = u
    if quiet:
        d["push"] = {"interruption-level": "passive"}
    return d


def complete_task(tid, actor="iPhone"):
    with LOCK:
        t = state["tasks"].get(tid)
        if not t or t.get("del") or t.get("status") == "done" or not can_complete(t, state["tasks"]):
            return None
        n = dict(t)
        n["status"] = "done"
        # Verlaufszeiten in UTC wie in der App (die App rechnet beim Anzeigen in Ortszeit um)
        n["log"] = (t.get("log") or []) + [{"t": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M"), "a": actor, "k": "h", "x": "Status: Erledigt (Mitteilung)"}]
        n["log"] = n["log"][-120:]
        n["v"] = t.get("v", 0) + 1
        state["tasks"][tid] = n
        state["rev"] += 1
        save()
        return n["title"]


def _for_person(lst, who):
    # Erinnerung je Person: eigene Aufgaben und solche ohne Zuständigkeit
    return [t for t in lst if not who or not str(t.get("who", "")).strip() or _mine(t, who)]


def remind_all(quiet=False, clear=False, now=None):
    now = now or (datetime.datetime.now(ha["tz"]) if ha["tz"] else datetime.datetime.now())
    with LOCK:
        tasks = dict(state["tasks"])
    today = now.strftime("%Y-%m-%d")
    act, due, late, doing = stats(list(tasks.values()), today)
    week = remind_day() != "daily"
    if week:  # Wochenerinnerung: alles, was in den nächsten 7 Tagen fällig ist
        end7 = (now.date() + datetime.timedelta(days=6)).isoformat()
        due = sorted([t for t in act if today <= t["end"] <= end7], key=lambda t: t["end"])
    for sv, who in notify_who().items():
        d, l = _for_person(due, who), _for_person(late, who)
        if d or l:
            notify(reminder_text(d, l, week), reminder_data(d, l, tasks, quiet=quiet), only=sv)
        elif clear:
            ha_call("POST", "/services/notify/" + sv, {"message": "clear_notification", "data": {"tag": NTAG}})


def refresh_notification():
    remind_all(quiet=True, clear=True)


# ---- Verbindung zu Home Assistant (WebSocket), um Knopfdrücke in Mitteilungen zu empfangen
def _recv(sock, n):
    buf = b""
    while len(buf) < n:
        c = sock.recv(n - len(buf))
        if not c:
            raise ConnectionError("Verbindung beendet")
        buf += c
    return buf


def ws_send(sock, payload, op=1):
    b = payload if isinstance(payload, bytes) else payload.encode()
    mask = os.urandom(4)
    n = len(b)
    head = bytes([0x80 | op]) + (bytes([0x80 | n]) if n < 126 else bytes([0x80 | 126]) + struct.pack(">H", n) if n < 65536 else bytes([0x80 | 127]) + struct.pack(">Q", n))
    sock.sendall(head + mask + bytes(c ^ mask[i % 4] for i, c in enumerate(b)))


def ws_recv(sock):
    # liefert eine vollständige Textnachricht; Ping wird beantwortet
    data = b""
    while True:
        b0, b1 = _recv(sock, 2)
        n = b1 & 0x7F
        if n == 126:
            n = struct.unpack(">H", _recv(sock, 2))[0]
        elif n == 127:
            n = struct.unpack(">Q", _recv(sock, 8))[0]
        if n > 4_000_000:
            raise ConnectionError("Nachricht zu groß")
        mk = _recv(sock, 4) if b1 & 0x80 else None
        pl = _recv(sock, n) if n else b""
        if mk:
            pl = bytes(c ^ mk[i % 4] for i, c in enumerate(pl))
        op = b0 & 0x0F
        if op == 8:
            raise ConnectionError("Verbindung geschlossen")
        if op == 9:
            ws_send(sock, pl, 10)
            continue
        if op == 10:
            continue
        data += pl
        if b0 & 0x80:
            return data.decode("utf-8", "replace")


def ws_open(url):
    from urllib.parse import urlparse as up
    u = up(url)
    sock = socket.create_connection((u.hostname, u.port or 80), timeout=15)
    key = base64.b64encode(os.urandom(16)).decode()
    sock.sendall(("GET %s HTTP/1.1\r\nHost: %s\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: %s\r\nSec-WebSocket-Version: 13\r\n\r\n"
                  % (u.path or "/", u.netloc, key)).encode())
    head = b""
    while b"\r\n\r\n" not in head:
        head += _recv(sock, 1)
    if b" 101 " not in head.split(b"\r\n")[0] + b" ":
        raise ConnectionError("WebSocket abgelehnt")
    want = base64.b64encode(hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest())
    if want not in head:
        raise ConnectionError("WebSocket-Antwort ungültig")
    return sock


def trash_task(tid, actor="Home Assistant"):
    # Ab 1.63: Wischen nach links auf der Startseite „Zuhause“ legt die Aufgabe in den Papierkorb (wiederherstellbar)
    with LOCK:
        t = state["tasks"].get(tid)
        if not t or t.get("del") or t.get("cal"):
            return None
        n = dict(t, **{"del": True, "delAt": _today().isoformat(), "arch": False})
        n["log"] = ((t.get("log") or []) + [{"t": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M"), "a": actor, "k": "h", "x": "In den Papierkorb (Startseite)"}])[-120:]
        n["v"] = t.get("v", 0) + 1
        state["tasks"][tid] = n
        state["rev"] += 1
        save()
        return n["title"]


def handle_action(action):
    mt = re.fullmatch(r"PLANNER_TRASH_([A-Za-z0-9_-]{1,40})", action or "")
    if mt:
        print("Startseite: Aufgabe in den Papierkorb:", trash_task(mt.group(1)), flush=True)
        return
    m = re.fullmatch(r"PLANNER_DONE_([A-Za-z0-9_-]{1,40})", action or "")
    if not m:
        return
    title = complete_task(m.group(1))
    print("Mitteilung: Aufgabe erledigt:", title, flush=True)
    try:
        refresh_notification()
    except Exception as e:
        print("Mitteilung nicht aktualisiert:", e, flush=True)


# ---- Vorlesen und Abhaken per Stimme (Siri, Alexa)
def _today():
    now = datetime.datetime.now(ha["tz"]) if ha["tz"] else datetime.datetime.now()
    return now.date()


def _mine(t, who):
    return not who or who.lower() in [p.strip().lower() for p in str(t.get("who", "")).split(",")]


def _names(lst):
    n = ["„%s“" % t["title"] for t in lst[:5]]
    more = len(lst) - 5
    if more > 0:
        n.append("%d weitere" % more)
    return n[0] if len(n) == 1 else ", ".join(n[:-1]) + " und " + n[-1]


def speech_summary(when="heute", who=""):
    today = _today()
    ti = today.isoformat()
    with LOCK:
        act = [t for t in state["tasks"].values() if not t.get("del") and not t.get("arch") and not t.get("inbox") and t["status"] != "done" and _mine(t, who)]
    late = sorted([t for t in act if t["end"] < ti], key=lambda t: t["end"])
    if when == "woche":
        lim = (today + datetime.timedelta(7)).isoformat()
        lst = late + sorted([t for t in act if t["end"] >= ti and t["start"] <= lim], key=lambda t: t["end"])
        head = "In den nächsten sieben Tagen"
    else:
        lst = late + sorted([t for t in act if t["end"] >= ti and t["start"] <= ti], key=lambda t: t["end"])
        head = "Heute"
    who_txt = " für %s" % who if who else ""
    if not lst:
        return "%s steht%s nichts an." % (head, who_txt)
    s = "%s %s%s %d %s an: %s." % (head, "steht" if len(lst) == 1 else "stehen", who_txt, len(lst), "Aufgabe" if len(lst) == 1 else "Aufgaben", _names(lst))
    if late:
        s += " %s davon %s überfällig." % ("Eine" if len(late) == 1 else str(len(late)), "ist" if len(late) == 1 else "sind")
    return s


def _norm(x):
    return re.sub(r"[^a-zäöüß0-9 ]", "", str(x).lower()).strip()


def done_by_voice(text, actor="Sprache"):
    import difflib
    q = _norm(text)
    if not q:
        return "Welche Aufgabe soll ich abhaken?"
    with LOCK:
        cand = [t for t in state["tasks"].values() if not t.get("del") and not t.get("arch") and t["status"] != "done"]
    best, score = None, 0.0
    for t in cand:
        ti = _norm(t["title"])
        sc = 1.0 if ti == q else 0.9 if (q in ti or ti in q) else difflib.SequenceMatcher(None, q, ti).ratio()
        if sc > score:
            best, score = t, sc
    if not best or score < 0.6:
        return "Ich habe keine passende offene Aufgabe gefunden."
    if not complete_task(best["id"], actor):
        return "„%s“ kann ich per Sprache nicht abhaken, sie wiederholt sich oder wartet auf eine andere Aufgabe." % best["title"]
    return "„%s“ ist erledigt." % best["title"]


ALEXA_PREFIX = re.compile(r"^(?:alexa[, ]+)?(?:planner|planer|plana|planna|plan a|neue aufgabe|aufgabe)\b[ ,:]*(.*)$")


def alexa_command(text, person=""):
    """Wertet einen Echo-Sprachbefehl aus. Gibt die Antwort zurück oder None, wenn er nicht dem Planner gilt."""
    orig = str(text or "").strip()
    m = ALEXA_PREFIX.match(orig.lower())
    if not m:
        return None
    return voice_rest(orig[m.start(1):], person, "Alexa")


def voice_rest(rest, person="", actor="Sprache"):
    rest = str(rest or "").strip(" .?!")
    low = rest.lower()
    with LOCK:
        people = known_people(list(state["tasks"].values()))
    who = next((p for p in people if person and p.lower() == person.strip().lower()), "")
    rest, full = low, rest
    if rest in ("", "heute", "was steht heute an", "was steht an", "was ist heute dran", "was ist heute zu tun", "was habe ich heute"):
        return speech_summary("heute", who)
    if re.fullmatch(r"(?:diese |die )?woche|was steht diese woche an", rest):
        return speech_summary("woche", who)
    m2 = re.fullmatch(r"(?:erledigt|fertig|abhaken|hake ab|hak ab)\s+(.+)", rest) or re.fullmatch(r"(.+?)\s+(?:ist\s+)?(?:erledigt|fertig)", rest)
    if m2:
        return done_by_voice(m2.group(1), actor)
    t, speech = quick_task(full, who)
    with LOCK:
        t["v"] = 1
        state["tasks"][t["id"]] = t
        state["rev"] += 1
        save()
    return speech


def ha_template(tpl):
    req = urllib.request.Request(SUP + "/template", method="POST", data=json.dumps({"template": tpl}).encode(),
                                 headers={"Authorization": "Bearer " + TOKEN, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as r:
        return r.read().decode("utf-8", "replace")


ALEXA = {"seen": {}, "speak": {}, "n": 0, "sock": None}


def alexa_entities():
    try:
        return [e for e in json.loads(ha_template("{{ integration_entities('alexa_devices') | select('match', 'event\\\\.') | list | to_json }}")) if isinstance(e, str)]
    except Exception as e:
        print("Alexa-Geräte nicht lesbar:", e, flush=True)
        return []


def alexa_speak(entity, text):
    try:
        sp = ALEXA["speak"].get(entity)
        if sp is None:
            sp = ha_template("{{ device_entities(device_id('%s')) | select('match', 'notify\\\\..*_speak$') | first | default('') }}" % entity).strip()
            ALEXA["speak"][entity] = sp
        if sp:
            ha_call("POST", "/services/notify/send_message", {"entity_id": sp, "message": text[:600]})
    except Exception as e:
        print("Alexa-Antwort fehlgeschlagen:", e, flush=True)


def alexa_event(entity, st):
    if not isinstance(st, dict):
        return
    stamp = st.get("state")
    if not stamp or ALEXA["seen"].get(entity) == stamp:
        return
    first = entity not in ALEXA["seen"]
    ALEXA["seen"][entity] = stamp
    if first and st.get("_initial"):
        return
    a = st.get("attributes") or {}
    try:
        answer = alexa_command(a.get("voice_command", ""), a.get("person_first_name") or "")
    except Exception as e:
        answer = "Das habe ich nicht verstanden."
        print("Alexa-Befehl:", e, flush=True)
    if answer:
        alexa_speak(entity, answer)



def ws_session():
    sock = ws_open(WS_URL)
    try:
        sock.settimeout(90)
        first = json.loads(ws_recv(sock))
        if first.get("type") != "auth_required":
            raise ConnectionError("unerwartete Antwort")
        ws_send(sock, json.dumps({"type": "auth", "access_token": TOKEN}))
        if json.loads(ws_recv(sock)).get("type") != "auth_ok":
            raise ConnectionError("Anmeldung bei Home Assistant fehlgeschlagen")
        ws_send(sock, json.dumps({"id": 1, "type": "subscribe_events", "event_type": "mobile_app_notification_action"}))
        print("Verbindung zu Home Assistant für Mitteilungs-Knöpfe steht", flush=True)
        ents = alexa_entities() if app_settings().get("alexa") else []
        ALEXA["n"] = len(ents)
        if ents:
            ws_send(sock, json.dumps({"id": 2, "type": "subscribe_trigger", "trigger": {"platform": "state", "entity_id": ents}}))
            print("Alexa-Sprachbefehle aktiv für %d Echo-Geräte" % len(ents), flush=True)
        ALEXA["sock"] = sock
        wsok["ok"] = True
        started = time.time()
        while True:
            try:
                msg = json.loads(ws_recv(sock))
            except socket.timeout:
                if time.time() - started > 1800:
                    raise ConnectionError("Neuaufbau, um neue Geräte zu erkennen")
                ws_send(sock, b"", 9)
                continue
            if msg.get("type") != "event":
                continue
            if msg.get("id") == 2:
                tr = ((msg.get("event") or {}).get("variables") or {}).get("trigger") or {}
                ent, st = tr.get("entity_id"), tr.get("to_state")
                if ent:
                    threading.Thread(target=alexa_event, args=(ent, st), daemon=True).start()
                continue
            handle_action(str(((msg.get("event") or {}).get("data") or {}).get("action", "")))
    finally:
        ALEXA["sock"] = None
        try:
            sock.close()
        except Exception:
            pass


def ws_restart():
    s_ = ALEXA.get("sock")
    if s_:
        try:
            s_.close()
        except Exception:
            pass


wsok = {"ok": False}


def ws_loop():
    wait = 5
    while True:
        wsok["ok"] = False
        try:
            ws_session()
        except Exception as e:
            print("HA-Verbindung (Mitteilungs-Knöpfe):", e, flush=True)
        wait = 5 if wsok["ok"] else min(wait * 2, 60)
        time.sleep(wait)


def put_sensor(key, name, value, icon, titles, items=None):
    attrs = {"friendly_name": name, "unit_of_measurement": "Aufgaben", "icon": icon, "aufgaben": titles[:20]}
    if items is not None:
        # Ab 1.63: Kennung, Titel und ob die Aufgabe dort abgehakt werden darf (Startseite „Zuhause“ in Home Assistant).
        # „aufgaben“ bleibt für ältere Karten und Automationen unverändert.
        attrs["liste"] = items[:20]
    ha_call("POST", "/states/sensor.planner_" + key, {"state": str(value), "attributes": attrs})


def sensor_items(lst, tasks):
    by_id = {t["id"]: t for t in tasks}
    # 1.63.3: „f“ = Fälligkeitstag, damit die Startseite „seit Dienstag“ statt „überfällig“ zeigen kann (nur ergänzt)
    return [{"id": t["id"], "t": t["title"], "ok": can_complete(t, by_id), "f": t.get("end") or ""} for t in lst]


def ha_tick(now=None):
    if not TOKEN:
        return
    o = options()
    now = now or (datetime.datetime.now(ha["tz"]) if ha["tz"] else datetime.datetime.now())
    today = now.strftime("%Y-%m-%d")
    with LOCK:
        tasks = list(state["tasks"].values())
    act, due, late, doing = stats(tasks, today)
    if o.get("sensors", True):
        for key, name, icon, lst in (("offen", "Planner offen", "mdi:clipboard-list-outline", act),
                                     ("in_arbeit", "Planner in Arbeit", "mdi:hammer-wrench", doing),
                                     ("ueberfaellig", "Planner überfällig", "mdi:alert-circle-outline", late),
                                     ("heute_faellig", "Planner heute fällig", "mdi:calendar-today", due)):
            put_sensor(key, name, len(lst), icon, [t["title"] for t in lst], sensor_items(lst, tasks))
        p1 = [t for t in act if t.get("prio") == 1]
        put_sensor("prio1", "Planner Prio 1 offen", len(p1), "mdi:flag-outline", [t["title"] for t in p1])
    when = remind_time()
    rd = remind_day()
    if services() and now.strftime("%H:%M") >= when and ha["last"] != today and (rd == "daily" or now.weekday() == int(rd)):
        remind_all(now=now)
        ha["last"] = today
        with open(HASTATE, "w", encoding="utf-8") as f:
            json.dump({"last": today}, f)


def ha_loop():
    time.sleep(5)
    init_tz()
    cal_last = 0.0
    while True:
        try:
            ha_tick()
        except Exception as e:
            print("Home-Assistant-Abgleich:", e, flush=True)
        if time.time() - cal_last >= CAL_EVERY * 60:
            cal_last = time.time()
            try:
                cal_sync()
            except Exception as e:
                log_once("calsync:" + str(e)[:60], "Kalender-Abgleich: %s" % e)
        # Spätestens nach einer Minute, nach einer Änderung schon nach einer Sekunde (mehrere Änderungen bündeln)
        if HA_WAKE.wait(60):
            time.sleep(1)
            HA_WAKE.clear()


# ---- 1.55: Termine aus Home-Assistant-Kalendern (z. B. Outlook über „Remote Calendar“) als Aufgaben
# Auswahl in settings.json: "cal": {"calendar.familie": {"on": true, "who": "Melanie"}}. Abgleich alle CAL_EVERY Minuten und auf Knopfdruck.
# Regeln: Titel/Datum/Ort folgen dem Kalender, solange die Aufgabe offen ist; Zuweisung, Notizen, Checkliste bleiben.
# Im Kalender gelöscht → offene Aufgabe in den Papierkorb. Ohne Zuständigen nach dem Ende automatisch erledigt.
CAL_DAYS = 28
CAL_EVERY = 15
CAL_TAG = "Kalender"
CAL_GONE = "Termin im Kalender gelöscht oder Kalender abgewählt"
CAL_STATE = {"last": "", "err": {}, "stat": {}}
CAL_SHAPE, CAL_MS = {}, {}
CAL_LOCK = threading.Lock()


def cal_conf():
    c = app_settings().get("cal")
    out = {}
    for k, v in (c.items() if isinstance(c, dict) else []):
        if CAL_ENT.fullmatch(str(k)) and isinstance(v, dict):
            out[k] = {"on": bool(v.get("on")), "who": str(v.get("who") or "")[:30]}
    return out


def cal_local(x):
    """HA liefert {"dateTime": "...+01:00"} oder {"date": "YYYY-MM-DD"} (ganztägig). Ergebnis: (Datum, Uhrzeit oder "")."""
    if not isinstance(x, dict):
        return None, ""
    if x.get("date") and real_date(str(x["date"])):
        return str(x["date"]), ""
    try:
        d = datetime.datetime.fromisoformat(str(x.get("dateTime", "")).replace("Z", "+00:00"))
    except ValueError:
        return None, ""
    if d.tzinfo and ha["tz"]:
        d = d.astimezone(ha["tz"])
    return d.strftime("%Y-%m-%d"), d.strftime("%H:%M")


def cal_task_fields(ev, name):
    """Ein Termin → Felder der Aufgabe. Ganztägig: Ende in HA ist exklusiv (Tag danach). Mehrtägig: ohne Uhrzeit im Titel."""
    title = re.sub(r"\s+", " ", str(ev.get("summary") or "")).strip()[:180] or "Termin"
    sd, st = cal_local(ev.get("start"))
    ed, et = cal_local(ev.get("end"))
    if not sd:
        return None
    ed = ed or sd
    if not st:  # ganztägig
        ed = (datetime.date.fromisoformat(ed) - datetime.timedelta(days=1)).isoformat() if ed > sd else sd
        end = ed
    else:
        end = ed + "T" + (et or st)
        if et == "00:00" and ed > sd:  # endet um Mitternacht: gehört zum Vortag
            ed = (datetime.date.fromisoformat(ed) - datetime.timedelta(days=1)).isoformat()
    multi = ed > sd
    return {"title": (title if multi or not st else st + " " + title), "start": sd, "end": ed,
            "cal": {"src": "", "name": name[:30], "end": end, "loc": re.sub(r"\s+", " ", str(ev.get("location") or "")).strip()[:200],
                    "time": "" if multi else st}}


def cal_id(entity, ev, taken=()):
    """Feste Id je Termin. Wiederholungen unterscheidet recurrence_id; fehlt sie (manche Kalender liefern sie nicht, 1.55.2),
    oder kommt dieselbe UID im selben Abruf mehrfach vor, zählt zusätzlich der Beginn."""
    occ = ev.get("recurrence_id") or ("" if ev.get("uid") and not ev.get("rrule") else json.dumps(ev.get("start"), sort_keys=True))
    mk = lambda o: "cal-" + hashlib.sha1(("%s|%s|%s" % (entity, ev.get("uid") or ev.get("summary"), o)).encode()).hexdigest()[:20]
    i = mk(occ)
    return mk(json.dumps(ev.get("start"), sort_keys=True)) if i in taken else i


def cal_notes(notes, old_loc, loc):
    """Ort als erste Zeile „Ort: …“ der Notiz; eigene Notizen bleiben stehen."""
    lines = (notes or "").split("\n")
    if old_loc and lines and lines[0] == "Ort: " + old_loc:
        lines = lines[1:]
    if loc:
        lines = ["Ort: " + loc] + ([] if lines == [""] else lines)
    return "\n".join(lines).strip("\n")[:4000]


def cal_list():
    out = []
    for c in ha_call("GET", "/calendars") or []:
        e = str(c.get("entity_id", ""))
        if CAL_ENT.fullmatch(e):
            out.append({"id": e, "name": str(c.get("name") or e)[:60]})
    return out


def cal_sync(now=None):
    """Gewählte Kalender abgleichen. Gibt die Zahl geänderter Aufgaben zurück. Fehler je Kalender stehen in CAL_STATE["err"]."""
    if not TOKEN:
        return 0
    with CAL_LOCK:
        now = now or (datetime.datetime.now(ha["tz"]) if ha["tz"] else datetime.datetime.now())
        today = now.strftime("%Y-%m-%d")
        stamp = now.strftime("%Y-%m-%dT%H:%M")
        conf = cal_conf()
        if not conf:
            return 0
        names = {}
        try:
            names = {c["id"]: c["name"] for c in cal_list()}
        except Exception as e:
            CAL_STATE["err"] = {"*": str(e)[:200]}
            return 0
        got, err, stat = {}, {}, {}
        a = datetime.datetime.combine(now.date(), datetime.time(), now.tzinfo)
        for ent, c in conf.items():
            if not c["on"] or ent not in names:
                continue
            q = "start=%s&end=%s" % (quote(a.isoformat()), quote((a + datetime.timedelta(days=CAL_DAYS + 1)).isoformat()))
            t0 = time.time()
            try:
                got[ent] = ha_call("GET", "/calendars/%s?%s" % (ent, q)) or []
                CAL_SHAPE[ent] = [shape(x) for x in got[ent][:3]] if isinstance(got[ent], list) else shape(got[ent])
            except Exception as e:
                err[ent] = str(e)[:200]
                diag("error", "kalender", "Abruf fehlgeschlagen: %s" % e, cal=anon(ent, "Kalender"))
            CAL_MS[ent] = int((time.time() - t0) * 1000)
        changed = 0
        utc = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M")
        log = lambda t, x: ((t.get("log") or []) + [{"t": utc, "a": "Kalender", "k": "h", "x": x}])[-120:]
        with LOCK:
            T = state["tasks"]
            seen = set()
            for ent, evs in got.items():
                name = names.get(ent, ent)
                st_ = stat[ent] = {"found": len(evs) if isinstance(evs, list) else 0, "tasks": 0, "skip": 0, "why": ""}
                for ev in evs if isinstance(evs, list) else []:
                    # 1.55.2: ein fehlerhafter Termin darf den Abgleich der übrigen nie abbrechen
                    try:
                        f = cal_task_fields(ev, name) if isinstance(ev, dict) else None
                        if not f:
                            raise ValueError("ohne gültiges Datum: %s" % json.dumps(shape(ev.get("start") if isinstance(ev, dict) else ev)))
                        f["cal"]["src"] = ent
                        i = cal_id(ent, ev, seen)
                        seen.add(i)
                        st_["tasks"] += 1
                        old = T.get(i)
                        tags = [CAL_TAG, name[:30]]
                        if old is None:
                            n = clean({"id": i, **f, "tags": tags, "who": conf[ent]["who"], "status": "todo",
                                       "notes": cal_notes("", "", f["cal"]["loc"])})
                            if not n:
                                raise ValueError("ungültig: Beginn %s, Ende %s" % (f["start"], f["end"]))
                            n["log"] = log(n, "Aus Kalender „%s“ übernommen" % name)
                            T[i] = n
                            changed += 1
                            continue
                        if old.get("del") and old.get("log") and old["log"][-1].get("x") == CAL_GONE and conf[ent]["on"]:
                            old = dict(old, **{"del": False, "delAt": ""})  # vom Abgleich entfernt (z. B. Kalender kurz abgewählt): wieder da
                            old["log"] = log(old, "Termin wieder im Kalender")
                            T[i] = old
                            changed += 1
                        if old.get("del") or old.get("status") == "done":
                            continue  # vom Nutzer gelöscht oder abgeschlossen: nicht mehr anfassen
                        oc = old.get("cal") or {}
                        n = dict(old, title=f["title"], start=f["start"], end=f["end"], cal=f["cal"],
                                 tags=list(dict.fromkeys(tags + [x for x in old.get("tags", []) if x not in tags]))[:20],
                                 notes=cal_notes(old.get("notes", ""), oc.get("loc", ""), f["cal"]["loc"]))
                        n["area"] = n["tags"][0]
                        if any(n.get(k) != old.get(k) for k in ("title", "start", "end", "notes", "cal", "tags")):
                            if (n["start"], n["end"]) != (old["start"], old["end"]):
                                n["log"] = log(old, "Termin im Kalender verschoben")
                            n["v"] = old.get("v", 0) + 1
                            T[i] = n
                            changed += 1
                    except Exception as e:
                        st_["skip"] += 1
                        st_["why"] = st_["why"] or scrub("%s: %s" % (type(e).__name__, e))[:160]
                        if st_["skip"] == 1:
                            diag("error", "kalender", "Termin übersprungen: %s" % st_["why"], cal=anon(ent, "Kalender"), form=json.dumps(shape(ev))[:300])
            for i, t in list(T.items()):
                c = t.get("cal")
                if not c or t.get("del") or t.get("status") == "done":
                    continue
                src = c.get("src")
                gone = (src in got and i not in seen and t["end"] >= today) or (not conf.get(src, {}).get("on") and src in names and t["start"] >= today)
                if gone:
                    T[i] = dict(t, **{"del": True, "delAt": today, "v": t.get("v", 0) + 1, "log": log(t, CAL_GONE)})
                    changed += 1
                elif not str(t.get("who") or "").strip() and (c.get("end") or t["end"]) < (stamp if "T" in (c.get("end") or "") else today):
                    T[i] = dict(t, status="done", v=t.get("v", 0) + 1, log=log(t, "Status: Offen → Erledigt (Termin vorbei)"))
                    changed += 1
            if changed:
                if not any(x.get("n") == CAL_TAG and not x.get("p") for x in state["tags"]):
                    state["tags"] = state["tags"] + [{"n": CAL_TAG, "c": "lilac"}]
                state["rev"] += 1
                save()
        CAL_STATE["last"] = utc
        CAL_STATE["err"] = err
        CAL_STATE["stat"] = stat
        for ent, x in stat.items():
            diag("info", "kalender", "Abgleich", cal=anon(ent, "Kalender"), gefunden=x["found"], aufgaben=x["tasks"], uebersprungen=x["skip"],
                 geaendert=changed, ms=CAL_MS.get(ent, 0))
            if x["skip"] or changed:
                print("Kalender %s: %d Termine gefunden, %d als Aufgaben, %d übersprungen%s, %d Aufgaben geändert" % (
                    ent, x["found"], x["tasks"], x["skip"], (" (" + x["why"] + ")") if x["why"] else "", changed), flush=True)
        return changed



# ---- Schnelleingabe (gleiche Regeln wie im Browser, siehe parseQuick in src/js/20-schnelleingabe.js)
# Getippt: „Zaun streichen Sa #Garten +Haus !1 @Melanie“ · gesprochen: „Zaun streichen am Samstag Tag Garten Priorität eins“
QWD = (("mo", "montag"), ("di", "dienstag"), ("mi", "mittwoch"), ("do", "donnerstag"), ("fr", "freitag"), ("sa", "samstag"), ("so", "sonntag"))
WDS = ("Mo", "Di", "Mi", "Do", "Fr", "Sa", "So")
MON = ("januar", "februar", "märz", "april", "mai", "juni", "juli", "august", "september", "oktober", "november", "dezember")
NUMW = {"ein": 1, "eine": 1, "einen": 1, "einem": 1, "eins": 1, "zwei": 2, "drei": 3, "vier": 4, "fünf": 5, "sechs": 6, "sieben": 7,
        "acht": 8, "neun": 9, "zehn": 10, "elf": 11, "zwölf": 12, "vierzehn": 14}
_ORD = ["erst", "zweit", "dritt", "viert", "fünft", "sechst", "siebt", "acht", "neunt", "zehnt", "elft", "zwölft", "dreizehnt", "vierzehnt",
        "fünfzehnt", "sechzehnt", "siebzehnt", "achtzehnt", "neunzehnt", "zwanzigst"]
_ORD += [p + "undzwanzigst" for p in ("ein", "zwei", "drei", "vier", "fünf", "sechs", "sieben", "acht", "neun")] + ["dreißigst", "einunddreißigst"]
ORDW = {stem + end: n + 1 for n, stem in enumerate(_ORD) for end in ("e", "en", "er", "es", "em")}
ORDW["siebente"] = ORDW["siebenten"] = 7


def _qn(x):
    return re.sub(r"[.,;:!?]+$", "", str(x or "")).lower()


def _qname(x, names):
    x = re.sub(r"[.,;:!?]+$", "", x.replace("_", " ")).strip()
    lo = x.lower()
    for n in names:
        if n.lower() == lo:
            return n
    pre = [n for n in names if n.lower().startswith(lo)]
    if len(pre) == 1:
        return pre[0]
    return x[:1].upper() + x[1:]


def _qknown(x, names):
    # gesprochenes „Tag Garten“ / „Projekt Haus“: nur bekannte Namen (mind. 3 Buchstaben), sonst gehört das Wort zum Titel
    lo = _qn(x)
    if len(lo) < 3:
        return None
    for n in names:
        if n.lower() == lo:
            return n
    pre = [n for n in names if n.lower().startswith(lo)]
    return pre[0] if len(pre) == 1 else None


def _qnum(x):
    x = _qn(x)
    return int(x) if re.fullmatch(r"\d{1,3}", x) else NUMW.get(x)


def _qday(d, mo, y, today, explicit):
    try:
        r = datetime.date(y, mo, d)
    except ValueError:
        return None
    if not explicit and r < today:
        try:
            r = datetime.date(y + 1, mo, d)
        except ValueError:
            pass
    return r


def _qdate_at(w, i, today):
    td = datetime.timedelta
    x, raw = _qn(w[i]), re.sub(r"[,;:!?]+$", "", w[i])
    nx = _qn(w[i + 1]) if i + 1 < len(w) else ""
    if x in ("am", "zum", "ab") and i + 1 < len(w):
        r = _qdate_at(w, i + 1, today)
        return (r[0], r[1] + 1) if r else None
    if x == "heute":
        return today, 1
    if x == "morgen":
        return today + td(1), 1
    if x in ("übermorgen", "uebermorgen"):
        return today + td(2), 1
    if x == "wochenende":
        return today + td((5 - today.weekday()) % 7), 1
    if x in ("nächste", "naechste", "nächsten", "kommende", "kommenden") and nx == "woche":
        return today + td(7 - today.weekday()), 2
    if x == "in" and i + 2 < len(w) and _qnum(w[i + 1]) is not None:
        k, u = _qnum(w[i + 1]), _qn(w[i + 2])
        if u in ("tag", "tagen"):
            return today + td(k), 3
        if u in ("woche", "wochen"):
            return today + td(7 * k), 3
    for idx, (a, b) in enumerate(QWD):
        if x == b or raw.rstrip(".") == a.capitalize():
            return today + td((idx - today.weekday()) % 7), 1
    m = re.fullmatch(r"(\d{1,2})\.(\d{1,2})\.(\d{2}|\d{4})?", raw)
    if m:
        y = int(m.group(3)) if m.group(3) else today.year
        r = _qday(int(m.group(1)), int(m.group(2)), y + 2000 if y < 100 else y, today, bool(m.group(3)))
        return (r, 1) if r else None
    d = int(raw[:-1]) if re.fullmatch(r"\d{1,2}\.", raw) else ORDW.get(x)
    if d and nx in MON:
        r = _qday(d, MON.index(nx) + 1, today.year, today, False)
        return (r, 2) if r else None
    return None


def parse_quick(text, today, tags, projs, people):
    w = str(text or "").split()
    o = {"tags": [], "who": [], "proj": "", "prio": 0, "date": None, "until": False}
    keep = []
    i = 0
    while i < len(w):
        x = w[i]
        lo = _qn(x)
        nx = w[i + 1] if i + 1 < len(w) else ""
        m = re.fullmatch(r"(?:!|[pP])([1-3])", x)
        if x.startswith("#") and len(x) > 1:
            n = _qname(x[1:], tags)
            if n and n not in o["tags"]:
                o["tags"].append(n[:30])
        elif x.startswith("+") and len(x) > 1:
            o["proj"] = _qname(x[1:], projs)[:30]
        elif x.startswith("@") and len(x) > 1:
            n = _qname(x[1:], people)
            if n and n not in o["who"]:
                o["who"].append(n[:30])
        elif m:
            o["prio"] = int(m.group(1))
        elif re.fullmatch(r"!{1,3}", x):
            o["prio"] = 4 - len(x)
        elif keep and lo in ("priorität", "prio") and _qnum(nx) in (1, 2, 3):
            o["prio"] = _qnum(nx)
            i += 2
            continue
        elif keep and lo in ("tag", "hashtag") and nx and _qknown(nx, tags):
            n = _qknown(nx, tags)
            if n not in o["tags"]:
                o["tags"].append(n)
            i += 2
            continue
        elif keep and lo == "projekt" and nx and _qknown(nx, projs):
            o["proj"] = _qknown(nx, projs)
            i += 2
            continue
        else:
            r = None
            if keep:
                if lo == "bis" and i + 1 < len(w):
                    r = _qdate_at(w, i + 1, today)
                    if r:
                        o["date"], o["until"] = r[0], True
                        i += r[1] + 1
                        continue
                r = _qdate_at(w, i, today)
            if r:
                o["date"], o["until"] = r[0], False
                i += r[1]
                continue
            keep.append(x)
        i += 1
    o["title"] = " ".join(keep)[:200]
    return o


def known_people(tl):
    return list(dict.fromkeys(["Lasse", "Melanie"] + sorted({p.strip() for t in tl for p in str(t.get("who", "")).split(",") if p.strip()})))


def quick_task(text, who_default=""):
    now = datetime.datetime.now(ha["tz"]) if ha["tz"] else datetime.datetime.now()
    today = now.date()
    with LOCK:
        tl = list(state["tasks"].values())
        tags = [x["n"] for x in state["tags"] if not x.get("p")] + sorted({n for t in tl for n in t.get("tags", [])})
        projs = [x["n"] for x in state["tags"] if x.get("p")] + sorted({t.get("proj") for t in tl if t.get("proj")})
    tags, projs = list(dict.fromkeys(tags)), list(dict.fromkeys(projs))
    people = known_people(tl)
    q = parse_quick(text, today, tags, projs, list(dict.fromkeys(people)))
    if not q["title"]:
        raise ValueError("Kein Titel erkannt")
    q["title"] = q["title"][:1].upper() + q["title"][1:]  # Sprachdiktat liefert oft alles klein
    d = q["date"]
    if d is None:
        s = e = today
    elif q["until"]:
        s, e = min(today, d), d
    else:
        s = e = d
    who = q["who"] or ([who_default] if who_default else [])
    t = clean({"id": "q" + secrets.token_hex(5), "title": q["title"], "tags": q["tags"], "proj": q["proj"], "who": ", ".join(who),
               "status": "todo", "prio": q["prio"], "start": s.isoformat(), "end": e.isoformat()})
    when = "heute" if e == today else "morgen" if e == today + datetime.timedelta(1) else "%s, %s" % (WDS[e.weekday()], e.strftime("%d.%m."))
    speech = "„%s“ ist %s %s eingetragen." % (t["title"], "bis" if q["until"] else "für", when)
    return t, speech

BROWSER_LOG = []  # Zeitpunkte der letzten Browser-Fehlermeldungen (Begrenzung)
LOG_LOCK = threading.Lock()
PREFS = os.path.join(D, "prefs.json")  # persönliche Einstellungen je Home-Assistant-Benutzer
PREFS_LOCK = threading.Lock()
PREF_KEYS = ("theme", "design", "font", "me", "sort", "glw", "hwho", "htile", "fun", "stat", "mode", "daily")


# ---- 1.57: Nutzungsstatistik (nur mit Zustimmung je Person, Einstellung „stat“ = "1"). Gezählt wird, WAS benutzt wird
# (Ansicht, Knopf, Art der Änderung, Dauer), nie Inhalte. Person als Kürzel (anon). Datei /data/usage.jsonl, höchstens USAGE_MAX Bytes.
USAGE = os.path.join(D, "usage.jsonl")
USAGE_MAX = 3_000_000
USAGE_LOCK = threading.Lock()
USAGE_KINDS = ("sitzung", "ansicht", "dauer", "klick", "aktion")
USAGE_NAME = re.compile(r"[\w .:=/+#‹›-]{1,60}")


def usage_add(person, events):
    rows = []
    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%MZ")
    for e in events[:200] if isinstance(events, list) else []:
        if not isinstance(e, dict) or e.get("k") not in USAGE_KINDS or not USAGE_NAME.fullmatch(str(e.get("n", ""))):
            continue
        r = {"t": now, "p": person, "k": e["k"], "n": str(e["n"])[:60]}
        for k, rx in (("v", r"[a-z]{2,12}"), ("s", r"[0-9a-f]{6,16}"), ("g", r"[A-Za-z]{2,10}/[A-Za-z -]{2,20}"), ("f", r"[a-z]{2,8}")):
            if re.fullmatch(rx, str(e.get(k, ""))):
                r[k] = e[k]
        if isinstance(e.get("ms"), (int, float)) and 0 <= e["ms"] < 86_400_000:
            r["ms"] = int(e["ms"])
        rows.append(json.dumps(r, ensure_ascii=False))
    if not rows:
        return 0
    with USAGE_LOCK:
        with open(USAGE, "a", encoding="utf-8") as f:
            f.write("\n".join(rows) + "\n")
        if os.path.getsize(USAGE) > USAGE_MAX:  # älteste 40 % verwerfen
            with open(USAGE, encoding="utf-8") as f:
                lines = f.readlines()
            with open(USAGE + ".tmp", "w", encoding="utf-8") as f:
                f.writelines(lines[int(len(lines) * 0.4):])
            os.replace(USAGE + ".tmp", USAGE)
    return len(rows)


def usage_rows():
    out = []
    try:
        with open(USAGE, encoding="utf-8") as f:
            for ln in f:
                try:
                    out.append(json.loads(ln))
                except ValueError:
                    pass
    except OSError:
        pass
    return out


def usage_drop(person):
    with USAGE_LOCK:
        rows = [r for r in usage_rows() if r.get("p") != person]
        with open(USAGE + ".tmp", "w", encoding="utf-8") as f:
            f.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)
        os.replace(USAGE + ".tmp", USAGE)


def usage_summary():
    rows = usage_rows()
    if not rows:
        return {"ereignisse": 0}
    c = collections.Counter("%s:%s" % (r["k"], r["n"]) for r in rows if r["k"] in ("ansicht", "klick", "aktion"))
    return {"ereignisse": len(rows), "von": rows[0]["t"][:10], "bis": rows[-1]["t"][:10],
            "personen": dict(collections.Counter(r["p"] for r in rows)), "haeufigste": c.most_common(40)}


def prefs_all():
    return read_json(PREFS, "Persönliche Einstellungen")


def prefs_save(d):
    tmp = PREFS + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False)
    os.replace(tmp, PREFS)


INGRESS_IP = "172.30.32.2"  # Home-Assistant-Ingress (Supervisor)
LOCAL_SUFFIX = (".local", ".lan", ".home", ".home.arpa", ".internal", ".localdomain", ".fritz.box", ".box", ".intranet", ".localhost")
TRUSTED_HOSTS = set()  # Adressen aus der Home-Assistant-Konfiguration (interne/externe URL)


def host_ok(client_ip, host_header):
    # Schutz gegen DNS-Rebinding: Eine fremde Webseite, deren Name plötzlich auf das Heimnetz zeigt,
    # schickt ihren eigenen Namen im Host-Header. Erlaubt sind Ingress, IP-Adressen und Namen aus dem Heimnetz.
    if client_ip == INGRESS_IP:
        return True
    h = (host_header or "").strip().lower()
    if h.startswith("["):
        h = h[1:h.find("]")] if "]" in h else ""
    elif h.count(":") == 1:
        h = h.rsplit(":", 1)[0]
    if not h:
        return False
    try:
        ipaddress.ip_address(h)
        return True
    except ValueError:
        pass
    return h == "localhost" or "." not in h or h.endswith(LOCAL_SUFFIX) or h in TRUSTED_HOSTS


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def ha_user(self):
        # Angemeldeter Home-Assistant-Benutzer. Nur über Ingress vertrauenswürdig (Port 8099 könnte die Kopfzeilen fälschen).
        if self.client_address[0] != INGRESS_IP and not os.environ.get("TRUST_USER_HEADERS"):
            return None
        uid = (self.headers.get("X-Remote-User-Id") or "").strip()
        if not re.fullmatch(r"[A-Za-z0-9_-]{4,64}", uid):
            return None
        name = (self.headers.get("X-Remote-User-Display-Name") or self.headers.get("X-Remote-User-Name") or "").strip()[:40]
        return {"id": uid, "name": name}

    def guard(self):
        if host_ok(self.client_address[0], self.headers.get("Host")):
            return True
        self.out(403, {"error": "Zugriff über diese Adresse ist nicht erlaubt"})
        return False

    def end_headers(self):
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        super().end_headers()

    def out(self, code, body, ctype="application/json"):
        b = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        if not self.guard():
            return
        try:
            self.get(urlparse(self.path))
        except Exception:
            self.fail("GET", urlparse(self.path).path)

    def get(self, u):
        if u.path.endswith("/api/diag"):
            return self.out(200, self.diag_report())
        if u.path.endswith("/api/usage.csv"):
            # 1.57: Datensatz zum Weitergeben (anonym): eine Zeile je Ereignis
            cols = ("t", "p", "g", "s", "k", "n", "v", "f", "ms")
            body = ("\n".join([";".join(cols)] + [";".join(str(r.get(c, "")) for c in cols) for r in usage_rows()]) + "\n").encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/csv; charset=utf-8")
            self.send_header("Content-Disposition", 'attachment; filename="planner-nutzung.csv"')
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            return self.wfile.write(body)
        if u.path.endswith("/api/calendars"):
            # 1.55: Kalender aus Home Assistant mit Auswahl
            try:
                if not TOKEN:
                    raise RuntimeError("Keine Verbindung zu Home Assistant")
                conf = cal_conf()
                cals = [{**c, "on": conf.get(c["id"], {}).get("on", False), "who": conf.get(c["id"], {}).get("who", ""),
                         "err": CAL_STATE["err"].get(c["id"], ""), "stat": CAL_STATE["stat"].get(c["id"])} for c in cal_list()]
                return self.out(200, {"ok": True, "cals": cals, "last": CAL_STATE["last"], "days": CAL_DAYS})
            except Exception as e:
                return self.out(200, {"ok": False, "error": str(e)[:200], "cals": []})
        if u.path.endswith("/api/ha-notify"):
            try:
                if not TOKEN:
                    raise RuntimeError("Keine Verbindung zu Home Assistant")
                out = []
                for dom in ha_call("GET", "/services") or []:
                    if dom.get("domain") == "notify":
                        for name in sorted((dom.get("services") or {}).keys()):
                            if name not in ("notify", "send_message", "persistent_notification") and re.fullmatch(r"[A-Za-z0-9_]+", name):
                                out.append(name)
                return self.out(200, {"ok": True, "services": out})
            except Exception as e:
                return self.out(200, {"ok": False, "error": str(e)[:200], "services": []})
        if u.path.endswith("/api/gif"):
            g = read_json(GIF_FILE, "GIF des Tages")
            return self.out(200, g if g.get("day") == ai_today() else {})
        if u.path.endswith("/api/sprueche"):
            return self.out(200, memes())
        if u.path.endswith("/api/me"):
            usr = self.ha_user()
            if not usr:
                return self.out(200, {"user": None})
            with PREFS_LOCK:
                pr = prefs_all().get(usr["id"]) or {}
            return self.out(200, {"user": usr["name"], "prefs": pr})
        if u.path.endswith("/api/speech"):
            qs = parse_qs(u.query)
            when = "woche" if (qs.get("when") or [""])[0] == "woche" else "heute"
            return self.out(200, {"speech": speech_summary(when, (qs.get("who") or [""])[0][:30])})
        if u.path.endswith("/api/tasks"):
            q = parse_qs(u.query).get("rev", [""])[0]
            with LOCK:
                if q == str(state["rev"]):
                    return self.out(200, {"rev": state["rev"], "version": version(), "ha": ha_info()})
                return self.out(200, {"rev": state["rev"], "version": version(), "tasks": list(state["tasks"].values()), "tags": state["tags"], "ha": ha_info()})
        if u.path.endswith("/manifest.webmanifest"):
            return self.out(200, {"name": "Planner", "short_name": "Planner", "start_url": "./", "scope": "./", "display": "standalone",
                                  "background_color": "#F5F3EB", "theme_color": "#2D6786", "lang": "de",
                                  "icons": [{"src": "icons/icon-192.png", "sizes": "192x192", "type": "image/png"},
                                            {"src": "icons/icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any maskable"}]},
                            "application/manifest+json")
        mi = re.search(r"/icons/(icon-192|icon-512|apple-touch-icon)\.png$", u.path)
        if mi:
            return self.static(os.path.join(ICONS, mi.group(1) + ".png"))
        mv = re.search(r"/vendor/([a-z0-9][a-z0-9.-]{0,60}\.(?:js|css|woff2))$", u.path)
        if mv and ".." not in mv.group(1):
            return self.static(os.path.join(VENDOR, mv.group(1)), 604800)
        m = re.search(r"/api/file/([A-Za-z0-9_-]{1,40})/([a-f0-9]{12})$", u.path)
        if m:
            with LOCK:
                t = state["tasks"].get(m.group(1))
                meta = next((f for f in (t or {}).get("files", []) if f["id"] == m.group(2)), None)
            p = meta and file_path(m.group(1), m.group(2))
            if not p:
                return self.out(404, {"error": "nicht gefunden"})
            ty = meta["ty"] if meta["ty"] in SAFE else "application/octet-stream"
            with open(p, "rb") as f:
                b = f.read()
            self.send_response(200)
            self.send_header("Content-Type", ty)
            self.send_header("Content-Length", str(len(b)))
            self.send_header("Content-Security-Policy", "sandbox")
            self.send_header("Cache-Control", "private, max-age=3600")
            fn = re.sub(r"[^A-Za-z0-9._-]", "_", meta["n"])
            self.send_header("Content-Disposition", ("inline" if ty in SAFE else "attachment") + '; filename="%s"' % fn)
            self.end_headers()
            self.wfile.write(b)
            return
        with open(INDEX, "rb") as f:
            self.out(200, f.read(), "text/html")

    def static(self, path, max_age=86400):
        """Feste Datei aus dem Add-on ausliefern (Symbole, Bibliotheken, Schriften)."""
        try:
            with open(path, "rb") as f:
                b = f.read()
        except OSError:
            return self.out(404, {"error": "nicht gefunden"})
        self.send_response(200)
        self.send_header("Content-Type", STATIC_TYPES.get(path.rsplit(".", 1)[-1], "application/octet-stream"))
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "public, max-age=%d" % max_age)
        self.end_headers()
        self.wfile.write(b)

    def body(self, limit=2_000_000):
        n = int(self.headers.get("Content-Length", "0"))
        if n < 0 or n > limit:
            raise ValueError
        return json.loads(self.rfile.read(n))

    def csrf_ok(self):
        # Fremde Webseiten können keine eigenen Header ohne Vorabfrage (CORS) senden. So werden
        # Schreibzugriffe aus einem anderen Browser-Tab (CSRF) abgewiesen.
        if self.headers.get("X-Planner") == "1":
            return True
        self.out(403, {"error": "nicht erlaubt"})
        return False

    # POST-Routen: Pfadende → (Methode, größte erlaubte Anfrage in Bytes). Reihenfolge egal, Pfade enden eindeutig.
    POST_ROUTES = {"/api/ai": ("post_ai", 200_000), "/api/me": ("post_me", 20_000), "/api/voice": ("post_voice", 20_000),
                   "/api/quick": ("post_quick", 20_000), "/api/ha-settings": ("post_ha_settings", 50_000),
                   "/api/ha-test": ("post_ha_test", 1_000), "/api/tags": ("post_tags", 200_000), "/api/task": ("post_task", 2_000_000),
                   "/api/import": ("post_import", 25_000_000), "/api/log": ("post_log", 8_000),
                   "/api/gif": ("post_gif", 4_000), "/api/calendars": ("post_calendars", 20_000), "/api/usage": ("post_usage", 60_000)}

    def do_POST(self):
        if not self.guard() or not self.csrf_ok():
            return
        pu = urlparse(self.path)
        try:
            mf = re.search(r"/api/file/([A-Za-z0-9_-]{1,40})$", pu.path)
            if mf:
                return self.post_file(mf.group(1), parse_qs(pu.query))
            route = next((r for suffix, r in self.POST_ROUTES.items() if pu.path.endswith(suffix)), None)
            if not route:
                return self.out(404, {"error": "nicht gefunden"})
            try:
                data = self.body(route[1])
            except Exception:
                return self.out(400, {"error": "ungültige Anfrage"})
            return getattr(self, route[0])(data)
        except Exception:
            self.fail("POST", pu.path)

    def fail(self, method, path):
        """Unerwarteter Fehler: mit Kontext ins Add-on-Protokoll, Browser bekommt 500 statt abgebrochener Verbindung."""
        print("Fehler bei %s %s:\n%s" % (method, path, traceback.format_exc(limit=6)), flush=True)
        tb = traceback.extract_tb(__import__("sys").exc_info()[2])
        diag("error", "server", "%s %s: %s" % (method, urlparse(path).path[-40:], __import__("sys").exc_info()[0].__name__),
             stelle=" < ".join("%s:%d" % (f.name, f.lineno) for f in tb[-3:]))
        try:
            self.out(500, {"error": "Interner Fehler, Details im Add-on-Protokoll"})
        except Exception:
            pass  # Verbindung schon zu

    def post_file(self, tid, q):
        try:
            n = int(self.headers.get("Content-Length", "0"))
            if n <= 0 or n > 20_000_000:
                raise ValueError
            raw = self.rfile.read(n)
        except Exception:
            return self.out(400, {"error": "Datei zu groß oder leer"})
        name = (q.get("name", ["Datei"])[0] or "Datei")[:120]
        ty = (q.get("type", [""])[0] or "")[:60]
        with LOCK:
            if tid not in state["tasks"]:
                return self.out(404, {"error": "Aufgabe nicht gefunden"})
        fid = secrets.token_hex(6)
        for base in (FILES, os.path.join(SHARE, "files")):
            try:
                os.makedirs(os.path.join(base, tid), exist_ok=True)
                with open(os.path.join(base, tid, fid), "wb") as f:
                    f.write(raw)
            except Exception as e:
                print("Datei speichern:", e, flush=True)
                if base == FILES:
                    return self.out(500, {"error": "Speichern nicht möglich"})
        return self.out(200, {"file": {"id": fid, "n": name, "s": len(raw), "ty": ty}})

    def post_ai(self, data):
        try:
            p = data.get("prompt") if isinstance(data, dict) else None
            if not isinstance(p, str) or not p.strip():
                raise RuntimeError("Leere Anfrage")
            return self.out(200, {"ok": True, "data": ai_call(p, bool(data.get("raw")))})
        except Exception as e:
            return self.out(200, {"ok": False, "error": str(e)[:200]})

    def post_me(self, data):
        usr = self.ha_user()
        if not usr:
            return self.out(200, {"ok": False})
        if not isinstance(data, dict):
            return self.out(400, {"error": "Ungültig"})
        with PREFS_LOCK:
            allp = prefs_all()
            mine = allp.get(usr["id"]) if isinstance(allp.get(usr["id"]), dict) else {}
            for k, v in data.items():
                if k in PREF_KEYS and (v is None or isinstance(v, str)):
                    if v is None or v == "":
                        mine.pop(k, None)
                    else:
                        mine[k] = v[:60]
            allp[usr["id"]] = mine
            prefs_save(allp)
        return self.out(200, {"ok": True})

    def post_voice(self, data):
        # Wie /api/quick, versteht zusätzlich „heute“, „Woche“ und „erledigt …“ (für Siri-Kurzbefehle)
        try:
            txt = data.get("text") if isinstance(data, dict) else None
            if not isinstance(txt, str) or not txt.strip():
                raise ValueError("Leerer Text")
            return self.out(200, {"ok": True, "speech": voice_rest(txt[:300], str(data.get("who") or "")[:30], "Siri")})
        except Exception as e:
            return self.out(400, {"ok": False, "error": str(e)[:200], "speech": "Das habe ich nicht verstanden."})

    def post_quick(self, data):
        # Für Siri-Kurzbefehle und Home-Assistant-Sprachsteuerung: {"text": "Zaun streichen Sa #Garten", "who": "Lasse"}
        try:
            txt = data.get("text") if isinstance(data, dict) else None
            if not isinstance(txt, str) or not txt.strip():
                raise ValueError("Leerer Text")
            t, speech = quick_task(txt[:300], str(data.get("who") or "")[:30])
        except Exception as e:
            return self.out(400, {"ok": False, "error": str(e)[:200], "speech": "Das habe ich nicht verstanden."})
        with LOCK:
            t["v"] = 1
            state["tasks"][t["id"]] = t
            state["rev"] += 1
            save()
        return self.out(200, {"ok": True, "task": t, "speech": speech})

    def post_ha_settings(self, data):
        if not isinstance(data, dict):
            return self.out(400, {"error": "Ungültig"})
        st = app_settings()
        if isinstance(data.get("notify"), list):
            st["notify"] = [str(x)[:80] for x in data["notify"][:12] if re.fullmatch(r"[A-Za-z0-9_]+", str(x))]
        if isinstance(data.get("time"), str) and re.fullmatch(r"([01][0-9]|2[0-3]):[0-5][0-9]", data["time"]):
            st["time"] = data["time"]
        if str(data.get("remday", "")) in REMDAYS:
            st["remday"] = str(data["remday"])
        if isinstance(data.get("ai_key"), str):
            k = re.sub(r"\s+", "", data["ai_key"]).strip("\"'„“”")
            if not k:
                st.pop("ai_key", None)
            elif AI_KEY.fullmatch(k):
                st["ai_key"] = k
            else:
                return self.out(400, {"error": "Das sieht nicht wie ein Gemini-Schlüssel aus"})
        if isinstance(data.get("giphy_key"), str):
            k = data["giphy_key"].strip()
            if not k:
                st.pop("giphy_key", None)
            elif re.fullmatch(r"[A-Za-z0-9]{20,64}", k):
                st["giphy_key"] = k
            else:
                return self.out(400, {"error": "Das sieht nicht wie ein GIPHY-Schlüssel aus"})
        if isinstance(data.get("gif_terms"), list):
            st["gif_terms"] = [re.sub(r"\s+", " ", str(x)).strip()[:40] for x in data["gif_terms"][:12] if str(x).strip()]
        if data.get("ai_model") in AI_MODELS:
            st["ai_model"] = data["ai_model"]
        if isinstance(data.get("notify_who"), dict):
            m = st.get("notify_who") if isinstance(st.get("notify_who"), dict) else {}
            for k, v in list(data["notify_who"].items())[:20]:
                if re.fullmatch(r"[A-Za-z0-9_]+", str(k)) and isinstance(v, str):
                    m[str(k)] = v.strip()[:30]
            st["notify_who"] = m
        alexa_changed = isinstance(data.get("alexa"), bool) and data["alexa"] != bool(st.get("alexa"))
        if isinstance(data.get("alexa"), bool):
            st["alexa"] = data["alexa"]
        save_app_settings(st)
        if alexa_changed:
            ws_restart()
        return self.out(200, {"ok": True, "ha": ha_info()})

    def post_ha_test(self, data):
        try:
            if not TOKEN:
                raise RuntimeError("Keine Verbindung zu Home Assistant")
            notify("Testnachricht vom Planner – die Erinnerungen funktionieren.")
            return self.out(200, {"ok": True})
        except Exception as e:
            return self.out(200, {"ok": False, "error": str(e)[:200]})

    def post_tags(self, data):
        with LOCK:
            state["tags"] = clean_tags(data.get("tags", []) if isinstance(data, dict) else [])
            state["rev"] += 1
            save()
            return self.out(200, {"rev": state["rev"], "count": len(state["tags"])})

    def post_task(self, data):
        return self.store([clean(data)], data, check=self.headers.get("X-Check") == "1")

    def post_import(self, data):
        return self.store([clean(t) for t in (data.get("tasks", []) if isinstance(data, dict) else [])], data)

    def store(self, items, data, check=False):
        items = [t for t in items if t]
        if not items:
            return self.out(400, {"error": "ungültige Aufgabe"})
        with LOCK:
            if check:
                old = state["tasks"].get(items[0]["id"])
                try:
                    sent = int(data.get("v", -1))
                except (TypeError, ValueError):
                    sent = -1
                if old is not None and sent >= 0 and sent != old.get("v", 0):
                    return self.out(409, {"error": "konflikt", "task": old})
            for t in items:
                t["v"] = state["tasks"].get(t["id"], {}).get("v", 0) + 1
                state["tasks"][t["id"]] = t
            state["rev"] += 1
            save()
            return self.out(200, {"rev": state["rev"], "count": len(items), "v": items[0]["v"]})

    def diag_report(self):
        """1.56: anonymer Diagnosebericht."""
        with LOCK:
            T = list(state["tasks"].values())
            tags = state["tags"]
        live = [t for t in T if not t.get("del")]
        cnt = lambda f: sum(1 for t in live if f(t))
        people = sorted({w.strip() for t in live for w in str(t.get("who") or "").split(",") if w.strip()})
        conf = cal_conf()
        cals = []
        for ent, c in conf.items():
            st_ = CAL_STATE["stat"].get(ent) or {}
            cals.append({"kalender": anon(ent, "Kalender"), "an": c["on"], "person_fest": bool(c["who"]), **{k: st_.get(k) for k in ("found", "tasks", "skip")},
                         "grund": st_.get("why", ""), "fehler": scrub(CAL_STATE["err"].get(ent, "")), "ms": CAL_MS.get(ent),
                         "aufgaben_offen": cnt(lambda t: (t.get("cal") or {}).get("src") == ent and t.get("status") != "done"),
                         "aufgaben_papierkorb": sum(1 for t in T if t.get("del") and (t.get("cal") or {}).get("src") == ent),
                         "form_der_termine": CAL_SHAPE.get(ent)})
        today = datetime.date.today().isoformat()
        return {"bericht": "Planner-Diagnose (anonym: ohne Titel, Notizen, Namen, Orte)", "version": version(),
                "erstellt": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%MZ"), "zeitzone": str(ha["tz"] or "?"),
                "home_assistant": {"verbunden": bool(TOKEN), **{k: bool(v) for k, v in ha_info().items() if isinstance(v, (bool, int)) and k != "cal"}},
                "aufgaben": {"gesamt": len(live), "offen": cnt(lambda t: t.get("status") == "todo"), "in_arbeit": cnt(lambda t: t.get("status") == "doing"),
                             "erledigt": cnt(lambda t: t.get("status") == "done" and not t.get("fail")), "nicht_geschafft": cnt(lambda t: t.get("fail")),
                             "ueberfaellig": cnt(lambda t: t.get("status") != "done" and t.get("end", "9") < today), "papierkorb": len(T) - len(live),
                             "archiv": cnt(lambda t: t.get("arch")), "sammelkorb": cnt(lambda t: t.get("inbox")), "aus_kalender": cnt(lambda t: t.get("cal")),
                             "wiederkehrend": cnt(lambda t: t.get("rec")), "mit_vorgaengern": cnt(lambda t: t.get("deps")), "ohne_zustaendigen": cnt(lambda t: not t.get("who")),
                             "mit_checkliste": cnt(lambda t: t.get("checklist")), "mit_dateien": cnt(lambda t: t.get("files"))},
                "personen": [anon(p, "Person") for p in people], "tags": len(tags), "projekte": len({t.get("proj") for t in live if t.get("proj")}),
                "kalender": cals, "nutzung": usage_summary(), "ereignisse": list(DIAG)[-150:]}

    def usage_person(self, data):
        """Kürzel der Person, wenn sie zugestimmt hat; sonst None. Ohne Home-Assistant-Anmeldung (Port 8099) zählt das Gerät."""
        usr = self.ha_user()
        if usr:
            p = prefs_all().get(usr["id"])
            return anon(usr["id"], "Person") if isinstance(p, dict) and p.get("stat") == "1" else None
        dev = str((data or {}).get("dev") or "")
        return anon("geraet:" + dev, "Geraet") if re.fullmatch(r"[0-9a-f]{12,32}", dev) and (data or {}).get("ok") is True else None

    def post_usage(self, data):
        d = data if isinstance(data, dict) else {}
        if d.get("clear"):
            usr = self.ha_user()
            dev = str(d.get("dev") or "")
            who = anon(usr["id"], "Person") if usr else anon("geraet:" + dev, "Geraet") if re.fullmatch(r"[0-9a-f]{12,32}", dev) else None
            if who:
                usage_drop(who)
            return self.out(200, {"ok": True})
        who = self.usage_person(d)
        return self.out(200, {"ok": True, "n": usage_add(who, d.get("e")) if who else 0})

    def post_calendars(self, data):
        """1.55: Auswahl speichern ({"cal": {"calendar.x": {"on": bool, "who": "Name"}}}) und sofort abgleichen. {"sync": true} gleicht nur ab."""
        d = data if isinstance(data, dict) else {}
        if isinstance(d.get("cal"), dict):
            st = app_settings()
            cur = st.get("cal") if isinstance(st.get("cal"), dict) else {}
            for k, v in list(d["cal"].items())[:40]:
                if CAL_ENT.fullmatch(str(k)) and isinstance(v, dict):
                    cur[k] = {"on": bool(v.get("on")), "who": re.sub(r"[^\w ÄÖÜäöüß.-]", "", str(v.get("who") or ""))[:30]}
            st["cal"] = cur
            save_app_settings(st)
        try:
            n = cal_sync()
        except Exception as e:
            return self.out(200, {"ok": False, "error": str(e)[:200]})
        return self.out(200, {"ok": True, "changed": n, "err": CAL_STATE["err"]})

    def post_gif(self, data):
        # GIF je Lage und Tag (für alle gleich), ausgesucht im Browser über GIPHY. Nur Adressen von GIPHY. {"reset": true} löscht.
        d = data if isinstance(data, dict) else {}
        if d.get("reset"):
            try:
                os.remove(GIF_FILE)
            except OSError:
                pass
            return self.out(200, {"ok": True})
        kind, url = str(d.get("kind") or ""), str(d.get("url") or "")
        if kind not in MEME_KINDS or not re.fullmatch(r"https://media[0-9]?\.giphy\.com/[A-Za-z0-9/_.\-?=&]{5,400}", url):
            return self.out(400, {"error": "Nur GIFs von GIPHY"})
        g = {"url": url, "title": str(d.get("title") or "")[:120], "name": str(d.get("name") or "")[:40], "term": str(d.get("term") or "")[:50],
             "link": str(d.get("link") or "")[:200] if str(d.get("link") or "").startswith("https://giphy.com/") else ""}
        with LOCK:
            cur = read_json(GIF_FILE, "GIF des Tages")
            if cur.get("day") != ai_today() or not isinstance(cur.get("by"), dict):
                cur = {"day": ai_today(), "by": {}}
            if kind not in cur["by"] or d.get("replace"):  # sonst: anderes Gerät war schneller, alle sehen dasselbe GIF
                cur["by"][kind] = g
                tmp = GIF_FILE + ".tmp"
                with open(tmp, "w", encoding="utf-8") as f:
                    json.dump(cur, f, ensure_ascii=False)
                os.replace(tmp, GIF_FILE)
        return self.out(200, cur)

    def post_log(self, data):
        # Skriptfehler aus dem Browser ins Add-on-Protokoll (Home Assistant → Add-on → Protokoll). Höchstens 30 pro Stunde.
        now = time.time()
        with LOG_LOCK:
            BROWSER_LOG[:] = [x for x in BROWSER_LOG if now - x < 3600]
            if len(BROWSER_LOG) >= 30:
                return self.out(429, {"ok": False})
            BROWSER_LOG.append(now)
        d = data if isinstance(data, dict) else {}
        one = lambda k, n: re.sub(r"[\x00-\x1f\x7f]+", " ", str(d.get(k) or ""))[:n].strip()
        usr = self.ha_user()
        print("Browser-Fehler: %s | %s | Ansicht %s | Version %s | %s%s" % (one("msg", 400), one("where", 160), one("view", 20), one("ver", 20),
              one("ua", 120), " | " + usr["name"] if usr else ""), flush=True)
        diag("error", "browser", one("msg", 300), wo=one("where", 160), ansicht=one("view", 20), version=one("ver", 20), geraet=ua_kind(one("ua", 200)))
        return self.out(200, {"ok": True})

    def do_DELETE(self):
        if not self.guard() or not self.csrf_ok():
            return
        try:
            self.delete()
        except Exception:
            self.fail("DELETE", urlparse(self.path).path)

    def delete(self):
        mf = re.search(r"/api/file/([A-Za-z0-9_-]{1,40})/([a-f0-9]{12})$", urlparse(self.path).path)
        if mf:
            drop_files(mf.group(1), mf.group(2))
            return self.out(200, {"ok": True})
        m = re.search(r"/api/task/([A-Za-z0-9_-]{1,40})$", urlparse(self.path).path)
        if not m:
            return self.out(404, {"error": "nicht gefunden"})
        i = m.group(1)
        with LOCK:
            state["tasks"].pop(i, None)
            drop_files(i)
            for t in state["tasks"].values():
                t["deps"] = [d for d in t.get("deps", []) if d != i]
            state["rev"] += 1
            save()
            self.out(200, {"rev": state["rev"]})


if __name__ == "__main__":
    load()
    if state["tasks"]:
        save()  # bestehende Daten beim Start einmal in den Share-Spiegel kopieren
    print("Planner %s läuft auf Port %d, Daten in %s" % (version(), PORT, D), flush=True)
    threading.Thread(target=ha_loop, daemon=True).start()
    if TOKEN:
        threading.Thread(target=ws_loop, daemon=True).start()
    ThreadingHTTPServer(("0.0.0.0", PORT), H).serve_forever()
