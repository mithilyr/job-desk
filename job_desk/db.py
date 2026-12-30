"""SQLite storage. Each call opens its own connection, so any thread can use it."""

import json
import os
import re
import sqlite3
import sys
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path

JSON_FIELDS = ("missing", "demands", "cv")


def data_dir() -> Path:
    """Where the database and CVs live. JOB_DESK_HOME overrides it."""
    if os.environ.get("JOB_DESK_HOME"):
        d = Path(os.environ["JOB_DESK_HOME"])
    elif sys.platform == "win32":
        d = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "JobDesk"
    elif sys.platform == "darwin":
        d = Path.home() / "Library" / "Application Support" / "JobDesk"
    else:
        d = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "job-desk"
    d.mkdir(parents=True, exist_ok=True)
    if sys.platform != "win32":
        d.chmod(0o700)
    return d


@contextmanager
def connect():
    con = sqlite3.connect(data_dir() / "jobdesk.db", timeout=20)
    con.row_factory = sqlite3.Row
    try:
        with con:
            yield con
    finally:
        con.close()


def init():
    with connect() as con:
        con.executescript((Path(__file__).parent / "schema.sql").read_text("utf-8"))
    saved = get("settings")
    if saved and not get("has_lk_employers"):  # added in 0.3.0: switch it on for people who already use the Sri Lankan sources
        if "itpro_lk" in saved.get("sources", []) and "lk_employers" not in saved["sources"]:
            put("settings", {**saved, "sources": [*saved["sources"], "lk_employers"]})
    put("has_lk_employers", True)


def now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def today() -> str:
    return datetime.now().date().isoformat()


def get(key, default=None):
    with connect() as con:
        row = con.execute("SELECT value FROM store WHERE key=?", (key,)).fetchone()
    return json.loads(row["value"]) if row else default


def put(key, value):
    with connect() as con:
        con.execute("INSERT INTO store VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                    (key, json.dumps(value, ensure_ascii=False)))


DEFAULTS = {
    "provider": {}, "auto_send": True, "paused": False, "daily_limit": 25, "daily_time": "08:00",
    "sources": ["remotive", "remoteok", "himalayas", "jobicy", "weworkremotely", "arbeitnow", "itpro_lk", "lk_employers", "lk_software"],
    "ai_search": False, "max_checks": 40, "cv_mode": "tailored", "mail": {}, "setup_done": False,
    "when_closed": False, "check_updates": True, "theme": "light",
}


def settings() -> dict:
    return {**DEFAULTS, **(get("settings") or {})}


def save_settings(changes: dict) -> dict:
    s = {**settings(), **{k: v for k, v in changes.items() if k in DEFAULTS}}
    s["daily_limit"] = max(1, min(25, int(s["daily_limit"])))
    s["max_checks"] = max(5, min(200, int(s["max_checks"])))
    if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", str(s["daily_time"])):
        s["daily_time"] = DEFAULTS["daily_time"]
    s["theme"] = "dark" if s["theme"] == "dark" else "light"
    put("settings", s)
    return s


def _row(r):
    d = dict(r)
    for f in JSON_FIELDS:
        if f in d:
            d[f] = json.loads(d[f] or "null")
    return d


def jobs(where="1=1", args=(), order="added DESC") -> list[dict]:
    """`where` and `order` are always written in this code base, never by a user."""
    with connect() as con:
        return [_row(r) for r in con.execute(f"SELECT * FROM jobs WHERE {where} ORDER BY {order}", args)]


def job(job_id) -> dict | None:
    found = jobs("id=?", (job_id,))
    return found[0] if found else None


def add_job(j: dict) -> bool:
    cols = [c for c in j if c.isidentifier()]
    vals = [json.dumps(j[c]) if c in JSON_FIELDS else j[c] for c in cols]
    with connect() as con:
        cur = con.execute(f"INSERT OR IGNORE INTO jobs({','.join(cols)}) VALUES({','.join('?' * len(cols))})", vals)
        return cur.rowcount == 1


def set_job(job_id, **changes):
    vals = [json.dumps(v, ensure_ascii=False) if k in JSON_FIELDS else v for k, v in changes.items()]
    with connect() as con:
        con.execute(f"UPDATE jobs SET {','.join(k + '=?' for k in changes)} WHERE id=?", (*vals, job_id))


def claim_for_sending(job_id, from_stages) -> bool:
    """Move a job to 'sending' once. A second caller gets False, so nothing is sent twice."""
    marks = ",".join("?" * len(from_stages))
    with connect() as con:
        cur = con.execute(f"UPDATE jobs SET stage='sending' WHERE id=? AND stage IN ({marks})", (job_id, *from_stages))
        return cur.rowcount == 1


def log(kind, text, job_id=None):
    with connect() as con:
        con.execute("INSERT INTO updates(at,kind,job_id,text) VALUES(?,?,?,?)", (now(), kind, job_id, text))


def updates(limit=200) -> list[dict]:
    with connect() as con:
        return [dict(r) for r in con.execute("SELECT * FROM updates ORDER BY id DESC LIMIT ?", (limit,))]


def answers() -> list[dict]:
    with connect() as con:
        rows = [dict(r) for r in con.execute("SELECT * FROM answers ORDER BY position")]
    for r in rows:
        r["options"] = json.loads(r["options"])
    return rows


def save_questions(questions: list[dict], replace=True):
    with connect() as con:
        start = 0
        if replace:
            con.execute("DELETE FROM answers")
        else:
            start = con.execute("SELECT COALESCE(MAX(position),-1)+1 FROM answers").fetchone()[0]
        for n, q in enumerate(questions, start):
            con.execute("INSERT OR IGNORE INTO answers(id,position,question,help,options,required) VALUES(?,?,?,?,?,?)",
                        (q["id"], n, q["question"], q.get("help", ""), json.dumps(q.get("options", []), ensure_ascii=False),
                         int(bool(q.get("required")))))


def answer(qid, text):
    with connect() as con:
        con.execute("UPDATE answers SET answer=? WHERE id=?", (text, qid))


def mail_seen(mid) -> bool:
    with connect() as con:
        return bool(con.execute("SELECT 1 FROM seen_mail WHERE message_id=?", (mid,)).fetchone())


def mark_mail(mid):
    with connect() as con:
        con.execute("INSERT OR IGNORE INTO seen_mail VALUES(?)", (mid,))


def take_run_lock() -> bool:
    """One run at a time across processes. A lock left by a crash expires after two hours."""
    old = (datetime.now() - timedelta(hours=2)).isoformat(timespec="seconds")
    with connect() as con:
        con.execute("DELETE FROM store WHERE key='run_lock' AND value < ?", (json.dumps(old),))
        return con.execute("INSERT OR IGNORE INTO store VALUES('run_lock',?)", (json.dumps(now()),)).rowcount == 1


def drop_run_lock():
    with connect() as con:
        con.execute("DELETE FROM store WHERE key='run_lock'")


def erase():
    """Forget everything: the database and every CV this app made."""
    import shutil
    with connect() as con:
        for table in ("store", "answers", "jobs", "updates", "seen_mail", "chat"):
            con.execute(f"DELETE FROM {table}")
    shutil.rmtree(data_dir() / "cvs", ignore_errors=True)
    (data_dir() / "original_cv.pdf").unlink(missing_ok=True)
