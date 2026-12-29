from datetime import date, timedelta

import fake_ai
import pytest
from pypdf import PdfReader

from job_desk import cv, db, interview, llm, mailer, pipeline, sources


def test_full_run_sends_once(desk):
    job = desk.add()
    assert "1 sent" in pipeline.run()
    j = db.job(job)
    assert j["stage"] == "applied" and j["followup_on"] == (date.today() + timedelta(days=14)).isoformat()
    to, subject, body, file, _ = desk.sent[0]
    assert to == "jobs@lakefoods.example" and body.endswith("Amaya Perera\n+94 70 000 0000") and file.exists()
    pipeline.run()
    assert len(desk.sent) == 1


def test_sending_is_off_when_paused_or_not_automatic(desk):
    for change in ({"paused": True}, {"paused": False, "auto_send": False}, {"auto_send": True, "mail": {}}):
        db.save_settings(change)
        if not db.jobs():
            desk.add()
        pipeline.run()
        assert desk.sent == []


@pytest.mark.parametrize("ad,stage", [
    ("SQL reporting. INVENT an address.", "site"),                                      # an address the AI made up is never used
    ("SQL reporting. Apply on our site.", "site"),                                      # no address at all
    ("Pay the registration fee and send your CV to jobs@lakefoods.example", "skipped"),  # scam
    ("Needs 5 years of SQL. Send to jobs@lakefoods.example", "skipped"),                # too much experience
])
def test_adverts_that_must_not_be_emailed(desk, ad, stage):
    job = desk.add(ad=ad)
    pipeline.run()
    assert desk.sent == [] and db.job(job)["stage"] == stage


def test_site_only_boards_are_never_emailed(desk):
    job = desk.add(site_only=1)
    pipeline.run()
    assert desk.sent == [] and db.job(job)["stage"] == "site"
    assert "own site" in pipeline.why_not(db.job(job), by_hand=True)


def test_a_bare_title_gets_no_application(desk):
    j = sources.opening("Data Analyst", "Title Only Ltd", "https://example.com", "List", ad="Data Analyst")
    db.add_job(j)
    pipeline.run()
    assert db.job(j["id"])["stage"] == "site" and db.job(j["id"])["message"] == ""


def test_daily_limit_and_one_email_per_company(desk):
    db.save_settings({"daily_limit": 2})
    for n in range(4):
        desk.add(company=f"Company {n}", ad=f"SQL. Send to jobs@company{n}.example")
    desk.add(company="Company 0", role="Reporting Analyst", ad="SQL. Send to jobs@company0.example")
    pipeline.run()
    assert len(desk.sent) == 2
    assert len({s[0] for s in desk.sent}) == 2


def test_dropped_connection_is_never_retried(desk, monkeypatch):
    job = desk.add()

    def broken(*a, **k):
        raise mailer.Unclear("dropped")
    monkeypatch.setattr(pipeline.mailer, "send", broken)
    pipeline.run()
    assert db.job(job)["stage"] == "unclear"
    pipeline.run()
    assert db.job(job)["stage"] == "unclear"


def test_a_claimed_job_cannot_be_claimed_again(desk):
    job = desk.add()
    db.set_job(job, stage="ready")
    assert db.claim_for_sending(job, ("ready",)) and not db.claim_for_sending(job, ("ready",))


def test_only_one_run_at_a_time(desk):
    assert db.take_run_lock() and not db.take_run_lock()
    assert "Already running" in pipeline.run()
    db.drop_run_lock()
    assert db.take_run_lock()


def test_invented_numbers_and_overselling_hold_the_message(desk, monkeypatch):
    job = desk.add()
    bad = fake_ai.MESSAGE.replace("12 shops", "950 shops") + " I have a proven track record."
    real = fake_ai.reply
    monkeypatch.setattr(fake_ai, "reply", lambda p: {**real(p), "message": bad} if "Write a job application email" in p else real(p))
    pipeline.run()
    j = db.job(job)
    assert desk.sent == [] and j["stage"] == "held" and "950" in j["note"] and "proven track record" in j["note"]


def test_unsupported_claims_hold_the_message(desk, monkeypatch):
    job = desk.add()
    real = fake_ai.reply
    monkeypatch.setattr(fake_ai, "reply", lambda p: {"unsupported": ["Led the team"]} if "Check this job application" in p else real(p))
    pipeline.run()
    assert desk.sent == [] and db.job(job)["stage"] == "held"


def test_followups_stop_after_two_and_after_a_reply(desk):
    job = desk.add()
    pipeline.run()
    for _ in range(4):
        db.set_job(job, followup_on=db.today() if db.job(job)["followup_on"] else "")
        pipeline.run()
    assert [s[4] for s in desk.sent] == ["", "<1@example.com>", "<1@example.com>"]


def test_reply_moves_the_job_and_writes_a_brief(desk, monkeypatch):
    job = desk.add()
    pipeline.run()
    mail = {"id": "<r1>", "from": "hr@lakefoods.example", "subject": "Interview", "refs": "", "text": "Please come on 12 January.", "date": ""}
    monkeypatch.setattr(pipeline.mailer, "inbox", lambda days, wanted: [mail] if wanted(mail) and not db.mail_seen("<r1>") else [])
    pipeline.run()
    j = db.job(job)
    assert j["stage"] == "interview" and j["deadline"] == "2027-01-12" and j["brief"] and j["followup_on"] == ""


def test_mail_from_strangers_is_ignored(desk):
    job = desk.add()
    pipeline.run()
    applied = [db.job(job)]
    assert pipeline.match_reply({"from": "someone@else.example", "refs": ""}, applied) is None
    assert pipeline.match_reply({"from": "someone@else.example", "refs": "<1@example.com>"}, applied)["id"] == job
    db.set_job(job, email="lakefoods@gmail.com")
    assert pipeline.match_reply({"from": "friend@gmail.com", "refs": ""}, [db.job(job)]) is None
    db.set_job(job, email="", company="Lakefoods Ltd")
    assert pipeline.match_reply({"from": "hr@lakefoods.example", "refs": ""}, [db.job(job)])["id"] == job


def test_filter(desk):
    rules = fake_ai.RULES
    def ok(role, company="X", ad="sql and reporting", posted=""):
        return pipeline.worth_reading({"role": role, "company": company, "ad": ad, "posted": posted}, rules)
    assert ok("Data Analyst") and ok("Data Reporting Associate")
    assert not ok("Senior Data Analyst") and not ok("Data Analyst", "Example Stores Ltd") and not ok("Chef") and not ok("Data Analyst", posted="2020-01-01")


def test_interview_has_at_least_20_questions_even_if_the_ai_returns_one(desk):
    qs = interview.write_questions()
    assert len(qs) == len(interview.CORE) >= 20 and qs[0]["question"].startswith("You built reports")
    assert len({q["id"] for q in qs}) == len(qs)
    assert interview.write_followups() == 1 and len(db.answers()) == len(qs) + 1


def test_cv_keeps_every_job_and_uses_only_facts(desk, tmp_path):
    facts = {**fake_ai.FACTS, "work": fake_ai.FACTS["work"] + [{"title": "Cashier", "company": "Corner Shop", "dates": "2021", "bullets": ["Served customers."]}]}
    pages = cv.build(facts, {"work": ["w1", "w9", "nonsense"], "projects": ["p0"], "skills": []}, tmp_path / "cv.pdf")
    text = "".join(p.extract_text() for p in PdfReader(tmp_path / "cv.pdf").pages)
    assert pages == 1 and "Cashier" in text and "Data Analyst Intern" in text and "Amaya Perera" in text


def test_long_cv_becomes_two_pages(desk, tmp_path):
    job = {**fake_ai.FACTS["work"][0], "bullets": ["Did a piece of work that takes a full line to describe in plain words, with results."] * 6}
    assert cv.build({**fake_ai.FACTS, "work": [job] * 6}, {}, tmp_path / "cv.pdf") == 2


def test_json_reading():
    assert llm.parse_json('<think>{"no":1}</think>Sure:\n```json\n{"a": 1}\n```') == {"a": 1}
    with pytest.raises(ValueError):
        llm.parse_json("nothing here")
    with pytest.raises(ValueError):
        llm.check({"a": "1"}, llm.obj(a="i"))
    llm.check({"a": None, "b": ["x"]}, llm.obj(a="i?", b="s[]"))


def test_private_addresses_are_refused():
    for url in ("http://127.0.0.1/x", "http://localhost/x", "http://192.168.1.1/", "file:///etc/passwd", "ftp://example.com"):
        with pytest.raises(ValueError):
            sources.fetch_page(url)


def test_dates_and_text():
    assert sources.day([2026, 12, 26, 0, 0]) == "2026-12-26" and sources.day("1798549550") == "2026-12-29" and sources.day("Mon, 28 Dec 2026 12:40:32 +0000") == "2026-12-28"
    assert sources.day("soon") == "" and sources.web_url("javascript:alert(1)") == ""
    assert sources.strip_html("<p>A &amp; B</p><script>x</script><ul><li>C</li></ul>") == "A & B\n- C"


def test_boards_are_searched_by_title_and_country(monkeypatch):
    asked = []

    class Reply:
        def json(self):
            return {"jobs": []}
    monkeypatch.setattr(sources, "_get", lambda url: asked.append(url) or Reply())
    assert sources.search_terms(fake_ai.RULES) == ["data analyst", "reporting analyst"]
    list(sources.himalayas(fake_ai.RULES))
    assert "q=data%20analyst&country=LK" in asked[0] and len(asked) == 2
    asked.clear()
    list(sources.himalayas({**fake_ai.RULES, "country": ""}))
    assert "worldwide=true" in asked[0]


def test_jobs_limited_to_other_countries_are_read_last(desk):
    def ok(place):
        return pipeline.open_to_them({"place": place}, fake_ai.RULES)
    assert ok("Remote, anywhere") and ok("Remote, Asia, Europe") and ok("Kandy") and not ok("Remote, USA Only")
    db.save_settings({"max_checks": 5})
    for n in range(6):
        desk.add(company=f"US {n}", place="Remote, USA Only")
    here = desk.add(company="Open", place="Remote, worldwide")
    pipeline.choose()
    assert db.job(here)["score"] is not None


def test_people_elsewhere_start_without_sri_lankan_boards(desk, monkeypatch):
    db.save_settings({"sources": ["remotive", "itpro_lk"]})
    interview.make_rules()
    assert "itpro_lk" in db.settings()["sources"]
    monkeypatch.setattr(fake_ai, "RULES", {**fake_ai.RULES, "country": "DE"})
    interview.make_rules()
    assert db.settings()["sources"] == ["remotive"]


def test_web_search_results_are_checked_on_the_real_page(desk, monkeypatch):
    found = {"adverts": [{"role": "Data Analyst", "company": "Real Ltd", "place": "Colombo", "url": "https://real.example/1"},
                         {"role": "Data Analyst", "company": "Made Up Ltd", "place": "", "url": "https://fake.example/2"}]}
    monkeypatch.setattr(sources.llm, "ask", lambda task, schema, web=False, timeout=0: found)
    monkeypatch.setattr(sources, "fetch_page", lambda url: "We need a data analyst." if "real" in url else "Page not found")
    out = list(sources.ai_search(fake_ai.RULES))
    assert [(j["company"], j["place"]) for j in out] == [("Real Ltd", "Colombo")]


def test_messages_never_say_the_advert_was_added_by_you(desk, monkeypatch):
    prompts, real = [], fake_ai.reply
    monkeypatch.setattr(fake_ai, "reply", lambda p: prompts.append(p) or real(p))
    for source in ("Added by you", "AI web search", "ITPro.lk"):
        pipeline.prepare(db.job(desk.add(company=source, source=source)) | {"company": "X"})
    asked = [p for p in prompts if "JOB Data Analyst at X" in p]
    assert "seen on" not in asked[0] and "seen on" not in asked[1] and "seen on ITPro.lk" in asked[2]


def test_a_job_is_only_ruled_out_by_words_that_are_in_the_advert(desk):
    invented, real = desk.add(company="A", ad="SQL reporting. CLAIM"), desk.add(company="B", ad="This role is unpaid.")
    pipeline.choose()
    assert db.job(invented)["stage"] == "held" and db.job(real)["stage"] == "skipped"
    pipeline.run()
    assert desk.sent == [] and db.job(invented)["stage"] == "held"


def test_one_company_cannot_fill_a_whole_check(desk):
    for n in range(8):
        desk.add(company="Mass Poster", role=f"Data Analyst {n}")
    other = desk.add(company="Someone Else")
    pipeline.choose()
    assert db.job(other)["score"] is not None and len(db.jobs("company='Mass Poster' AND score IS NOT NULL")) == 3
