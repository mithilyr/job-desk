import json

import fake_ai
import pytest
from fastapi.testclient import TestClient

from job_desk import db, pipeline, server


@pytest.fixture
def web(desk):
    server.PORT["n"] = 5000
    c = TestClient(server.app, base_url="http://127.0.0.1:5000", follow_redirects=False)
    c.headers["X-Job-Desk"] = "1"
    c.cookies.set("jobdesk", server.TOKEN)
    return c


def test_only_its_own_window_gets_in(web):
    fresh = TestClient(server.app, base_url="http://127.0.0.1:5000", follow_redirects=False)
    assert fresh.get("/api/state").status_code == 403
    assert fresh.get("/open?t=wrong").status_code == 403
    assert fresh.get("/open?t=" + server.TOKEN).status_code == 303
    assert web.get("/api/state", headers={"Host": "evil.example"}).status_code == 403
    assert web.post("/api/run", headers={"X-Job-Desk": ""}).status_code == 403


def test_state_never_holds_secrets(web):
    db.save_settings({"provider": {"id": "openai", "model": "m"}})
    server.secrets.put("ai:openai", "sk-very-secret")
    assert "sk-very-secret" not in web.get("/api/state").text
    assert "sk-very-secret" not in web.get("/api/export").text


def test_settings_route_cannot_skip_setup_or_swap_email(web):
    web.put("/api/settings", json={"setup_done": False, "mail": {"address": "x@y.z"}, "daily_limit": 500})
    s = db.settings()
    assert s["setup_done"] and s["mail"]["address"] == "amaya@example.com" and s["daily_limit"] == 25


def test_upload_cv_and_edit_facts(web):
    cv = "Amaya Perera\nData analyst\n" + "Built reports. " * 20
    assert web.post("/api/cv", content=cv.encode(), headers={"X-File-Name": "cv.txt"}).json()["name"] == "Amaya Perera"
    assert web.post("/api/cv", content=b"x", headers={"X-File-Name": "cv.exe"}).status_code == 400
    assert web.put("/api/facts", json={**fake_ai.FACTS, "name": ""}).status_code == 400
    assert web.get("/api/facts/preview").content.startswith(b"%PDF")


def test_paste_advert_write_and_send(web, desk):
    ad = "Data Analyst at Lake Foods in Kandy. SQL and Power BI reporting. Send your CV to jobs@lakefoods.example. " + "You will prepare weekly reports. " * 6
    job = web.post("/api/jobs", json={"text": ad}).json()["id"]
    assert web.post("/api/jobs", json={"text": ad}).status_code == 400
    assert web.post(f"/api/jobs/{job}/prepare").json()["stage"] == "ready"
    assert web.get(f"/api/jobs/{job}/cv").content.startswith(b"%PDF")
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
