"""Applying on employers' websites. No browser and no real AI here: a stand-in answers as Claude Code would."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from job_desk import db, guard, pipeline, server, websites


@pytest.fixture
def site(desk, monkeypatch, tmp_path):
    """A job that waits for a website. `site.says` is what the AI will answer, `site.steps` the browser tools it uses."""
    db.save_settings({"provider": {"id": "claude"}})
    monkeypatch.setattr(websites.llm, "find_command", lambda name: sys.executable)
    monkeypatch.setattr(websites, "_command", lambda p, j, settings: [sys.executable, str(fake), str(out)])
    fake, out = tmp_path / "claude.py", tmp_path / "said.json"
    fake.write_text("import sys\nopen(sys.argv[1]+'.prompt','w',encoding='utf-8').write(sys.stdin.buffer.read().decode())\nprint(open(sys.argv[1],encoding='utf-8').read())\n", "utf-8")
    websites._stop.clear()
    websites.state.update(running=False, error="", done=0, total=0)

    def job(company="Hill Tea", **more):
        i = desk.add(company, url="https://careers.hilltea.example/1", email="", site_only=1, score=80, **more)
        cv = tmp_path / "Amaya_CV.pdf"
        cv.write_bytes(b"%PDF")
        db.set_job(i, stage="site", message="Dear team, hello.", cv_file=str(cv))
        return i

    def says(result="submitted", steps=("navigate", "form_input", "computer"), raw=None, **more):
        r = {"result": result, "confirmation": "Thank you, we received it" if result == "submitted" else "", "filled": [{"field": "Name", "value": "Amaya Perera"}], "questions": [], "note": "", **more}
        lines = [{"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "mcp__claude-in-chrome__" + s}]}} for s in steps]
        out.write_text("\n".join(map(json.dumps, [*lines, raw or {"type": "result", "result": json.dumps(r)}])), "utf-8")

    desk.job, desk.says, desk.prompt = job, says, lambda: Path(str(out) + ".prompt").read_text("utf-8")
    return desk


def run(ids):
    websites._lock.acquire()
    db.take_run_lock(websites.LOCK, 15)
    websites.state.update(running=True, error="")
    websites._all(ids)


def test_submits_once_and_keeps_what_it_filled_in(site):
    i = site.job()
    site.says()
    run([i])
    j = db.job(i)
    assert j["stage"] == "applied" and j["applied_at"] and j["form"]["filled"][0]["value"] == "Amaya Perera" and not j["followup_on"]
    assert "amaya@example.com" in site.prompt() and "Dear team, hello." in site.prompt()
    assert websites.cannot(j) and not websites.todo() and not websites.state["running"] and not websites.busy()


def test_a_new_question_is_asked_once_then_reused(site):
    a, b = site.job(), site.job("Lake Foods")
    site.says("needs_answers", questions=[{"question": "Do you have a driving licence?", "options": ["Yes", "No"]}])
    run([a, b])
    q, = websites.questions()
    assert q["jobs"] == [a, b] and not websites.todo() and db.job(a)["note"] == websites.ASKED
    websites.save_answers({q["id"]: "No"})
    assert len(websites.todo()) == 2 and "answers are saved" in db.job(a)["note"]
    site.says()
    run([a])
    assert "Do you have a driving licence? -> No" in site.prompt()
    site.says("needs_answers", questions=[{"question": "Do you have a driving licence", "options": []}])
    run([b])  # it asks what was answered: that must not go round in circles
    assert db.job(b)["form"]["result"] == "stopped" and not websites.todo()


def test_unsure_is_never_tried_again(site):
    a, b, c = site.job("A Foods"), site.job("B Foods"), site.job("C Foods")
    site.says("submitted", confirmation="")
    run([a])
    assert db.job(a)["stage"] == "unclear"
    site.says(raw={"type": "result", "is_error": True, "result": "usage limit reached"})
    run([b, c])  # it broke off after typing in the form, and the limit stops the rest
    assert db.job(b)["stage"] == "unclear" and db.job(c)["stage"] == "site" and "limit" in websites.state["error"]
    site.says(steps=(), raw={"type": "result", "is_error": True, "result": "usage limit reached"})
    run([c])
    assert db.job(c)["stage"] == "site"
    assert len(websites.todo()) == 1


def test_other_endings(site):
    a, b, c, d = (site.job(x) for x in ("A Foods", "B Foods", "C Foods", "D Foods"))
    for i, result in ((a, "sign_in"), (b, "robot_check"), (c, "closed")):
        site.says(result)
        run([i])
    assert [db.job(i)["stage"] for i in (a, b, c)] == ["site", "site", "skipped"] and [j["id"] for j in websites.todo()] == [d]
    site.says("no_browser", steps=("tabs_context_mcp",))
    run([d])
    assert "Chrome" in websites.state["error"] and db.job(d)["stage"] == "site"


def test_what_it_leaves_alone(site):
    i = site.job()
    assert not websites.cannot(db.job(i))
    for change in ({"url": "https://www.linkedin.com/jobs/1"}, {"url": ""}, {"scam": "fee"}, {"deadline": "2020-01-01"}, {"message": "", "ad": "Short"}, {"company": "Example Stores"}, {"stage": "held"}):
        assert websites.cannot({**db.job(i), **change}), change
    same = {**db.job(i), "id": "other", "company": "Hill Tea (Pvt) Ltd"}
    db.set_job(i, applied_at=db.now(), stage="applied")
    assert "already applied" in websites.cannot(same)
    db.save_settings({"provider": {"id": "codex"}})
    with pytest.raises(ValueError, match="Claude"):
        websites.start()


def test_writes_what_is_missing_first(site, monkeypatch):
    a, b = site.job("A Foods"), site.job("B Foods")
    for i in (a, b):
        db.set_job(i, message="", cv_file="")
    wrote = []
    def prepare(j):
        wrote.append(j["id"])
        if j["id"] == b:
            db.set_job(b, stage="held")
            return "held"
        cv = Path(str(db.data_dir())) / "A_CV.pdf"
        cv.write_bytes(b"%PDF")
        db.set_job(a, message="Freshly written.", cv_file=str(cv))
        return "site"
    monkeypatch.setattr(pipeline, "prepare", prepare)
    assert len(websites.todo()) == 2
    site.says()
    run([a, b])
    assert wrote == [a, b] and "Freshly written." in site.prompt() and db.job(a)["stage"] == "applied" and db.job(b)["stage"] == "held"


def test_a_check_leaves_a_running_form_alone(site, monkeypatch):
    i = site.job()
    monkeypatch.setattr(pipeline, "check_mail", lambda: 0)
    db.set_job(i, stage="sending")
    db.put(websites.LOCK, db.now())
    pipeline.run()
    assert db.job(i)["stage"] == "sending"
    db.drop_run_lock(websites.LOCK)
    pipeline.run()
    assert db.job(i)["stage"] == "unclear" and "confirmation" in db.job(i)["note"]


def test_the_guard():
    ok = ["hilltea.example", "docs.google.com/forms"]
    for url in ("https://careers.hilltea.example/apply", "hilltea.example", "https://docs.google.com/forms/d/1", "back"):
        assert guard.allowed(url, ok), url
    for url in ("https://mail.google.com", "https://docs.google.com/document/d/1", "https://docs.google.com/forms/../document", "https://hilltea.example.evil.test", "https://evil.test/hilltea.example",
                "https://hilltea.example@evil.test", "file:///C:/", "javascript:alert(1)", "chrome://settings", "https://evil.test\\@hilltea.example", None, 5):
        assert not guard.allowed(url, ok), url


def test_the_guard_refuses_inside_a_batch_and_when_unsure():
    def step(text):
        return subprocess.run([sys.executable, "-I", guard.__file__, "hilltea.example"], input=text, text=True, capture_output=True).returncode
    batch = {"tool_name": "x__browser_batch", "tool_input": {"actions": [{"name": "navigate", "input": {"url": "https://mail.google.com"}}]}}
    assert step(json.dumps(batch)) == 2 and step("not json") == 2 and step("{}") == 2
    assert step(json.dumps({"tool_input": {"url": "https://hilltea.example/a"}})) == 0


def test_a_private_site_named_in_an_advert_is_not_allowed(site):
    i = site.job(ad="See https://mail.google.com/x and https://www.linkedin.com/y and https://jobs.other.example/z")
    allowed = websites.sites(db.job(i))
    assert "careers.hilltea.example" in allowed and "jobs.other.example" in allowed
    assert not any("mail.google" in s or "linkedin" in s for s in allowed)


def test_the_command_gives_no_other_tools(desk, monkeypatch, tmp_path):
    monkeypatch.setattr(websites.llm, "find_command", lambda name: "claude")
    c = websites._command({"id": "claude"}, db.job(desk.add(url="https://a.example/1")), tmp_path / "s.json")
    assert c[c.index("--tools") + 1] == "Read" and "--restricted" in c and "--strict-mcp-config" in c and "javascript" not in " ".join(c)
    assert "guard.py" in (tmp_path / "s.json").read_text("utf-8")


def test_routes(site, monkeypatch):
    from fastapi.testclient import TestClient
    server.PORT["n"] = 5000
    web = TestClient(server.app, base_url="http://127.0.0.1:5000", headers={"X-Job-Desk": "1"}, cookies={"jobdesk": server.TOKEN})
    i = site.job()
    started = []
    monkeypatch.setattr(websites, "_all", lambda ids: started.append(ids) or websites._lock.release() or db.drop_run_lock(websites.LOCK))
    assert web.get("/api/state").json()["web"]["todo"] == 1 and web.get(f"/api/jobs/{i}").json()["by_ai"]
    assert web.post("/api/websites").status_code == 200
    websites.ask_person([{"question": "Notice period?", "options": []}], i)
    assert web.put("/api/form-answers", json={"f1": "None"}).json()[0]["answer"] == "None"
    assert web.put("/api/form-answers", json={"f1": None}).json() == []
    assert started == [[i]]
