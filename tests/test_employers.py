"""Sri Lankan employers' own careers pages."""
import fake_ai
import httpx
import pytest

from job_desk import db, pipeline, sources

AD = "<p>You will write SQL and build Power BI reports for our finance team.</p>" * 5
real_list = {"smartrecruiters": {"ACME": "Acme"}, "lever": {"tern": "Tern", "gone": "Gone"}, "greenhouse": {"kite": "Kite"}}


@pytest.fixture
def web(monkeypatch):
    asked = []

    def get(url):
        asked.append(url)
        if url.endswith("/postings/1"):
            return httpx.Response(200, json={"jobAd": {"sections": {"jobDescription": {"text": AD}}}})
        if "smartrecruiters" in url:
            return httpx.Response(200, json={"content": [{"id": i, "name": n, "location": {"city": "Colombo"}, "releasedDate": db.today()} for i, n in ((1, "Data Analyst"), (2, "Plumber"))]})
        if "/gone" in url:
            raise httpx.ConnectError("moved")
        if "lever" in url:
            return httpx.Response(200, json=[{"text": "Reporting Analyst", "country": c, "categories": {"location": p}, "hostedUrl": "https://x.example/" + c, "descriptionPlain": "", "description": AD, "lists": [], "createdAt": 0}
                                             for c, p in (("LK", "Sri Lanka"), ("AU", "Sydney"))])
        return httpx.Response(200, json={"jobs": [{"title": "Data Analyst", "location": {"name": "Sri Lanka"}, "absolute_url": "https://k.example/1", "content": "&lt;p&gt;SQL and Power BI&lt;/p&gt;"}]})
    monkeypatch.setattr(sources, "_get", get)
    monkeypatch.setattr(sources, "LK_EMPLOYERS", real_list)
    return asked


def test_employers_are_read_and_only_fitting_adverts_are_opened(desk, web, monkeypatch):
    monkeypatch.setattr(sources, "SOURCES", {"lk_employers": ("Employers", "", sources.lk_employers)})
    db.save_settings({"sources": ["lk_employers"]})
    assert pipeline.find() == 3
    got = {j["company"]: j for j in db.jobs()}
    assert set(got) == {"Acme", "Tern", "Kite"} and all(j["site_only"] for j in got.values())
    assert "Power BI" in got["Tern"]["ad"] and "<" not in got["Tern"]["ad"]  # some adverts have no plain-text copy
    assert "Power BI" in got["Acme"]["ad"] and "<" not in got["Kite"]["ad"]
    assert not any(u.endswith("/postings/2") for u in web)  # the plumber's advert was never asked for
    assert not [u for u in db.updates() if u["kind"] == "problem"]  # one company moving away is not a failure
    db.put("fetched", {})
    opened = len([u for u in web if u.endswith("/postings/1")])
    assert pipeline.find() == 0 and len([u for u in web if u.endswith("/postings/1")]) == opened


def test_people_who_already_use_job_desk_get_the_new_source_once(desk):
    db.save_settings({"sources": ["itpro_lk", "remotive"]})
    db.put("has_lk_employers", None)
    db.init()
    assert "lk_employers" in db.settings()["sources"]
    db.save_settings({"sources": ["itpro_lk"]})
    db.init()
    assert db.settings()["sources"] == ["itpro_lk"]  # switching it off is respected
    db.save_settings({"sources": ["remotive"]})
    db.put("has_lk_employers", None)
    db.init()
    assert db.settings()["sources"] == ["remotive"]
    assert fake_ai.RULES["country"] == "LK"
