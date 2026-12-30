"""The local web server behind the window. It listens on this computer only and needs a one-time token."""

import json
import os
import re
import secrets as pysecrets
import subprocess
import sys
import threading
import time
from pathlib import Path
from urllib.parse import unquote

import httpx
from fastapi import Body, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from . import __version__, chat, cv, cvcheck, db, interview, llm, mailer, pipeline, schedule, secrets, sources, updates, watch, websites

WEB = Path(__file__).parent / "web"
TOKEN = pysecrets.token_urlsafe(32)
PORT = {"n": 0}
WINDOW = {"paint": lambda theme: None}  # the desktop window colours its own title bar
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)


@app.middleware("http")
async def guard(request: Request, call_next):
    """Only this app's own window may talk to the server: right host, right token, right origin."""
    host = request.headers.get("host", "")
    if host not in (f"127.0.0.1:{PORT['n']}", f"localhost:{PORT['n']}"):
        return JSONResponse({"detail": "Not allowed"}, 403)
    if request.url.path == "/open" and pysecrets.compare_digest(request.query_params.get("t", ""), TOKEN):
        r = RedirectResponse("/", 303)
        r.set_cookie("jobdesk", TOKEN, httponly=True, samesite="strict")
        return r
    if not pysecrets.compare_digest(request.cookies.get("jobdesk", ""), TOKEN):
        return JSONResponse({"detail": "Open Job Desk from its own window or shortcut."}, 403)
    if request.method not in ("GET", "HEAD") and request.headers.get("x-job-desk") != "1":
        return JSONResponse({"detail": "Not allowed"}, 403)
    r = await call_next(request)
    r.headers["Content-Security-Policy"] = "default-src 'self'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
    r.headers["X-Content-Type-Options"] = "nosniff"
    r.headers["Referrer-Policy"] = "no-referrer"
    r.headers["Cache-Control"] = "no-store"
    return r


@app.exception_handler(llm.AIError)
@app.exception_handler(mailer.MailError)
@app.exception_handler(ValueError)
async def plain_error(_, e):
    return JSONResponse({"detail": str(e)}, 400)


MOVED: dict[str, dict] = {}  # what a job looked like before the person moved it, until the app closes
MOVES = ("stage", "peak", "applied_at", "followup_on", "outcome", "deadline", "note")


def _move(j, change):
    """Do something that moves a job to another stage, and remember how to take it back."""
    last = max((u["id"] for u in db.history(j["id"])), default=0)
    change()
    now = db.job(j["id"])
    MOVED[j["id"]] = {"before": {k: j[k] for k in MOVES}, "after": {k: now[k] for k in MOVES}, "last": last, "logged": len(db.history(j["id"]))}


def _can_undo(j) -> bool:
    m = MOVED.get(j["id"])
    return bool(m) and all(j[k] == v for k, v in m["after"].items()) and len(db.history(j["id"])) == m["logged"]


def need_job(job_id) -> dict:
    j = db.job(job_id)
    if not j:
        raise HTTPException(404, "That job isn't in your desk.")
    return j


def show_file(path: Path):
    """Open a file in the person's own PDF viewer. The app's window can't show PDFs, and other browsers have no access to this server."""
    if sys.platform == "win32":
        os.startfile(path)
    else:
        subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


# ---------- overall ----------

@app.get("/api/state")
def get_state():
    s = db.settings()
    facts = db.get("facts")
    return {
        "version": __version__, "newer": updates.newer(), "settings": s, "name": (facts or {}).get("name", ""), "has_facts": bool(facts), "has_rules": bool(db.get("rules")),
        "providers": [{"id": k, "installed": None, **{x: v.get(x) for x in ("name", "kind", "help", "link", "nokey", "needs_base", "needs_command", "web")}}
                      for k, v in llm.PROVIDERS.items()],
        "installed": llm.detect(), "can_search": llm.can_search(), "mail_presets": mailer.PRESETS,
        "sources": [{"id": k, "name": v[0], "about": v[1]} for k, v in sources.SOURCES.items()],
        "run": pipeline.state, "last_run": db.get("last_run"), "sent_today": pipeline.sent_today(),
        "watching": bool(watch.status()),
        "web": {**websites.state, "can": websites.ready(), "todo": len(websites.todo()) if db.get("rules") else 0, "questions": websites.questions()},
        "latest": max((u["id"] for u in db.updates(1)), default=0),
    }


@app.put("/api/settings")
def put_settings(changes: dict = Body(...)):
    for locked in ("provider", "mail", "setup_done"):  # these have their own checked routes
        changes.pop(locked, None)
    old = db.settings()
    s = db.save_settings(changes)
    if s["when_closed"] != old["when_closed"] or (s["when_closed"] and s["daily_time"] != old["daily_time"]):
        try:
            schedule.turn_on(s["daily_time"]) if s["when_closed"] else schedule.turn_off()
        except ValueError:
            db.save_settings({"when_closed": old["when_closed"], "daily_time": old["daily_time"]})
            raise
    if s["theme"] != old["theme"]:
        WINDOW["paint"](s["theme"])
    return s


@app.post("/api/run")
def start_run():
    if not db.settings()["setup_done"]:
        raise HTTPException(400, "Finish the setup first.")
    threading.Thread(target=_safe_run, daemon=True).start()
    return {"started": True}


def _safe_run():
    try:
        pipeline.run()
    except Exception as e:
        pipeline.state["error"] = str(e)
        db.log("problem", f"The run stopped early: {e}")


@app.get("/api/updates")
def get_updates():
    return db.updates()


@app.post("/api/export")
def export():
    data = {"facts": db.get("facts"), "rules": db.get("rules"), "answers": db.answers(), "form_answers": websites.questions(), "jobs": db.jobs(), "updates": db.updates(5000)}
    folder = Path.home() / "Downloads"
    path = (folder if folder.is_dir() else Path.home()) / f"job-desk-copy-{db.today()}.json"
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1), "utf-8")
    return {"path": str(path)}


@app.post("/api/erase")
def erase():
    if pipeline.state["running"] or websites.state["running"]:
        raise HTTPException(400, "Wait for the current run to finish.")
    provider = db.settings()["provider"].get("id")
    if db.settings()["when_closed"]:
        schedule.turn_off()
    secrets.delete("mail")
    secrets.delete("jsearch")
    if provider:
        secrets.delete("ai:" + provider)
    db.erase()
    return {}


# ---------- setup ----------

def _provider(body) -> dict:
    if body.get("id") not in llm.PROVIDERS:
        raise HTTPException(400, "Choose one of the listed AIs.")
    base = str(body.get("base", "")).strip()
    if base and not base.startswith(("https://", "http://localhost", "http://127.0.0.1")):
        raise HTTPException(400, "The API address must start with https://, or be on this computer.")
    model = str(body.get("model", "")).strip()
    if model.startswith("-"):
        raise HTTPException(400, "That isn't a model name.")
    if body.get("key"):
        secrets.put("ai:" + body["id"], str(body["key"]).strip())
    return {"id": body["id"], "model": model, "base": base, "command": str(body.get("command", "")).strip()}


@app.post("/api/models")
def list_models(body: dict = Body(...)):
    return {"models": llm.models(_provider(body))}


@app.post("/api/provider")
def set_provider(body: dict = Body(...)):
    p = _provider(body)
    llm.test(p)
    return db.save_settings({"provider": p})


@app.post("/api/cv")
async def upload_cv(request: Request):
    name = Path(unquote(request.headers.get("x-file-name", "cv.pdf"))).name
    data = b""
    async for part in request.stream():
        data += part
        if len(data) > 10_000_000:
            raise HTTPException(400, "That file is over 10 MB.")
    from starlette.concurrency import run_in_threadpool

    def work():
        text = cv.read_file(name, data)
        facts = cv.extract(text)
        if name.lower().endswith(".pdf"):
            (db.data_dir() / "original_cv.pdf").write_bytes(data)
        else:
            (db.data_dir() / "original_cv.pdf").unlink(missing_ok=True)
        db.put("own_cv_text", text)
        db.put("facts", facts)
        return facts
    return await run_in_threadpool(work)


@app.get("/api/facts")
def get_facts():
    return db.get("facts")


@app.put("/api/facts")
def put_facts(facts: dict = Body(...)):
    facts = cv.tidy(facts)
    if not facts["name"].strip():
        raise HTTPException(400, "Your name is needed for applications.")
    db.put("facts", facts)
    return facts


@app.post("/api/facts/preview")
def preview_cv():
    facts = db.get("facts")
    if not facts:
        raise HTTPException(404, "Add your CV first.")
    path = db.data_dir() / "cvs" / "preview" / "CV.pdf"
    cv.build(facts, {}, path)
    show_file(path)
    return {}


@app.get("/api/cv-check")
def check_cvs():
    return cvcheck.everyday()


@app.get("/api/questions")
def get_questions():
    return interview.questions()


@app.post("/api/accept-guesses")
def accept_guesses():
    interview.accept_guesses()
    return {}


@app.post("/api/questions")
def make_questions():
    return interview.write_questions()


@app.post("/api/answer")
def save_answer(body: dict = Body(...)):
    db.answer(str(body["id"]), str(body["answer"])[:3000])
    return {}


@app.post("/api/followups")
def make_followups():
    if any(a["id"].startswith("extra") and a["id"] != "extra_facts" for a in db.answers()):
        return {"added": 0}
    try:
        return {"added": interview.write_followups()}
    except llm.AIError:
        return {"added": 0}


@app.get("/api/rules")
def get_rules():
    return db.get("rules")


@app.post("/api/rules")
def make_rules():
    missing = [a["question"] for a in db.answers() if a["required"] and not a["answer"]]
    if missing:
        raise HTTPException(400, "Answer this first: " + missing[0])
    return interview.make_rules()


@app.put("/api/rules")
def put_rules(rules: dict = Body(...)):
    rules = {"about": "", "country": "", "remote_regions": [], **rules}  # rules saved by 0.1.0 don't have these
    llm.check(rules, interview.RULES, "rules")
    if not rules["titles"]:
        raise HTTPException(400, "Add at least one job title.")
    db.put("rules", rules)
    return rules


@app.post("/api/mail")
def set_mail(body: dict = Body(...)):
    preset = mailer.PRESETS.get(body.get("preset"), mailer.PRESETS["other"])
    m = {"preset": body.get("preset", "other"), "address": str(body["address"]).strip().lower(), "smtp": preset["smtp"] or str(body.get("smtp", "")).strip(),
         "smtp_port": int(preset["smtp_port"] if preset["smtp"] else body.get("smtp_port") or 465), "imap": preset["imap"] or str(body.get("imap", "")).strip()}
    if not sources.EMAIL.fullmatch(m["address"]):
        raise HTTPException(400, "Type your full email address first.")
    if not str(body.get("password", "")).strip():
        raise HTTPException(400, "Paste the app password first.")
    if not m["smtp"] or not m["imap"]:
        raise HTTPException(400, "Fill in the SMTP and IMAP server names.")
    old = secrets.get("mail")
    saved = secrets.put("mail", str(body["password"]).replace(" ", "") if body.get("preset") == "gmail" else str(body["password"]))
    try:
        mailer.test(m)
    except mailer.MailError:
        secrets.put("mail", old) if old else secrets.delete("mail")
        raise
    db.save_settings({"mail": m})
    return {"saved": saved}


@app.post("/api/google-jobs")
def connect_google_jobs(body: dict = Body(...)):
    key, old = str(body.get("key", "")).strip(), secrets.get("jsearch")
    if not re.fullmatch(r"[\x21-\x7e]{8,300}", key):
        raise HTTPException(400, "Paste the key first.")
    saved = secrets.put("jsearch", key)
    try:
        found = len(sources.google_search("software jobs in Sri Lanka", "LK", posted="month"))  # one real search shows that the key works
    except (sources.KeyProblem, httpx.HTTPError, ValueError) as e:
        secrets.put("jsearch", old) if old else secrets.delete("jsearch")
        raise HTTPException(400, str(e) if isinstance(e, sources.KeyProblem) else "Google job search could not be reached. Try again.") from None
    s = db.settings()
    db.save_settings({"sources": [*(x for x in s["sources"] if x != "google_jobs"), "google_jobs"]})
    return {"saved": saved, "found": found}


@app.delete("/api/google-jobs")
def drop_google_jobs():
    secrets.delete("jsearch")
    db.save_settings({"sources": [x for x in db.settings()["sources"] if x != "google_jobs"]})
    return {}


@app.delete("/api/mail")
def drop_mail():
    secrets.delete("mail")
    db.save_settings({"mail": {}})
    return {}


@app.post("/api/finish")
def finish(body: dict = Body(...)):
    if not (db.settings()["provider"] and db.get("facts") and db.get("rules")):
        raise HTTPException(400, "The setup isn't complete yet.")
    db.save_settings({"setup_done": True, "auto_send": bool(body.get("auto_send", True)), "daily_limit": body.get("daily_limit", 25),
                      "ai_search": bool(body.get("ai_search")) and llm.can_search()})
    return start_run()


# ---------- jobs ----------

@app.get("/api/jobs")
def get_jobs():
    rows = db.jobs(order="added DESC, score DESC")
    for j in rows:
        for big in ("ad", "message", "cv", "cv_file", "trail", "form", "asks"):
            j.pop(big)
        j["brief"] = bool(j["brief"])
    return rows


@app.get("/api/jobs/{job_id}")
def get_job(job_id: str):
    j = need_job(job_id)
    j["blocked"] = pipeline.why_not(j, by_hand=True) if j["message"] else ""
    j["by_ai"] = j["stage"] == "site" and websites.ready() and websites.written(j) and not websites.cannot(j)
    j["cv_check"] = cvcheck.for_job(j)
    j["has_cv"] = bool(j.pop("cv_file"))
    j["brief"] = json.loads(j["brief"]) if j["brief"] else None
    j["history"] = pipeline.history(j)
    j["can_undo"] = _can_undo(j)
    return j


@app.post("/api/jobs")
def add_job(body: dict = Body(...)):
    text, url = str(body.get("text", "")).strip(), sources.web_url(body.get("url"))
    if not text and url:
        text = sources.fetch_page(url)
    if len(text) < 60:
        raise HTTPException(400, "Paste the whole advert, or its web address.")
    j = sources.from_text(text, url, "Added by you")
    if not db.add_job(j):
        raise HTTPException(400, f"{j['role']} at {j['company']} is already in your desk.")
    pipeline.choose(db.job(j["id"]))
    return {"id": j["id"]}


@app.post("/api/read-picture")
async def read_picture(request: Request):
    data = b""
    async for part in request.stream():
        data += part
        if len(data) > 5_000_000:
            raise HTTPException(400, "That picture is too big.")
    if not data.startswith(b"\xff\xd8\xff"):  # the page turns every picture into a JPEG first
        raise HTTPException(400, "That file isn't a picture.")
    from starlette.concurrency import run_in_threadpool
    return {"text": await run_in_threadpool(sources.read_picture, data)}


@app.post("/api/jobs/{job_id}/{action}")
def act(job_id: str, action: str, body: dict = Body(default={})):
    j = need_job(job_id)
    if action in ("open-cv", "show-cv"):
        if not j["cv_file"] or not Path(j["cv_file"]).is_file():
            raise HTTPException(404, "No CV has been made for this job yet.")
        # show-cv opens the folder, so the file can be attached on an employer's website
        show_file(Path(j["cv_file"]) if action == "open-cv" else Path(j["cv_file"]).parent)
    elif action == "prepare":
        if j["stage"] in pipeline.APPLIED or j["stage"] in ("sending", "unclear"):
            raise HTTPException(400, "This one has already been sent.")
        pipeline.prepare(j)
    elif action == "check-cv":
        if not j["message"] or j["stage"] not in ("ready", "held", "site"):
            raise HTTPException(400, "Write the application first.")
        if not pipeline.check_cv(j):
            raise HTTPException(400, "This advert doesn't name any skills to look for.")
    elif action == "edit":
        if j["stage"] not in ("ready", "held", "site"):
            raise HTTPException(400, "This one can't be changed any more.")
        db.set_job(job_id, subject=str(body["subject"])[:200], message=str(body["message"])[:6000])
    elif action == "send":
        if not pipeline.send(j, by_hand=True):
            raise HTTPException(400, db.job(job_id)["note"] or "It was not sent.")
    elif action == "skip":
        if j["stage"] in ("new", "ready", "held", "site"):
            db.set_job(job_id, stage="skipped", note="You skipped it.")
    elif action == "restore":
        if j["stage"] == "skipped":
            if not j["message"]:
                back = {"stage": "new", "note": ""}
            elif j["site_only"] or not j["email"]:
                back = {"stage": "site", "note": "Apply on their website. Your message and CV are ready."}
            else:  # never straight to 'ready', because that could be emailed without another look
                back = {"stage": "held", "note": "You brought this back. Send it when you're ready."}
            db.set_job(job_id, score=j["score"] or 50, **back)
    elif action == "applied":
        if j["stage"] in ("new", "ready", "held", "site", "unclear"):
            _move(j, lambda: pipeline.mark_applied(j))
    elif action == "undo":
        if not _can_undo(j):
            raise HTTPException(400, "This has changed again since then, so it can't be undone here.")
        m = MOVED.pop(job_id)
        db.set_job(job_id, **m["before"])
        db.unlog(job_id, m["last"])
    elif action == "not-sent":
        if j["stage"] == "unclear":
            db.set_job(job_id, stage="held", note="You checked: it was not sent.")
    elif action == "stage":
        stage = body.get("stage")
        if stage not in pipeline.APPLIED or j["stage"] not in pipeline.APPLIED:
            raise HTTPException(400, "Choose a stage for a job you applied to.")
        change = pipeline.stage_change(j, stage)
        if stage in ("test", "interview"):  # until then the date was the advert's closing date
            change["deadline"] = sources.day(body["date"]) if "date" in body else j["deadline"] if j["stage"] == stage else ""

        def mark():
            db.set_job(job_id, **change)
            if j["stage"] != stage:
                db.log(stage, f"You marked {j['company']}, {j['role']} as {stage}.", job_id)
        _move(j, mark)
    elif action == "by-ai":
        websites.start(j)
    elif action == "brief":
        pipeline.make_brief(j)
    else:
        raise HTTPException(404, "Unknown action.")
    return get_job(job_id)


# ---------- employers' websites ----------

@app.post("/api/websites")
def apply_on_websites():
    websites.start()
    return {}


@app.post("/api/websites/stop")
def stop_websites():
    websites.stop()
    return {}


@app.put("/api/form-answers")
def put_form_answers(changes: dict = Body(...)):
    websites.save_answers(changes)
    return websites.questions()


# ---------- chat ----------

@app.get("/api/chat")
def get_chat():
    return chat.history()


@app.post("/api/chat")
def post_chat(body: dict = Body(...)):
    if not db.settings()["setup_done"]:
        raise HTTPException(400, "Finish the setup first.")
    return chat.say(str(body.get("text", "")))


@app.post("/api/chat/{message_id}/undo")
def undo_chat(message_id: int):
    return chat.undo(message_id)


@app.post("/api/voice")
def start_voice():
    chat.voice()
    return {}


# ---------- daily timer ----------

def timer():
    try:
        schedule.add_watching()
    except ValueError as e:
        db.log("problem", f"Replies can only be read as they arrive while this window is open. {e}")
    while True:
        try:
            updates.look()
        except Exception:  # a missing notice must never stop the daily check
            pass
        time.sleep(30)
        try:
            if not pipeline.state["running"] and pipeline.due():
                _safe_run()
        except Exception as e:
            db.log("problem", f"The daily check could not start: {e}")
            time.sleep(600)


app.mount("/", StaticFiles(directory=WEB, html=True))
