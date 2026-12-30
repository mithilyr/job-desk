import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
import fake_ai

from job_desk import db, llm, pipeline, secrets, sources


@pytest.fixture
def desk(tmp_path, monkeypatch):
    """A ready desk with an invented person, a fake AI, and no way to reach the internet or a real mailbox."""
    monkeypatch.setenv("JOB_DESK_HOME", str(tmp_path))
    vault = {"mail": "x"}
    monkeypatch.setattr(secrets, "get", vault.get)
    monkeypatch.setattr(secrets, "put", lambda k, v: vault.update({k: v}) or True)
    monkeypatch.setattr(secrets, "delete", lambda k: vault.pop(k, None))
    monkeypatch.setattr(llm, "_run", lambda p, prompt, web, timeout, picture=b"": json.dumps(fake_ai.reply(prompt)))
    monkeypatch.setattr(sources, "SOURCES", {})
    sent = []
    monkeypatch.setattr(pipeline.mailer, "send", lambda to, subject, body, cv=None, reply_to="": sent.append((to, subject, body, cv, reply_to)) or f"<{len(sent)}@example.com>")
    monkeypatch.setattr(pipeline.mailer, "inbox", lambda days, wanted: [])
    monkeypatch.setattr(pipeline.mailer, "sent", lambda days, wanted: [])
    db.init()
    db.put("facts", fake_ai.FACTS)
    db.put("rules", fake_ai.RULES)
    db.save_settings({"provider": {"id": "custom_cli", "command": "x"}, "setup_done": True, "mail": {"address": "amaya@example.com"}, "sources": []})
    desk = type("Desk", (), {})()
    desk.sent = sent

    def add(company="Lake Foods", role="Data Analyst", ad="Reporting in SQL and Power BI. Send your CV to jobs@lakefoods.example", **more):
        ad += "\nYou will prepare weekly reports for shop managers, keep the data clean and answer questions about the numbers. " * 2
        j = sources.opening(role, company, "https://example.com/job", "Test board", "Kandy", ad=ad) | more
        assert db.add_job(j)
        return j["id"]

    desk.add = add
    return desk
