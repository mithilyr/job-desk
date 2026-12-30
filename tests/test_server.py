import json

import fake_ai
import pytest
from fastapi.testclient import TestClient

from job_desk import db, pipeline, server


@pytest.fixture
def web(desk, monkeypatch):
    shown = []
    monkeypatch.setattr(server, "show_file", shown.append)
    server.PORT["n"] = 5000
    c = TestClient(server.app, base_url="http://127.0.0.1:5000", follow_redirects=False)
    c.headers["X-Job-Desk"] = "1"
    c.cookies.set("jobdesk", server.TOKEN)
    c.shown = shown
    return c


def test_only_its_own_window_gets_in(web):
    fresh = TestClient(server.app, base_url="http://127.0.0.1:5000", follow_redirects=False)
    assert fresh.get("/api/state").status_code == 403
    assert fresh.get("/open?t=wrong").status_code == 403
    assert fresh.get("/open?t=" + server.TOKEN).status_code == 303
    assert web.get("/api/state", headers={"Host": "evil.example"}).status_code == 403
    assert web.post("/api/run", headers={"X-Job-Desk": ""}).status_code == 403


def test_state_never_holds_secrets(web, monkeypatch, tmp_path):
    db.save_settings({"provider": {"id": "openai", "model": "m"}})
    server.secrets.put("ai:openai", "sk-very-secret")
    assert "sk-very-secret" not in web.get("/api/state").text
    monkeypatch.setattr(server.Path, "home", lambda: tmp_path)
    with open(web.post("/api/export").json()["path"], encoding="utf-8") as f:
        assert "sk-very-secret" not in f.read()


def test_settings_route_cannot_skip_setup_or_swap_email(web):
    web.put("/api/settings", json={"setup_done": False, "mail": {"address": "x@y.z"}, "daily_limit": 500})
    s = db.settings()
    assert s["setup_done"] and s["mail"]["address"] == "amaya@example.com" and s["daily_limit"] == 25


def test_upload_cv_and_edit_facts(web):
    cv = "Amaya Perera\nData analyst\n" + "Built reports. " * 20
    assert web.post("/api/cv", content=cv.encode(), headers={"X-File-Name": "cv.txt"}).json()["name"] == "Amaya Perera"
    assert web.post("/api/cv", content=b"x", headers={"X-File-Name": "cv.exe"}).status_code == 400
    assert web.put("/api/facts", json={**fake_ai.FACTS, "name": ""}).status_code == 400
    web.post("/api/facts/preview")
    assert web.shown[0].read_bytes().startswith(b"%PDF")


def test_paste_advert_write_and_send(web, desk):
    ad = "Data Analyst at Lake Foods in Kandy. SQL and Power BI reporting. Send your CV to jobs@lakefoods.example. " + "You will prepare weekly reports. " * 6
    job = web.post("/api/jobs", json={"text": ad}).json()["id"]
    assert web.post("/api/jobs", json={"text": ad}).status_code == 400
    assert web.post(f"/api/jobs/{job}/prepare").json()["stage"] == "ready"
    web.post(f"/api/jobs/{job}/open-cv")
    assert web.shown[0].name == "Amaya_Perera_CV.pdf" and web.shown[0].read_bytes().startswith(b"%PDF")
    assert web.post(f"/api/jobs/{job}/send").json()["stage"] == "applied"
    assert web.post(f"/api/jobs/{job}/send").status_code == 400 and len(desk.sent) == 1


def test_required_answers_come_first(web):
    web.post("/api/questions")
    r = web.post("/api/rules")
    assert r.status_code == 400 and "Answer this first" in r.json()["detail"]


def test_erase(web, desk):
    desk.add()
    pipeline.run()
    web.post("/api/erase")
    assert db.jobs() == [] and db.get("facts") is None and not db.settings()["setup_done"]


def test_every_page_file_loads(web):
    for path in ("/", "/app.js", "/style.css", "/icon.svg", "/fonts/Outfit.woff2"):
        assert web.get(path).status_code == 200
    json.dumps(web.get("/api/state").json())


def test_email_errors_say_what_is_missing(web):
    assert "email address" in web.post("/api/mail", json={"preset": "gmail", "address": "", "password": ""}).json()["detail"]
    assert "app password" in web.post("/api/mail", json={"preset": "gmail", "address": "a@gmail.com", "password": ""}).json()["detail"]


def test_rules_from_the_first_version_still_save(web):
    old = {k: v for k, v in fake_ai.RULES.items() if k not in ("country", "remote_regions")}
    assert web.put("/api/rules", json=old).json()["country"] == ""


def test_bringing_back_keeps_the_written_application(desk, web):
    for more, stage in (({"email": "jobs@lakefoods.example"}, "held"), ({"email": ""}, "site"), ({"email": "jobs@lakefoods.example", "site_only": 1}, "site")):
        job = desk.add(company=f"Company {len(db.jobs())}")
        db.set_job(job, stage="ready", message="My own words", score=80, **more)
        web.post(f"/api/jobs/{job}/skip")
        j = web.post(f"/api/jobs/{job}/restore").json()
        assert (j["stage"], j["message"]) == (stage, "My own words")
    new = desk.add(company="Not written yet")
    web.post(f"/api/jobs/{new}/skip")
    assert web.post(f"/api/jobs/{new}/restore").json()["stage"] == "new"


def test_moving_a_job_sets_its_date_and_can_be_undone(desk, web):
    job = desk.add()
    db.set_job(job, stage="site", message="Hello", deadline="2099-02-01", note="Apply on their website.")
    before = db.job(job)
    assert web.post(f"/api/jobs/{job}/applied").json()["can_undo"]
    j = web.post(f"/api/jobs/{job}/undo").json()
    assert not j["can_undo"] and db.job(job) == before and db.history(job) == []
    web.post(f"/api/jobs/{job}/applied")
    j = web.post(f"/api/jobs/{job}/stage", json={"stage": "interview"}).json()
    assert j["deadline"] == ""  # the advert's closing date isn't an interview date
    j = web.post(f"/api/jobs/{job}/stage", json={"stage": "interview", "date": "2099-01-12"}).json()
    assert j["deadline"] == "2099-01-12" and len(db.history(job)) == 2
    j = web.post(f"/api/jobs/{job}/undo").json()
    assert (j["stage"], j["deadline"], len(db.history(job))) == ("interview", "", 2)
    assert web.post(f"/api/jobs/{job}/undo").status_code == 400


def test_undo_leaves_a_job_alone_after_something_new(desk, web):
    job = desk.add()
    db.set_job(job, stage="applied", peak="applied", applied_at=db.now())
    web.post(f"/api/jobs/{job}/stage", json={"stage": "test", "date": "2099-01-12"})
    db.log("reply", "They wrote again", job)
    assert not web.get(f"/api/jobs/{job}").json()["can_undo"] and web.post(f"/api/jobs/{job}/undo").status_code == 400
    assert db.job(job)["stage"] == "test"
