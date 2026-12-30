"""The same job is never applied to twice, and each application keeps its story."""

from job_desk import db, pipeline, server


def job(company, role, **more):
    j = {"id": db.role_key(company + role), "role": role, "company": company, "url": "", "source": "A board", "added": db.now(), "ad": "Write to jobs@example.com", **more}
    db.add_job(j)
    return db.job(j["id"])


def test_an_opening_is_known_however_the_company_is_written(desk):
    job("Example Foods (Pvt) Ltd", "Data Analyst (Intern)", url="https://board.example/job/12345/a")
    assert db.known({"company": "Example Foods PLC", "role": "Data analyst", "url": ""})
    assert db.known({"company": "Example Foods", "role": "Analyst, data team", "url": "https://board.example/job/12345/a/"})
    assert not db.known({"company": "Example Foods", "role": "Accountant", "url": ""})
    assert not db.known({"company": "Other Foods", "role": "Data Analyst", "url": ""})


def test_no_email_after_applying_on_their_website(desk):
    job("Example Foods (Pvt) Ltd", "Data Analyst", stage="applied", applied_at=db.now())
    ready = {"email": "jobs@example.com", "message": "Hello", "cv_file": "cv.pdf", "stage": "ready"}
    assert "already applied" in pipeline.why_not(job("Example Foods PLC", "Data Analyst (Intern)", **ready), by_hand=True)
    assert "two weeks" in pipeline.why_not(job("Example Foods", "Accountant", **ready))


def test_the_story_joins_old_steps_and_new_ones(desk):
    j = job("Example Bank", "Clerk", stage="test", peak="test", applied_at="2026-11-01T12:00:00", outcome="silent",
            trail=[{"k": "applied", "d": "2026-11-01"}, {"k": "test", "t": "Build test", "n": "Sent back"}])
    db.log("sent", "Applied to Example Bank", j["id"])
    db.log("interview", "Interview invitation", j["id"])
    assert [s["title"] for s in pipeline.history(j)] == ["Applied", "Build test", "Interview invitation"]
    server.act(j["id"], "stage", {"stage": "interview"})
    assert db.job(j["id"])["outcome"] == ""
    assert [s["title"] for s in pipeline.history(job("Example Shop", "Clerk", stage="applied", applied_at=db.now()))] == ["Applied"]


def test_an_older_database_gets_the_new_columns(desk):
    with db.connect() as con:
        con.execute("ALTER TABLE jobs DROP COLUMN trail")
        con.execute("ALTER TABLE jobs DROP COLUMN outcome")
    db.init()
    assert job("Example Bank", "Clerk")["trail"] == []
