"""SQLite-lager: grants, opgaver, hændelser og beslutninger. Ligger i /data, så det overlever genstart og kommer med i HA-backups."""
import sqlite3
import time

DB_PATH = "/data/assistent.db"


def _conn():
    c = sqlite3.connect(DB_PATH)
    c.row_factory = sqlite3.Row
    return c


def now():
    return time.strftime("%Y-%m-%d %H:%M:%S")


def init():
    with _conn() as c:
        c.executescript(
            """
            CREATE TABLE IF NOT EXISTS grants (
                id INTEGER PRIMARY KEY, agent TEXT, tool TEXT, level TEXT,
                granted_at TEXT, note TEXT);
            CREATE TABLE IF NOT EXISTS tasks (
                id INTEGER PRIMARY KEY, tool_use_id TEXT, agent TEXT, description TEXT,
                status TEXT, started_at TEXT, ended_at TEXT);
            CREATE TABLE IF NOT EXISTS events (
                id INTEGER PRIMARY KEY, ts TEXT, agent TEXT, kind TEXT, detail TEXT);
            CREATE TABLE IF NOT EXISTS decisions (
                id INTEGER PRIMARY KEY, ts TEXT, text TEXT);
            CREATE TABLE IF NOT EXISTS state (
                key TEXT PRIMARY KEY, value TEXT);
            """
        )
        # v0.3: grants gælder pr. scope (f.eks. HA-domænet "light"), ikke hele værktøjet.
        cols = [r["name"] for r in c.execute("PRAGMA table_info(grants)")]
        if "scope" not in cols:
            c.execute("ALTER TABLE grants ADD COLUMN scope TEXT")
        # Brede grants til call_service fra v0.2 fjernes: de gav adgang til alle services.
        c.execute("DELETE FROM grants WHERE tool='mcp__ha__call_service' AND (scope IS NULL OR scope='*')")
        # Opgaver der stadig stod som "running" ved sidste stop, er afbrudt.
        c.execute("UPDATE tasks SET status='afbrudt', ended_at=? WHERE status='running'", (now(),))


# ---------- Kill switch ----------
# Ligger i databasen, så den også gælder efter en genstart.

def set_killed(killed: bool, by: str, reason: str = ""):
    with _conn() as c:
        c.execute(
            "INSERT OR REPLACE INTO state (key, value) VALUES ('killed', ?)",
            ("1" if killed else "0",),
        )
    log_event(by, "KILL SWITCH" if killed else "genoptaget", reason)


def is_killed() -> bool:
    with _conn() as c:
        row = c.execute("SELECT value FROM state WHERE key='killed'").fetchone()
        return bool(row and row["value"] == "1")


def recent_events(limit: int = 50):
    with _conn() as c:
        rows = c.execute("SELECT * FROM events ORDER BY id DESC LIMIT ?", (limit,))
        return [dict(r) for r in rows]


def has_grant(tool: str, scope: str = "*") -> bool:
    with _conn() as c:
        return c.execute(
            "SELECT 1 FROM grants WHERE tool=? AND scope=?", (tool, scope)
        ).fetchone() is not None


def add_grant(agent: str, tool: str, scope: str = "*", level: str = "udfør", note: str = ""):
    with _conn() as c:
        c.execute(
            "INSERT INTO grants (agent, tool, scope, level, granted_at, note) VALUES (?,?,?,?,?,?)",
            (agent, tool, scope, level, now(), note),
        )


def list_grants():
    with _conn() as c:
        return [dict(r) for r in c.execute("SELECT * FROM grants ORDER BY id DESC")]


def log_event(agent: str, kind: str, detail: str):
    with _conn() as c:
        c.execute(
            "INSERT INTO events (ts, agent, kind, detail) VALUES (?,?,?,?)",
            (now(), agent, kind, detail[:500]),
        )


def task_start(tool_use_id: str, agent: str, description: str):
    with _conn() as c:
        c.execute(
            "INSERT INTO tasks (tool_use_id, agent, description, status, started_at) VALUES (?,?,?,?,?)",
            (tool_use_id, agent, description, "running", now()),
        )


def task_end(tool_use_id: str):
    with _conn() as c:
        c.execute(
            "UPDATE tasks SET status='færdig', ended_at=? WHERE tool_use_id=?",
            (now(), tool_use_id),
        )


def add_decision(text: str):
    with _conn() as c:
        c.execute("INSERT INTO decisions (ts, text) VALUES (?,?)", (now(), text))


def search_decisions(query: str, limit: int = 20):
    with _conn() as c:
        rows = c.execute(
            "SELECT ts, text FROM decisions WHERE text LIKE ? ORDER BY id DESC LIMIT ?",
            (f"%{query}%", limit),
        )
        return [dict(r) for r in rows]


def snapshot():
    with _conn() as c:
        return {
            "killed": is_killed(),
            "running": [dict(r) for r in c.execute("SELECT * FROM tasks WHERE status='running'")],
            "tasks": [dict(r) for r in c.execute("SELECT * FROM tasks ORDER BY id DESC LIMIT 15")],
            "events": [dict(r) for r in c.execute("SELECT * FROM events ORDER BY id DESC LIMIT 30")],
            "grants": [dict(r) for r in c.execute("SELECT * FROM grants ORDER BY id DESC")],
            "decisions": [dict(r) for r in c.execute("SELECT * FROM decisions ORDER BY id DESC LIMIT 10")],
        }


# ---------- Små nøgle/værdi-indstillinger (f.eks. Google-adgang) ----------

def get_value(key: str) -> str | None:
    with _conn() as c:
        row = c.execute("SELECT value FROM state WHERE key=?", (key,)).fetchone()
        return row["value"] if row else None


def set_value(key: str, value: str | None):
    with _conn() as c:
        if value is None:
            c.execute("DELETE FROM state WHERE key=?", (key,))
        else:
            c.execute("INSERT OR REPLACE INTO state (key, value) VALUES (?, ?)", (key, value))
