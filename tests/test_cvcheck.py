import sqlite3

import fake_ai
from fpdf import FPDF
from test_server import web  # noqa: F401

from job_desk import cv, cvcheck, db, pipeline


def test_skills_are_matched_as_whole_words():
    words = cvcheck._words("Built Power BI reports in SQL, Java and C++. R&D team. Node.js, REST APIs")
    for yes in ("PowerBI", "power bi", "sql", "C++", "Node.js", "REST API", "report"):
        assert cvcheck.says(yes, words), yes
    for no in ("JavaScript", "C", "C#", "Script", "SQL Server"):
        assert not cvcheck.says(no, words), no
    assert not cvcheck.says("...", words)


def test_every_skill_stays_on_the_cv(desk, tmp_path):
    facts = {**fake_ai.FACTS, "skills": [{"group": "Data", "items": "SQL"}, {"group": "Office", "items": "Excel"}, {"group": "Web", "items": "HTML"}]}
    cv.build(facts, {"skills": ["s2"]}, tmp_path / "cv.pdf")
    text = cv.read_file("cv.pdf", (tmp_path / "cv.pdf").read_bytes())
    assert text.index("HTML") < text.index("Data: SQL") < text.index("Excel")


def test_the_cv_it_makes_reads_well(desk):
    assert cvcheck.everyday()["made"]["problems"] == [] and cvcheck.everyday()["own"] is None
    job = {**fake_ai.FACTS["work"][0], "title": "A long job title that needs most of the line to print", "bullets": ["Did a piece of work with results."] * 6}
    db.put("facts", {**fake_ai.FACTS, "work": [job] * 6})
    assert cvcheck.everyday()["made"]["problems"] == []


def test_a_hard_to_read_cv_is_explained(desk):
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", size=10)
    for n in range(12):
        pdf.set_xy(10, 20 + n * 8)
        pdf.cell(80, 6, "Reports for the shop managers")
        pdf.set_xy(115, 20 + n * 8)
        pdf.cell(80, 6, "Things about hobbies and sport")
    pdf.output(str(db.data_dir() / "original_cv.pdf"))
    said = " ".join(cvcheck.own()["problems"])
    for part in ("two columns", "Your name", "No email", "No phone", "work experience, your education or your skills", "No years"):
        assert part in said, part


def test_job_shows_what_both_cvs_say(web, desk):  # noqa: F811
    text = "Amaya Perera\namaya@example.com +94 70 000 0000\nExperience\nIntern 2026, built SQL reports for shops every week\nEducation\nBSc Statistics\nSkills\nSQL"
    web.post("/api/cv", content=text.encode(), headers={"X-File-Name": "cv.txt"})
    job = desk.add(ad="Reporting in SQL and Power BI. Tableau is needed. Send your CV to jobs@lakefoods.example")
    pipeline.choose(db.job(job))
    assert web.get(f"/api/jobs/{job}").json()["cv_check"] is None
    assert web.post(f"/api/jobs/{job}/check-cv").status_code == 400
    web.post(f"/api/jobs/{job}/prepare")
    c = web.get(f"/api/jobs/{job}").json()["cv_check"]
    assert (c["asks"], c["sends"]) == (3, "made")  # the invented skill isn't in the advert, so it is dropped
    assert c["made"] == {"problems": [], "found": ["SQL", "PowerBI"], "unsaid": [], "absent": ["Tableau"]}
    assert c["own"] == {"problems": [], "found": ["SQL"], "unsaid": ["PowerBI"], "absent": ["Tableau"]}
    assert "asks" not in web.get("/api/jobs").json()[0] and web.get("/api/cv-check").json()["own"]["problems"] == []


def test_an_older_application_can_be_checked(web, desk):  # noqa: F811
    job = desk.add()
    pipeline.choose(db.job(job))
    web.post(f"/api/jobs/{job}/prepare")
    db.set_job(job, asks=[], message="MY OWN WORDS")
    r = web.post(f"/api/jobs/{job}/check-cv").json()
    assert web.get(f"/api/jobs/{job}").json()["cv_check"]["made"]["found"] == ["SQL", "PowerBI"] and db.job(job)["message"] == "MY OWN WORDS", r


def test_an_older_database_gets_the_new_column(desk):
    desk.add()
    con = sqlite3.connect(db.data_dir() / "jobdesk.db")
    con.execute("ALTER TABLE jobs DROP COLUMN asks")
    con.commit()
    con.close()
    db.init()
    assert db.jobs()[0]["asks"] == []
