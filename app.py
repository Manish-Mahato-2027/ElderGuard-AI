"""ElderGuard AI server. Run: python app.py  ->  http://localhost:8000"""
import json, math, os, time, urllib.error, urllib.request
import sqlite3
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from model import fall_probability

PAGE = Path(__file__).with_name("index.html")
DB = Path(os.environ.get("ELDERGUARD_DB", Path(__file__).with_name("elderguard.db")))
ALERTS = []

def init_db():
    DB.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(DB)) as db:
        with db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    level TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    text TEXT NOT NULL
                )
            """)
            db.execute("""
                CREATE TABLE IF NOT EXISTS presence_sessions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    started_at TEXT NOT NULL,
                    ended_at TEXT,
                    started_epoch REAL NOT NULL,
                    ended_epoch REAL,
                    max_people INTEGER NOT NULL
                )
            """)

def record_event(level, event_type, text):
    timestamp = time.strftime("%Y-%m-%d %H:%M:%S")
    with closing(sqlite3.connect(DB)) as db:
        with db:
            db.execute(
                "INSERT INTO history (timestamp, level, event_type, text) VALUES (?, ?, ?, ?)",
                (timestamp, level, event_type, text)
            )
    return {"level": level, "text": text, "time": time.strftime("%H:%M:%S"), "timestamp": timestamp, "event_type": event_type}

def get_history(limit=200):
    if isinstance(limit, bool):
        raise ValueError
    limit = max(1, min(int(limit), 1000))
    with closing(sqlite3.connect(DB)) as db:
        db.row_factory = sqlite3.Row
        rows = db.execute(
            "SELECT timestamp, level, event_type, text FROM history ORDER BY id DESC LIMIT ?",
            (limit,)
        ).fetchall()
    return [dict(row) for row in rows]

def update_presence(person_count):
    now = time.time()
    timestamp = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now))
    event_text = None
    with closing(sqlite3.connect(DB)) as db:
        with db:
            db.row_factory = sqlite3.Row
            active = db.execute(
                "SELECT id, started_epoch, max_people FROM presence_sessions "
                "WHERE ended_epoch IS NULL ORDER BY id DESC LIMIT 1"
            ).fetchone()
            if person_count > 0:
                if active is None:
                    db.execute(
                        "INSERT INTO presence_sessions "
                        "(started_at, started_epoch, max_people) VALUES (?, ?, ?)",
                        (timestamp, now, person_count)
                    )
                    event_text = f"Presence started: {person_count} person(s) detected"
                elif person_count > active["max_people"]:
                    db.execute(
                        "UPDATE presence_sessions SET max_people = ? WHERE id = ?",
                        (person_count, active["id"])
                    )
            elif active is not None:
                duration = max(0, round(now - active["started_epoch"]))
                db.execute(
                    "UPDATE presence_sessions SET ended_at = ?, ended_epoch = ? WHERE id = ?",
                    (timestamp, now, active["id"])
                )
                event_text = f"Presence ended after {duration} seconds; up to {active['max_people']} person(s)"
    if event_text:
        record_event("info", "presence", event_text)
    return get_presence()

def get_presence(limit=100):
    if isinstance(limit, bool):
        raise ValueError
    limit = max(1, min(int(limit), 1000))
    with closing(sqlite3.connect(DB)) as db:
        db.row_factory = sqlite3.Row
        rows = db.execute(
            "SELECT id, started_at, ended_at, started_epoch, ended_epoch, max_people "
            "FROM presence_sessions ORDER BY id DESC LIMIT ?",
            (limit,)
        ).fetchall()
    now = time.time()
    return [{
        "started_at": row["started_at"],
        "ended_at": row["ended_at"] or "Present",
        "duration_seconds": max(0, round((row["ended_epoch"] or now) - row["started_epoch"])),
        "max_people": row["max_people"],
        "active": row["ended_epoch"] is None
    } for row in rows]

init_db()

def alert(level, text):
    item = record_event(level, "alert", text)
    ALERTS.insert(0, item)
    del ALERTS[50:]

def check_vitals(hr, spo2, temp):
    # Illustrative thresholds; set real ones with a clinician.
    found = []
    if hr < 50 or hr > 120: found.append(f"Heart rate {hr:g} bpm")
    if spo2 < 92: found.append(f"Oxygen {spo2:g}%")
    if temp < 35 or temp > 38: found.append(f"Temperature {temp:g} °C")
    return found

def finite_number(value, name):
    if isinstance(value, bool):
        raise ValueError
    number = float(value)
    if not math.isfinite(number):
        raise ValueError
    return number

def person_count(value):
    if isinstance(value, bool):
        raise ValueError
    count = int(value)
    if count != float(value) or count < 0 or count > 100000:
        raise ValueError
    return count

def feather_answer(message):
    text = str(message).strip()
    if not text:
        return "Ask me about alerts, presence, fall checks, or vital signs."
    lower = text.lower()
    if any(word in lower for word in ("hello", "hi", "hey")):
        return "Hello. I’m ElderGuard AI, your local care assistant. What would you like to check?"
    if "alert" in lower or "sos" in lower:
        recent = ALERTS[:5]
        if not recent:
            return "There are no recent alerts in this session."
        summary = "; ".join(f"{item['level']}: {item['text']}" for item in recent)
        return f"Recent alerts: {summary}"
    if "presence" in lower or "person" in lower:
        sessions = get_presence(1)
        if not sessions:
            return "No presence sessions have been recorded."
        current = sessions[0]
        status = "currently present" if current["active"] else "not currently present"
        return f"There are {status}. The latest session saw up to {current['max_people']} person(s)."
    if "fall" in lower:
        return "Use the Movement analysis check and enter impact, stillness, and tilt values. It is a demo model, not a medical diagnosis."
    if "vital" in lower or "heart" in lower or "oxygen" in lower or "temperature" in lower:
        return "Use Health & Movement Checks to enter heart rate, oxygen, and temperature. ElderGuard AI only applies the demo thresholds shown in the app."
    if "camera" in lower or "record" in lower:
        return "Start the webcam to enable local person detection. Video is processed in the browser and recordings stay local until downloaded."
    if any(word in lower for word in ("who", "what are you", "help")):
        return "I’m ElderGuard AI, a local rule-based assistant. I can summarize alerts and presence, and explain fall checks, vitals, camera use, and SOS."
    return "I can help with alerts, presence, fall checks, vital signs, camera monitoring, or SOS. Try asking one of those topics."

def gemini_answer(message):
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        return None
    model = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash").strip()
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
    prompt = (
        "You are ElderGuard AI, a local elder-care dashboard assistant. "
        "Give concise, practical information. This is a demo, not a medical device or emergency service. "
        "Never diagnose, and advise contacting a clinician or emergency services for real symptoms or emergencies. "
        f"User: {message}"
    )
    payload = json.dumps({
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.3, "maxOutputTokens": 300}
    }).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST"
    )
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            result = json.loads(response.read().decode("utf-8"))
        candidates = result.get("candidates") or []
        parts = candidates[0].get("content", {}).get("parts", []) if candidates else []
        reply = " ".join(str(part.get("text", "")).strip() for part in parts if part.get("text"))
        return reply.strip() or None
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, json.JSONDecodeError, KeyError, IndexError):
        return None

def groq_answer(message):
    api_key = os.environ.get("GROQ_API_KEY", "").strip()
    if not api_key:
        return None
    model = os.environ.get("GROQ_MODEL", "llama-3.3-70b-versatile").strip()
    url = "https://api.groq.com/openai/v1/chat/completions"
    payload = json.dumps({
        "model": model,
        "temperature": 0.3,
        "max_tokens": 300,
        "messages": [
            {
                "role": "system",
                "content": (
                    "You are ElderGuard AI, a local elder-care dashboard assistant. "
                    "Give concise, practical information. This is a demo, not a medical device or emergency service. "
                    "Never diagnose, and advise contacting a clinician or emergency services for real symptoms or emergencies."
                )
            },
            {"role": "user", "content": message}
        ]
    }).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=payload,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json"
        },
        method="POST"
    )
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            result = json.loads(response.read().decode("utf-8"))
        choices = result.get("choices") or []
        reply = choices[0].get("message", {}).get("content", "").strip()
        return reply or None
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, json.JSONDecodeError, KeyError, IndexError):
        return None

def handle(path, d):
    if not isinstance(d, dict):
        raise TypeError
    if path == "/api/presence":
        count = person_count(d["person_count"])
        return {"sessions": update_presence(count)}
    if path == "/api/record":
        level = str(d.get("level", "info"))
        event_type = str(d.get("event_type", "activity"))
        text = str(d.get("text", "Activity recorded"))
        item = record_event(level, event_type, text)
        return {"ok": True, "item": item}
    if path == "/api/detection":
        count = person_count(d["person_count"])
        if count == 0:
            alert("warning", "No person detected for 10 seconds")
        return {"person_count": count}
    if path == "/api/motion":
        peak_g, stillness_s, tilt_deg = (
            finite_number(d[k], k) for k in ("peak_g", "stillness_s", "tilt_deg")
        )
        if peak_g < 0 or peak_g > 20 or stillness_s < 0 or stillness_s > 86400 or tilt_deg < 0 or tilt_deg > 180:
            raise ValueError
        p = fall_probability(peak_g, stillness_s, tilt_deg)
        if p > 0.7: alert("urgent", f"Possible fall ({p:.0%})")
        return {"fall_probability": round(p, 3)}
    if path == "/api/vitals":
        hr, spo2, temp = (
            finite_number(d[k], k) for k in ("hr", "spo2", "temp")
        )
        if hr < 20 or hr > 300 or spo2 < 50 or spo2 > 100 or temp < 20 or temp > 45:
            raise ValueError
        found = check_vitals(hr, spo2, temp)
        if found: alert("warning", "Check vitals: " + ", ".join(found))
        return {"abnormal": found}
    if path == "/api/sos":
        alert("urgent", "SOS button pressed")
        return {"ok": True}
    if path == "/api/assistant":
        message = str(d.get("message", "")).strip()
        reply = groq_answer(message) or gemini_answer(message)
        return {"reply": reply or feather_answer(message)}
    return None

class Handler(BaseHTTPRequestHandler):
    def send(self, code, body, kind="application/json"):
        raw = body.encode() if isinstance(body, str) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        if self.path == "/": self.send(200, PAGE.read_text(encoding="utf-8"), "text/html")
        elif self.path == "/api/alerts": self.send(200, ALERTS)
        elif self.path == "/api/history": self.send(200, get_history())
        elif self.path == "/api/presence": self.send(200, get_presence())
        else: self.send(404, {"error": "not found"})

    def do_POST(self):
        # Requiring JSON blocks cross-site form posts.
        if not self.headers.get("Content-Type", "").startswith("application/json"):
            return self.send(415, {"error": "send JSON"})
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0 or length > 1024 * 1024:
                return self.send(400, {"error": "missing or invalid values"})
            data = json.loads(self.rfile.read(length).decode("utf-8"))
            result = handle(self.path, data)
        except (ValueError, KeyError, TypeError, json.JSONDecodeError, UnicodeDecodeError):
            return self.send(400, {"error": "missing or invalid values"})
        self.send(200 if result else 404, result or {"error": "not found"})

if __name__ == "__main__":
    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", "8000"))
    print(f"ElderGuard AI running at http://{host}:{port}")
    ThreadingHTTPServer((host, port), Handler).serve_forever()
