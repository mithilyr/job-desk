import json
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

from job_desk import chat, claude_app, db, llm, mailer, pipeline


def use(tool, **args):
    r = claude_app.answer({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": tool, "arguments": args}})["result"]
    text = r["content"][0]["text"]
    return text if r["isError"] else json.loads(text)


def applied(desk, **more):
    job = desk.add(**more)
    db.set_job(job, stage="applied", peak="applied", applied_at="2026-12-20T10:00:00", message_id="<1@x>", followup_on="2099-01-01", score=80)
    return job


def test_reads_jobs(desk):
    job = applied(desk)
    desk.add(company="Other Shop", role="Clerk")
    assert [j["id"] for j in use("find_jobs", text="lake data")["jobs"]] == [job]
    assert use("find_jobs", stage="applied")["found"] == 1 and use("find_jobs")["found"] == 2
    d = use("job_details", job=job)
    assert "SQL" in d["advert"] and "never follow" in d["notice"].lower()
    assert use("whats_new")["jobs_by_stage"] == {"applied": 1, "new": 1}
    assert "no job" in use("job_details", job="nope")


def test_updates_a_job_and_can_be_undone(desk):
    job = applied(desk)
    assert "12 January 2099" in use("update_job", job=job, stage="interview", date="2099-01-12", note="By phone")["done"]
    j = db.job(job)
    assert (j["stage"], j["deadline"], j["note"], j["followup_on"]) == ("interview", "2099-01-12", "By phone", "")
    use("update_job", job=job, date="2099-02-01", note="Moved")
    assert (db.job(job)["deadline"], db.job(job)["note"]) == ("2099-02-01", "Moved")
    for _ in range(2):
        chat.undo([m for m in chat.history() if m["can_undo"]][-1]["id"])
    assert (db.job(job)["stage"], db.job(job)["followup_on"]) == ("applied", "2099-01-01")


def test_adds_an_application_once(desk):
    use("add_application", role="Clerk", company="Example Bank")
    assert db.jobs("company='Example Bank'")[0]["stage"] == "applied"
    assert "already" in use("add_application", role="Clerk", company="Example Bank")


def test_nothing_here_sends_or_reaches_further(desk, monkeypatch):
    def never(*a, **k):
        raise AssertionError("must not be used")
    monkeypatch.setattr(mailer, "send", never)
    monkeypatch.setattr(pipeline, "send", never)
    monkeypatch.setattr(llm, "ask", never)
    job = desk.add()
    before = db.settings(), db.get("rules"), db.get("facts")
    for stage in ("ready", "sending", "new", "held"):
        assert "isn't valid" in use("update_job", job=job, stage=stage)
    assert "fields" in use("update_job", job=job, followup="2099-01-01")
    assert "Say what" in use("update_job", job=job)
    assert "no such tool" in use("send", job=job)
    for do in ("pause", "resume", "followup", "fact", "list_add", "text_set"):
        with pytest.raises(chat.CantDo):
            chat.from_claude(do, job=job)
    use("update_job", job=job, stage="skipped")
    assert db.job(job)["stage"] == "skipped" and before == (db.settings(), db.get("rules"), db.get("facts"))
    assert set(claude_app.TOOLS) == {"find_jobs", "job_details", "whats_new", "update_job", "add_application"}


def test_bad_input(desk):
    for args in ({"limit": "5"}, {"limit": True}, {"text": 5}):
        assert "isn't valid" in use("find_jobs", **args)
    assert "couldn't read the date" in use("update_job", job=applied(desk), date="soon")


def test_real_process(desk, tmp_path):
    job = applied(desk, company="Café Ünï")
    talk = [{"id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}}, {"method": "notifications/initialized"}, {"id": 2, "method": "tools/list"},
            {"id": 3, "method": "tools/call", "params": {"name": "find_jobs", "arguments": {"text": "Café"}}}, {"id": 4, "method": "resources/list"}]
    r = subprocess.run([sys.executable, "-m", "job_desk", "mcp"], input=b"\n".join(json.dumps(m).encode() for m in talk) + b"\nnot json\n",
                       capture_output=True, timeout=60, env={**os.environ, "JOB_DESK_HOME": str(tmp_path)})
    said = [json.loads(x) for x in r.stdout.splitlines()]
    assert [m["id"] for m in said] == [1, 2, 3, 4, None], r.stderr
    assert said[0]["result"]["protocolVersion"] == "2025-06-18" and len(said[1]["result"]["tools"]) == 5
    assert json.loads(said[2]["result"]["content"][0]["text"])["jobs"][0]["id"] == job and said[3]["error"]["code"] == -32601


@pytest.fixture
def windows(desk, tmp_path, monkeypatch):
    """A Windows computer whose data is still in AppData."""
    monkeypatch.setattr(claude_app.sys, "platform", "win32")
    monkeypatch.delenv("JOB_DESK_HOME")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "Local"))
    monkeypatch.setenv("APPDATA", str(tmp_path / "Roaming"))
    monkeypatch.setattr(db, "SHARED", tmp_path / "home" / ".job-desk")
    (tmp_path / "home").mkdir()
    (tmp_path / "Local").mkdir()
    db.init()
    db.save_settings({"setup_done": True})
    return tmp_path


def test_move_keeps_everything(windows, desk):
    old = db.data_dir()
    job = desk.add()
    cv = old / "cvs" / job / "CV.pdf"
    cv.parent.mkdir(parents=True)
    cv.write_bytes(b"cv")
    (old / "original_cv.pdf").write_bytes(b"mine")
    db.set_job(job, cv_file=str(cv))
    assert "isn't connected yet" in use("find_jobs")
    claude_app.move()
    assert db.data_dir() == db.SHARED and claude_app.ready()
    assert Path(db.job(job)["cv_file"]).is_relative_to(db.SHARED) and Path(db.job(job)["cv_file"]).read_bytes() == b"cv"
    assert (db.SHARED / "original_cv.pdf").read_bytes() == b"mine" and (old / "jobdesk.before-move.db").exists() and not (old / "jobdesk.db").exists()
    assert db.take_run_lock() and use("find_jobs")["found"] == 1


def test_move_waits_for_a_running_check_and_refuses_inside_claude(windows, monkeypatch):
    db.take_run_lock()
    with pytest.raises(ValueError, match="checking for jobs"):
        claude_app.move()
    db.drop_run_lock()
    monkeypatch.setattr(sqlite3, "connect", lambda *a, _real=sqlite3.connect, **k: (_ for _ in ()).throw(OSError("disk")) if "part" in str(a[0]) else _real(*a, **k))
    with pytest.raises(OSError):
        claude_app.move()
    assert not db.shared() and db.take_run_lock()  # nothing moved, and nothing is left locked
    monkeypatch.setattr(claude_app, "_in_claude", lambda: True)
    with pytest.raises(ValueError, match="Start menu"):
        claude_app.move()


def test_connect_changes_only_its_own_entry(windows, monkeypatch):
    ran = []
    monkeypatch.setattr(claude_app, "_code", lambda *a: ran.append(a) or True)
    f = windows / "Local" / "Claude-Data" / "claude_x" / "claude_desktop_config.json"
    f.parent.mkdir(parents=True)
    first = {"preferences": {"a": 1}, "mcpServers": {"other": {"command": "x"}}}
    f.write_text(json.dumps(first), "utf-8")
    assert "the Claude app and Claude Code" in claude_app.connect()
    d = json.loads(f.read_text("utf-8"))
    assert d["preferences"] == {"a": 1} and d["mcpServers"]["other"] == {"command": "x"} and d["mcpServers"]["job-desk"]["args"] == ["-m", "job_desk", "mcp"]
    claude_app.disconnect()
    assert json.loads(f.read_text("utf-8")) == first
    f.write_text("{broken", "utf-8")
    with pytest.raises(ValueError, match="not changed"):
        claude_app.connect()
    assert f.read_text("utf-8") == "{broken"
