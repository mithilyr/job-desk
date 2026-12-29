"""Pictures of adverts, running when closed, and the notice about new versions."""
import base64
import json
import subprocess
import sys

import httpx
import pytest
from test_server import web  # noqa: F401

from job_desk import __version__, db, llm, pipeline, schedule, server, updates

real_run = llm._run
JPEG = b"\xff\xd8\xff" + b"picture" * 10
SCHEMA = llm.obj(word="s")


def test_a_picture_becomes_text_to_check(web):  # noqa: F811
    r = web.post("/api/read-picture", content=JPEG)
    assert "jobs@lakefoods.example" in r.json()["text"]
    assert not db.jobs()  # nothing is added until the person has checked the words
    assert web.post("/api/read-picture", content=b"%PDF-1.4").status_code == 400
    assert web.post("/api/read-picture", content=JPEG + b"x" * 5_000_000).status_code == 400


def test_each_ai_gets_the_picture_in_its_own_way(desk, monkeypatch):
    monkeypatch.setattr(llm, "_run", real_run)
    posted, ran = [], []
    monkeypatch.setattr(llm, "_post", lambda url, headers, body, timeout: posted.append(body) or {
        "choices": [{"message": {"content": '{"word": "a"}'}}], "content": [{"text": '{"word": "a"}'}]})
    for p in ("gemini", "anthropic"):
        assert llm.ask("Look", SCHEMA, provider={"id": p, "model": "m"}, picture=JPEG) == {"word": "a"}
    b64 = base64.b64encode(JPEG).decode()
    assert posted[0]["messages"][1]["content"][1]["image_url"]["url"] == "data:image/jpeg;base64," + b64
    assert posted[1]["messages"][0]["content"][0]["source"]["data"] == b64

    def run(args, input, cwd, **_):
        picture = [a for a in args if a.startswith("--image=")]
        ran.append((args, input, open(picture[0][8:], "rb").read() if picture else None))
        return subprocess.CompletedProcess(args, 0, '{"type":"system"}\n{"type":"result","result":"{\\"word\\": \\"a\\"}"}\n' if "claude" in args[0] else '{"word": "a"}', "")
    monkeypatch.setattr(llm, "find_command", lambda n: n)
    monkeypatch.setattr(llm.subprocess, "run", run)
    for p in ("claude", "codex"):
        assert llm.ask("Look", SCHEMA, provider={"id": p}, picture=JPEG) == {"word": "a"}
    args, sent, _ = ran[0]
    assert json.loads(sent)["message"]["content"][0]["source"]["data"] == b64
    assert args[args.index("--tools") + 1] == ""  # still no tools
    assert ran[1][2] == JPEG and ran[1][0][-1] == "-"
    with pytest.raises(llm.AIError):
        llm.ask("Look", SCHEMA, provider={"id": "custom_cli", "command": "x"}, picture=JPEG)


def test_the_schedule_follows_the_settings(web, monkeypatch):  # noqa: F811
    did = []
    monkeypatch.setattr(schedule, "turn_on", did.append)
    monkeypatch.setattr(schedule, "turn_off", lambda: did.append("off"))
    web.put("/api/settings", json={"when_closed": True})
    web.put("/api/settings", json={"daily_time": "07:15"})
    web.put("/api/settings", json={"daily_limit": 5})
    web.put("/api/settings", json={"when_closed": False})
    web.put("/api/settings", json={"daily_time": "09:00"})
    assert did == ["08:00", "07:15", "off"]

    def refuse(at):
        raise ValueError("no")
    monkeypatch.setattr(schedule, "turn_on", refuse)
    assert web.put("/api/settings", json={"when_closed": True}).status_code == 400
    assert db.settings()["when_closed"] is False


def test_the_scheduled_check_runs_once_a_day(desk, monkeypatch, capsys):
    from job_desk import __main__
    db.save_settings({"daily_time": "00:00"})
    monkeypatch.setattr(sys, "argv", ["job-desk", "daily"])
    __main__.main()
    assert "new adverts" in capsys.readouterr().out
    __main__.main()
    assert capsys.readouterr().out == ""
    db.put("last_run", None)
    db.save_settings({"paused": True})
    __main__.main()
    assert capsys.readouterr().out == "" and not pipeline.due()


def test_the_new_version_notice(web, monkeypatch):  # noqa: F811
    asked = []

    def get(url, **_):
        asked.append(url)
        return httpx.Response(200, json={"tag_name": "v99.0.0"})
    monkeypatch.setattr(updates.httpx, "get", get)
    updates.look()
    updates.look()
    assert len(asked) == 1  # once a day
    assert web.get("/api/state").json()["newer"] == "99.0.0"
    db.put("latest", {"day": "", "version": __version__})
    assert updates.newer() == ""
    db.put("latest", {"day": "", "version": "0.1.10"})
    assert updates.newer() == ""
    db.save_settings({"check_updates": False})
    updates.look()
    assert len(asked) == 1 and server.updates.newer() == ""


def test_a_short_poster_can_still_be_answered_by_email(web):  # noqa: F811
    text = web.post("/api/read-picture", content=JPEG).json()["text"]
    j = db.job(web.post("/api/jobs", json={"text": text}).json()["id"])
    assert (j["stage"], j["email"]) == ("new", "jobs@lakefoods.example")


def test_a_failed_background_check_leaves_a_note(desk, monkeypatch):
    from job_desk import __main__
    db.save_settings({"daily_time": "00:00"})
    monkeypatch.setattr(pipeline, "run", lambda: 1 / 0)
    monkeypatch.setattr(sys, "argv", ["job-desk", "daily"])
    with pytest.raises(ZeroDivisionError):
        __main__.main()
    assert "stopped early" in db.updates()[0]["text"]


def test_light_unless_the_person_picks_dark(web, monkeypatch):  # noqa: F811
    painted = []
    monkeypatch.setitem(server.WINDOW, "paint", painted.append)
    assert web.get("/api/state").json()["settings"]["theme"] == "light"
    web.put("/api/settings", json={"theme": "dark"})
    web.put("/api/settings", json={"daily_limit": 4})
    assert web.put("/api/settings", json={"theme": "x"}).json()["theme"] == "light"
    assert painted == ["dark", "light"]


def test_guesses_save_typing_but_never_cover_what_a_cv_cannot_tell(web):  # noqa: F811
    qs = {q["id"]: q for q in web.post("/api/questions").json()}
    assert len(qs) >= 28 and qs["roles"]["guess"].startswith("Data Analyst") and qs["start"]["guess"] == ""
    web.post("/api/answer", json={"id": "level", "answer": "Senior"})
    web.post("/api/accept-guesses")
    qs = {q["id"]: q for q in web.get("/api/questions").json()}
    assert qs["level"]["answer"] == "Senior" and qs["roles"]["answer"].startswith("Data Analyst")
    left = [q for q in qs.values() if q["answer"] is None]
    assert {"never", "start", "avoid_companies", "where_allowed"} <= {q["id"] for q in left} and all(q["required"] for q in left)
    assert web.post("/api/rules").status_code == 400
    for q in left:
        web.post("/api/answer", json={"id": q["id"], "answer": "None"})
    assert "calm teams" in web.post("/api/rules").json()["about"]


def test_news_is_told_once(desk, capsys):
    from job_desk import __main__
    desk.add()
    pipeline.run()
    text = __main__.news()
    assert text.startswith("Job Desk") and "Applied to" in text
    assert __main__.news() == ""
