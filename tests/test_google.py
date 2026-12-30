"""Google job search with the person's own key. Every advert here is invented and nothing is really searched."""
import httpx
import pytest
from test_server import web  # noqa: F401

from job_desk import db, pipeline, secrets, sources


def advert(**more):
    return {"job_title": "Data Analyst", "employer_name": "Quiet River", "job_publisher": "LinkedIn", "job_location": "Colombo", "job_is_remote": False, "job_employment_type": "Full-time",
            "job_apply_link": "https://lk.linkedin.com/jobs/view/1?utm_source=google", "job_posted_at_datetime_utc": db.today() + "T00:00:00.000Z", "job_description": "SQL reporting in Power BI. " * 12,
            "apply_options": [{"publisher": "LinkedIn", "apply_link": "https://lk.linkedin.com/jobs/view/1?utm_source=google&utm_medium=organic", "is_direct": False}]} | more


@pytest.fixture
def google(desk, monkeypatch):
    secrets.put("jsearch", "good-key-123")
    monkeypatch.setattr(sources, "SOURCES", {"google_jobs": ("Google job search", "", sources.google_jobs)})
    db.save_settings({"sources": ["google_jobs"]})
    desk.asked, desk.status, desk.found = [], 200, [advert()]

    def get(url, params, headers, timeout):
        desk.asked.append(params)
        status = desk.status if headers["x-api-key"].startswith("good") else 401
        return httpx.Response(status, json={"data": {"jobs": desk.found, "cursor": None}}, request=httpx.Request("GET", url))
    monkeypatch.setattr(sources.httpx, "get", get)
    return desk


def test_adverts_are_kept_with_the_board_and_a_clean_link(google):
    assert pipeline.find() == 1
    j = db.jobs()[0]
    assert (j["source"], j["url"], j["place"]) == ("LinkedIn", "https://lk.linkedin.com/jobs/view/1", "Colombo")
    assert google.asked[0] == {"query": "data analyst jobs in Sri Lanka", "num_pages": 1, "date_posted": "month", "country": "lk"}
    assert google.asked[1]["work_from_home"] == "true"
    assert "Amaya" not in str(google.asked) and "Kandy" not in str(google.asked)


def test_the_employers_own_link_is_chosen_first(google):
    google.found = [advert(apply_options=[{"publisher": "LinkedIn", "apply_link": "https://www.linkedin.com/jobs/view/1", "is_direct": False}, {"publisher": "Some Board", "apply_link": "https://board.example/1", "is_direct": False},
                                          {"publisher": "Quiet River", "apply_link": "https://quietriver.example/jobs?utm_source=g&id=7&utm_medium=o", "is_direct": True}])]
    pipeline.find()
    assert (db.jobs()[0]["url"], db.jobs()[0]["source"]) == ("https://quietriver.example/jobs?id=7", "Quiet River")


def test_missing_fields_do_no_harm(google):
    google.found = [advert(apply_options=None, job_location=None, job_description=None, job_posted_at_datetime_utc=None), advert(employer_name=None), advert(job_title=None)]
    assert pipeline.find() == 1


def test_it_is_searched_once_a_day_and_stops_before_the_free_limit(google):
    pipeline.find()
    n = len(google.asked)
    assert 0 < n <= 6 and 6 * 31 < sources.GOOGLE_MONTH
    pipeline.find()
    assert len(google.asked) == n
    db.put("fetched", {})
    db.put("google_used", {"month": db.today()[:7], "n": sources.GOOGLE_MONTH})
    pipeline.find()
    assert len(google.asked) == n and "used up" in db.updates()[0]["text"]
    db.put("google_used", {"month": "2020-01", "n": 999})
    pipeline.find()
    assert len(google.asked) > n


@pytest.mark.parametrize("status, says", [(403, "refused the key"), (429, "used up"), (500, "could not be read today")])
def test_trouble_is_explained(google, status, says):
    google.status = status
    assert pipeline.find() == 0
    assert says in db.updates()[0]["text"] and "good-key" not in db.updates()[0]["text"]


def test_the_key_is_checked_kept_out_of_the_state_and_removed(google, web):  # noqa: F811
    db.save_settings({"sources": []})
    secrets.delete("jsearch")
    assert web.post("/api/google-jobs", json={"key": ""}).status_code == 400
    assert web.post("/api/google-jobs", json={"key": "wrong-key-1"}).status_code == 400
    assert secrets.get("jsearch") is None and db.settings()["sources"] == []
    assert web.post("/api/google-jobs", json={"key": " good-key-999 "}).json()["found"] == 1
    assert web.post("/api/google-jobs", json={"key": "wrong-key-1"}).status_code == 400
    assert secrets.get("jsearch") == "good-key-999" and db.settings()["sources"] == ["google_jobs"]
    assert "good-key" not in web.get("/api/state").text
    web.delete("/api/google-jobs")
    assert secrets.get("jsearch") is None and db.settings()["sources"] == []
