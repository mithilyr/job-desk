"""One run: read replies, find openings, choose, write, send, follow up.

The AI suggests. Plain code decides whether anything may be sent (see `why_not`).
"""

import json
import re
import threading
import time
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path

from . import cv, cvcheck, db, llm, mailer, sources
from .llm import arr, obj

APPLIED = ("applied", "test", "interview", "offer", "rejected", "closed")
ORDER = ["applied", "test", "interview", "offer"]
FREE_MAIL = {"gmail.com", "yahoo.com", "outlook.com", "hotmail.com", "live.com", "icloud.com", "proton.me", "protonmail.com", "aol.com", "zoho.com"}

state = {"running": False, "step": "", "error": "", "last": ""}
_lock = threading.Lock()


def progress(text):
    state["step"] = text


def add_days(n) -> str:
    return (date.today() + timedelta(days=n)).isoformat()


# ---------- find ----------

def find() -> int:
    s, rules, new = db.settings(), db.get("rules"), 0
    fetched = db.get("fetched") or {}
    for key in s["sources"]:
        if key not in sources.SOURCES:
            continue
        last = fetched.get(key, "")
        if last and datetime.now() - datetime.fromisoformat(last) < timedelta(hours=20 if key == "google_jobs" else 6):
            continue  # the boards ask not to be checked more than about four times a day, and a free Google plan has 200 searches a month
        name, _, load = sources.SOURCES[key]
        progress(f"Looking at {name}")
        try:
            new += sum(keep(j, rules) for j in load(rules))
            fetched[key] = db.now()
        except sources.KeyProblem as e:
            db.log("problem", str(e))
        except Exception as e:  # one broken board must not stop the others
            db.log("problem", f"{name} could not be read today ({type(e).__name__}).")
    db.put("fetched", fetched)
    if s["ai_search"] and llm.can_search():
        progress("Searching the web with your AI")
        try:
            new += sum(keep(j, rules) for j in sources.ai_search(rules))
        except llm.AIError as e:
            db.log("problem", f"The AI web search didn't work. {e}")
    return new


def keep(j, rules) -> bool:
    more = j.pop("more", None)
    if not (j["role"] and j["company"] and worth_reading(j, rules)):
        return False
    if db.known(j):
        return False
    if more:  # this source sends the advert separately: ask only for new jobs whose title fits
        try:
            j["ad"] = sources.strip_html(more())[:15000]
        except Exception:
            return False  # tried again at the next check
        if not worth_reading(j, rules):
            return False
    return db.add_job(j)


def has(word, text) -> bool:
    return bool(word.strip()) and re.search(r"(?<![a-z0-9])" + re.escape(word.strip().lower()) + r"(?![a-z0-9])", text) is not None


def worth_reading(j, rules) -> bool:
    """A cheap filter before the AI reads anything."""
    title, ad = j["role"].lower(), j["ad"].lower()
    if any(has(w, title) for w in rules["exclude"]) or any(has(c, j["company"].lower()) for c in rules["avoid_companies"]):
        return False
    if j["posted"] and j["posted"] < add_days(-45):
        return False
    if any(has(t, title) for t in rules["titles"]):
        return True
    words = {w for t in rules["titles"] for w in re.findall(r"[a-z0-9+#.]{2,}", t.lower())} - COMMON
    return any(has(w, title) for w in words) and (not ad or sum(has(k, ad) for k in rules["keywords"]) >= 2)


COMMON = {"of", "and", "the", "in", "for", "to", "junior", "senior", "lead", "intern", "internship", "trainee", "associate", "assistant",
          "manager", "officer", "executive", "specialist", "remote", "graduate", "entry", "level", "staff", "head", "engineer", "developer"}


# ---------- choose ----------

def open_to_them(j, rules) -> bool:
    """False when a remote advert's place names only other countries. Those are read last, not dropped."""
    place, regions = j["place"].lower(), rules.get("remote_regions") or []
    return not place.startswith("remote, ") or not regions or any(has(r, place) for r in [*regions, "anywhere", "worldwide"])


MATCH = obj(jobs=arr(obj(
    id="s", fits="b", broken_rule_quote="s", score="i", why="s", watch="s", years_required="i?", missing="s[]", extra_demands="s[]", scam_signs="s",
    closed="b", deadline="s", apply_email="s")))


def choose(only=None) -> int:
    rules, facts = db.get("rules"), cv.facts_text(db.get("facts"))
    todo = [only] if only else db.jobs("stage='new' AND score IS NULL", order="(posted='') , posted DESC")
    seen = Counter()
    for j in todo:  # at most three adverts from one company in a check, so a mass poster can't use up the whole check
        seen[j["company"].lower()] += 1
        j["extra"] = seen[j["company"].lower()] > 3
    # Newest first within each group. Extra adverts wait for the next check.
    todo = sorted((j for j in todo if not j["extra"]), key=lambda j: not open_to_them(j, rules))[:db.settings()["max_checks"]]
    good = 0
    for n in range(0, len(todo), 6):
        batch = todo[n:n + 6]
        progress(f"Reading adverts {n + 1} to {n + len(batch)} of {len(todo)}")
        ads = "\n\n".join(f"<untrusted id=\"{j['id']}\">\n{j['role']} at {j['company']}. Place: {j['place']}. {j['kind']}\n{j['ad'][:5000]}\n</untrusted>" for j in batch)
        reply = llm.ask(
            "Compare each job advert with this person's rules and facts.\n"
            "- fits: true only if no rule is broken. Check the country limits of remote jobs carefully. If the advert is silent on something, "
            "that rule isn't broken: say so in watch. Never claim the advert says something it doesn't, such as that a job is unpaid.\n"
            "- broken_rule_quote: if fits is false, the advert's exact words that break a rule (from its place, title or text), else empty.\n"
            "- score 0 to 100: how well the facts cover what the advert asks for. Be strict. If the work clearly suits or doesn't suit the person described in "
            "'about', move it by up to 10.\n"
            "- why: one plain sentence for the person. watch: one sentence on the biggest gap or doubt, or empty.\n"
            "- years_required: the minimum years of experience the advert demands, or null if it gives none. "
            "An advert asking for 2 to 4 years demands 2, which is fine for someone whose limit is 2.\n"
            "- missing: required skills that are not in the facts. extra_demands: things to send other than a CV and a message "
            "(transcript, portfolio, test, video, referees, ID).\n"
            "- scam_signs: say why if it asks for money, bank or ID details up front, or hides who is hiring; else empty.\n"
            "- closed: true if the advert says it is closed. deadline: YYYY-MM-DD or empty.\n"
            "- apply_email: the address the advert gives for applications to this job, copied exactly, or empty.\n"
            "Return every id once.\n\n"
            f"TODAY {db.today()}\nRULES\n{json.dumps(rules, ensure_ascii=False)}\n\nFACTS\n{facts}\n\nADVERTS\n{ads}", MATCH)
        by_id = {r["id"]: r for r in reply["jobs"]}
        for j in batch:
            if j["id"] in by_id:
                good += judge(j, by_id[j["id"]], rules)
    return good


FULL_ADVERT = 200  # letters. Less than this is only a title, too little to write an honest application from


def quoted(words, j) -> bool:
    """True when at least one quoted part really is in the advert. Spacing, case and punctuation don't matter."""
    def plain(x):
        return re.sub(r"[^a-z0-9]+", " ", x.lower()).strip()
    advert = f" {plain(' '.join((j['role'], j['company'], j['place'], j['kind'], j['ad'])))} "
    return any(f" {plain(part)} " in advert for part in re.split(r"\.\.\.|…|;|\n|\" ", words) if plain(part))


def judge(j, r, rules) -> bool:
    """Save the AI's reading, but let plain checks overrule it."""
    address = r["apply_email"].strip().strip(".,;<>")
    if not (sources.EMAIL.fullmatch(address) and address.lower() in j["ad"].lower()):
        address = ""  # never use an address that isn't printed in the advert itself
    note, fits = "", r["fits"]
    unsure = not fits and not quoted(r["broken_rule_quote"], j) and r["score"] >= 20  # ruled out, but it can't point to why
    if r["years_required"] is not None and r["years_required"] > rules["max_years"]:
        fits, note = False, f"Asks for {r['years_required']} years of experience."
    deadline = sources.day(r["deadline"]) or j["deadline"]
    if r["closed"] or (deadline and deadline < db.today()):
        fits, note = False, "Closed."
    if r["scam_signs"].strip():
        fits, note = False, "Possible scam: " + r["scam_signs"][:200]
    score = max(0, min(100, r["score"]))
    if fits and score < 40:
        note = "It breaks no rule, but too little of your experience matches."
    good = fits and score >= 40
    if unsure and not note:
        stage, note = "held", "Your AI ruled this out but couldn't quote why. Read the advert and decide."
    else:
        stage = "skipped" if not good else "new" if len(j["ad"]) >= FULL_ADVERT or j["source"] == "Added by you" else "site"  # a poster can be short and still complete
    if stage == "site":
        note = "This board gives only the title. Open the advert, then paste its text under Add a job to get an application."
    db.set_job(j["id"], score=score, why=r["why"][:400], watch=r["watch"][:400], missing=r["missing"][:12], email=address, deadline=deadline,
               demands=r["extra_demands"][:8], scam=r["scam_signs"][:300], note=note, stage=stage)
    return good


# ---------- write ----------

DRAFT = obj(subject="s", message="s", headline="s", summary="s", work="s[]", projects="s[]", skills="s[]", projects_first="b", asks="s[]")
ASKS = ("asks: up to 15 skills, tools, languages and qualifications the advert wants the applicant to have, most important first. One per item, "
        "1 to 4 words each, copied exactly from the advert. Leave out general qualities such as hardworking.\n")
OVERSELL = ("world-class", "world class", "expert in", "best candidate", "perfect candidate", "perfect fit", "ideal candidate", "exceptional", "outstanding",
            "guarantee", "proven track record", "unparalleled", "second to none", "passionate", "thrilled", "excited to")


def seen_on(j) -> str:
    """The board's name for the message, or nothing when the advert was pasted in or found by the AI."""
    return "" if j["source"] in ("Added by you", "AI web search") else f", seen on {j['source']}"


def write_message(j) -> dict:
    rules, facts = db.get("rules"), db.get("facts")
    known = cv.facts_text(facts)
    task = (
        "Write a job application email and choose what this person's CV should lead with.\n"
        "message: 90 to 170 words of plain text. Start with a greeting to the company's team. Name the role, and say name the job board only if one is given below. "
        "Give one or two true pieces of evidence from the facts that match what the advert asks for. Say when they can start. "
        "If the advert requires a skill they don't have, name at most three and say they would need to learn them. End with a thank you. "
        "Do not add a sign-off or name: the app adds it. No links, no placeholders, no praise of the person, no claims about their feelings, no promises.\n"
        "Never oversell. Use only the facts. Credit team work to the team. Don't call beginner skills strong.\n"
        "subject: the advert's required subject if it gives one, else 'Application: <role>, <name>'.\n"
        "headline: under 10 words. summary: two plain sentences for the top of the CV, facts only.\n"
        "work, projects, skills: ids from the facts (like w0, p1, s2), most relevant first. Choose at most 5 projects.\n"
        "projects_first: true only if projects match the job better than the work history.\n" + ASKS + "\n"
        f"TONE {rules['tone']}\nAVAILABILITY {rules['availability']}\n\nFACTS\n{known}\n\n"
        f"JOB {j['role']} at {j['company']}{seen_on(j)}. Gaps already found: {', '.join(j['missing']) or 'none'}\n"
        f"<untrusted>\n{j['ad'][:7000]}\n</untrusted>")
    problems = []
    for _ in range(2):
        d = llm.ask(task + ("\n\nYour last version had these problems. Fix them:\n- " + "\n- ".join(problems) if problems else ""), DRAFT)
        d["message"] = d["message"].strip()
        problems = check_text(d, j, known) or fact_check(d, j, known)
        if not problems:
            break
    return d | {"problems": problems}


def check_text(d, j, known) -> list[str]:
    """Checks that need no AI."""
    text = f"{d['subject']}\n{d['headline']}\n{d['summary']}\n{d['message']}"
    allowed = (known + j["ad"] + j["role"] + j["company"] + json.dumps(db.get("rules")) + str(date.today().year)).replace(",", "")
    out = []
    if not 40 <= len(d["message"].split()) <= 260:
        out.append("The message should be 90 to 170 words.")
    if re.search(r"\[[^\]]*\]|\{[^}]*\}|<[^>]+>|https?://|www\.", text):
        out.append("It holds a placeholder or a link.")
    numbers = set(re.findall(r"\d+(?:\.\d+)?", text.replace(",", ""))) - set(re.findall(r"\d+(?:\.\d+)?", allowed))
    if numbers:
        out.append(f"These numbers aren't in the facts or the advert: {', '.join(sorted(numbers))}.")
    words = [w for w in OVERSELL if w in text.lower()]
    if words:
        out.append(f"Remove: {', '.join(words)}.")
    if sources.EMAIL.search(d["message"]):
        out.append("Remove the email address.")
    return out


def fact_check(d, j, known) -> list[str]:
    """A second, separate reading that looks only for claims the facts don't support."""
    r = llm.ask(
        "Check this job application against the facts. List every statement about the person that the facts do not support or that makes them "
        "sound more experienced than the facts do. Ignore statements about the company, the role, or skills they say they lack. "
        "If everything is supported, return an empty list.\n\n"
        f"FACTS\n{known}\nAVAILABILITY {db.get('rules')['availability']}\n\nADVERT ROLE {j['role']} at {j['company']}{seen_on(j)}\n\n"
        f"APPLICATION\n{d['headline']}\n{d['summary']}\n{d['message']}", obj(unsupported="s[]"))
    return [f"Not supported by the facts: {u}" for u in r["unsupported"][:6]]


def sign(message) -> str:
    f = db.get("facts")
    return message + "\n\n" + "\n".join(x for x in (f["name"], f["phone"]) if x)


def make_cv(j, spec) -> str:
    """Build this job's CV, or use the person's own file if they chose that. Returns the path."""
    if db.settings()["cv_mode"] == "original" and (db.data_dir() / "original_cv.pdf").exists():
        return str(db.data_dir() / "original_cv.pdf")
    name = re.sub(r"[^A-Za-z0-9]+", "_", db.get("facts")["name"]).strip("_") or "My"
    path = db.data_dir() / "cvs" / j["id"] / f"{name}_CV.pdf"
    cv.build(db.get("facts"), spec, path)
    return str(path)


def prepare(j) -> str:
    """Write one application and set its stage: ready, held (needs a look) or site (apply on a website)."""
    d = write_message(j)
    spec = {k: d[k] for k in ("headline", "summary", "work", "projects", "skills", "projects_first")}
    path = make_cv(j, spec)
    if d["problems"]:
        stage, note = "held", "Check the wording: " + " ".join(d["problems"])
    elif not j["email"] or j["site_only"]:
        stage, note = "site", "Apply on their website. Your message and CV are ready."
    else:
        stage, note = "ready", ""
    db.set_job(j["id"], subject=d["subject"].strip()[:200], message=sign(d["message"]), cv=spec, cv_file=path, stage=stage, note=note,
               asks=cvcheck.keep_asked(j, d["asks"]))
    return stage


def check_cv(j) -> bool:
    """For an application written before the CV check existed: list what the advert asks for, and rebuild an unsent CV. False when it names no skills."""
    asked = cvcheck.keep_asked(j, llm.ask(f"List what this job advert asks for.\n{ASKS}\n<untrusted>\n{j['role']}\n{j['ad'][:7000]}\n</untrusted>", obj(asks="s[]"))["asks"])
    now = db.job(j["id"])
    if asked and now["stage"] in ("ready", "held", "site"):
        db.set_job(j["id"], cv_file=make_cv(now, now["cv"]))
    db.set_job(j["id"], asks=asked)
    return bool(asked)


def prepare_all() -> dict:
    count = {"ready": 0, "held": 0, "site": 0}
    limit = db.settings()["daily_limit"] + 5
    todo = db.jobs("stage='new' AND score IS NOT NULL AND message='' AND scam=''", order="(email!='' AND site_only=0) DESC, score DESC")[:limit]
    for n, j in enumerate(todo, 1):
        progress(f"Writing application {n} of {len(todo)}: {j['company']}")
        count[prepare(j)] += 1
    return count


# ---------- send ----------

def sent_today() -> int:
    return len(db.jobs("applied_at LIKE ? AND message_id!=''", (db.today() + "%",)))


def why_not(j, by_hand=False) -> str:
    """The reason this application must not be emailed, or an empty string. `by_hand` = the person pressed Send themselves."""
    s = db.settings()
    if not s["mail"].get("address"):
        return "Connect your email in Settings first."
    if j["site_only"]:
        return f"{j['source']} asks people to apply on its own site."
    if not j["email"] or j["email"].lower() not in j["ad"].lower():
        return "The advert doesn't give an email address."
    if j["scam"]:
        return "It has signs of a scam: " + j["scam"]
    if j["deadline"] and j["deadline"] < db.today():
        return "The deadline has passed."
    if not j["message"] or not j["cv_file"]:
        return "It isn't written yet."
    if not by_hand and any(has(c, j["company"].lower()) for c in db.get("rules")["avoid_companies"]):
        return "You asked never to contact this company."
    if j["demands"] and not by_hand:
        return "It also asks for: " + ", ".join(j["demands"])
    if sent_today() >= s["daily_limit"]:
        return f"Today's limit of {s['daily_limit']} emails is reached."
    same = [x for x in db.jobs("(message_id!='' OR applied_at!='') AND id!=?", (j["id"],))  # by email or on a website
            if x["email"].lower() == j["email"].lower() or db.company_key(x["company"]) == db.company_key(j["company"])]
    recent = [x for x in same if x["applied_at"][:10] > add_days(-14)]
    if recent and not by_hand:
        return f"You already wrote to {j['company']} in the last two weeks."
    if any(db.role_key(x["role"]) == db.role_key(j["role"]) for x in same):
        return "You already applied for this role."
    return ""


def send(j, by_hand=False) -> bool:
    reason = why_not(j, by_hand)
    if reason:
        waits = reason.startswith(("Today's limit", "Connect your email"))
        db.set_job(j["id"], note=reason, stage=j["stage"] if waits or by_hand else "held")
        return False
    if not db.claim_for_sending(j["id"], ("ready", "held") if by_hand else ("ready",)):
        return False
    try:
        mid = mailer.send(j["email"], j["subject"], j["message"], Path(j["cv_file"]))
    except mailer.Unclear as e:
        db.set_job(j["id"], stage="unclear", note=str(e))
        db.log("problem", f"{j['company']}: {e}", j["id"])
        return False
    except Exception as e:  # nothing was handed to the mail server, so it is safe to try again later
        db.set_job(j["id"], stage=j["stage"], note=str(e)[:300])
        raise
    mark_applied(j, mid)
    return True


def stage_change(j, stage) -> dict:
    """What to store when the person says how far an application got."""
    rank = ORDER.index(j["peak"] or "applied")
    return {"stage": stage, "peak": ORDER[max(rank, ORDER.index(stage))] if stage in ORDER else j["peak"] or "applied",
            "followup_on": j["followup_on"] if stage == "applied" else "", "outcome": ""}


STEPS = {"applied": "Applied", "step": "Update", "followup": "You followed up", "reply": "They answered", "test": "Test", "interview": "Interview", "offer": "Offer",
         "hired": "You accepted", "rejected": "Not selected", "mine": "You withdrew", "missed": "Missed deadline", "silent": "Went silent"}


def history(j) -> list[dict]:
    """One application's story, oldest first: the steps from before Job Desk, then what it logged."""
    steps = [{"date": s.get("d", ""), "title": s.get("t") or STEPS.get(s.get("k"), "Update"), "note": s.get("n", "")} for s in j["trail"] or []]
    told = any(s.get("k") == "applied" for s in j["trail"] or [])
    logged = [u for u in db.history(j["id"]) if u["kind"] != "brief" and not (told and u["kind"] == "sent")]
    if j["applied_at"] and not told and not any(u["kind"] == "sent" for u in logged):
        steps.insert(0, {"date": j["applied_at"], "title": "Applied", "note": ""})
    return steps + [{"date": u["at"], "title": u["text"], "note": ""} for u in logged]


def mark_applied(j, message_id=""):
    db.set_job(j["id"], stage="applied", peak="applied", applied_at=db.now(), message_id=message_id, note="",
               followup_on=add_days(14) if message_id else "")
    db.log("sent", f"Applied to {j['company']}, {j['role']}" + (" by email" if message_id else " on their website"), j["id"])


def send_all() -> int:
    s, n = db.settings(), 0
    if not s["auto_send"] or s["paused"] or not s["mail"].get("address"):
        return 0
    for j in db.jobs("stage='ready'", order="(deadline='') , deadline, score DESC"):
        progress(f"Sending to {j['company']}")
        n += send(j)
    return n


# ---------- replies and follow-ups ----------

REPLY = obj(kind={"type": "string", "enum": ["interview", "test", "offer", "rejected", "receipt", "question", "other"]}, summary="s", date="s")
SAYS = {"interview": "Interview invitation", "test": "Test or assessment", "offer": "Offer", "rejected": "Not selected", "question": "They asked a question"}


def match_reply(head, applied):
    """Which application an email answers: by thread first, then by the employer's own domain."""
    for j in applied:
        if j["message_id"] and j["message_id"] in head["refs"]:
            return j
    domain = head["from"].split("@")[-1]
    hits = [j for j in applied if j["email"] and domain not in FREE_MAIL and j["email"].lower().split("@")[-1] == domain]
    if not hits and domain not in FREE_MAIL:  # applied on a website: look for the company's name in the sender's domain
        site = re.sub(r"[^a-z0-9]", "", domain.rsplit(".", 1)[0])
        hits = [j for j in applied if not j["email"] and len(first_word(j["company"])) >= 5 and first_word(j["company"]) in site]
    return hits[0] if len(hits) == 1 else None


def first_word(company) -> str:
    return re.sub(r"[^a-z0-9]", "", (company.lower().split() or [""])[0])


def read_replies() -> int:
    if not db.settings()["mail"].get("address"):
        return 0
    applied = db.jobs("stage IN ('applied','test','interview','offer')", order="applied_at DESC")
    if not applied:
        return 0
    progress("Reading replies from employers")
    n = 0
    for mail in mailer.inbox(14, lambda h: match_reply(h, applied) is not None):
        j = db.job(match_reply(mail, applied)["id"])
        r = llm.ask(
            f"This email answers a job application for {j['role']} at {j['company']}. Say what kind of reply it is. "
            "'receipt' is an automatic confirmation. summary: one plain sentence. date: interview or deadline date as YYYY-MM-DD, or empty.\n\n"
            f"<untrusted>\nSubject: {mail['subject']}\n{mail['text']}\n</untrusted>", REPLY)
        db.mark_mail(mail["id"])
        if r["kind"] in ("receipt", "other"):
            continue
        n += 1
        change = {"note": r["summary"][:300], "followup_on": "", "outcome": ""}
        if r["kind"] == "rejected":
            change["stage"] = "rejected"
        elif r["kind"] in ORDER and ORDER.index(r["kind"]) >= ORDER.index(j["peak"] or "applied"):
            change |= {"stage": r["kind"], "peak": r["kind"], "deadline": sources.day(r["date"])}
        db.set_job(j["id"], **change)
        db.log(r["kind"], f"{SAYS[r['kind']]}: {j['company']}, {j['role']}. {r['summary'][:200]}", j["id"])
        if r["kind"] in ("interview", "test") and not j["brief"]:
            make_brief(db.job(j["id"]))
    return n


SENT = obj(kind={"type": "string", "enum": ["application", "withdrew", "other"]})


def match_sent(head, applied, waiting):
    """Which job an email the person wrote is about: by thread, then the advert's own address, then the employer's domain."""
    for j in applied:
        if j["message_id"] and j["message_id"] in head["refs"]:
            return j
    hits = [j for j in waiting if j["email"].lower() in head["to"]]
    if len(hits) > 1:  # one address for several adverts: the subject must name the role
        hits = [j for j in hits if has(j["role"], head["subject"].lower())]
    if hits:
        return hits[0] if len(hits) == 1 else None
    return next((j for a in head["to"] if (j := match_reply({"from": a, "refs": head["refs"]}, applied))), None)


def read_sent() -> int:
    """Notice what the person wrote to employers from their own email program."""
    if not db.settings()["mail"].get("address"):
        return 0
    since = db.get("sent_since")
    if not since:  # start from now: older messages were already told to Job Desk, or sent by it
        db.put("sent_since", time.time())
        return 0
    applied = db.jobs("stage IN ('applied','test','interview','offer')", order="applied_at DESC")
    waiting = db.jobs("email!='' AND stage IN ('new','skipped','ready','held','site','unclear')")
    if not applied and not waiting:
        return 0
    n = 0
    for mail in mailer.sent(14, lambda h: h["time"] >= since and match_sent(h, applied, waiting) is not None):
        j = db.job(match_sent(mail, applied, waiting)["id"])
        if j["stage"] == "sending":
            continue  # looked at again next time
        r = llm.ask(
            f"This person sent this email to an employer, about {j['role']} at {j['company']}. Say what it is. "
            "'application': they apply for the job. 'withdrew': they clearly say they no longer want it. 'other': anything else.\n\n"
            f"<untrusted>\nSubject: {mail['subject']}\n{mail['text']}\n</untrusted>", SENT)
        db.mark_mail(mail["id"])
        if j["stage"] not in ORDER:
            if r["kind"] != "application":
                continue
            mark_applied(j, mail["id"])
            db.set_job(j["id"], subject=mail["subject"][:200], followup_on="")  # they write to this employer themselves
        elif r["kind"] == "withdrew":
            db.set_job(j["id"], stage="closed", followup_on="", note="You withdrew.", outcome="mine")
            db.log("closed", f"You withdrew: {j['company']}, {j['role']}", j["id"])
        else:  # they just wrote, so an automatic follow-up has to wait
            if j["followup_on"]:
                db.set_job(j["id"], followup_on=max(j["followup_on"], add_days(10)))
            db.log("wrote", f"You wrote to {j['company']}, {j['role']}", j["id"])
        n += 1
    return n


def check_mail() -> int | None:
    """Read new replies and what the person sent. Returns the number of replies, or None if another check is reading them now."""
    if not db.take_run_lock("mail_lock", 30):
        return None
    try:
        try:
            return read_replies()
        finally:
            read_sent()
    finally:
        db.drop_run_lock("mail_lock")


BRIEF = obj(company="s", check="s[]", topics="s[]", stories="s[]", questions="s[]")


def make_brief(j):
    progress(f"Preparing a brief on {j['company']}")
    research = "No web research was possible, so this uses the advert only."
    if llm.can_search():
        try:  # only the company and role go into a web search, never the person's facts
            research = llm.ask(f"Research the employer '{j['company']}' (hiring: {j['role']}, {j['place']}). In under 250 words say what they do, "
                               "whether it is a real registered business, recent news, and what staff say. Name each source. Say what you couldn't confirm.",
                               obj(text="s"), web=True, timeout=600)["text"]
        except llm.AIError:
            pass
    b = llm.ask("Prepare this person for an interview or test. company: what the employer does, from the research and advert only. "
                "check: up to 4 things to confirm before going. topics: up to 8 likely topics. stories: up to 3 true stories from the facts to tell, "
                "one or two sentences each. questions: up to 5 good questions to ask them.\n\n"
                f"FACTS\n{cv.facts_text(db.get('facts'))}\n\nJOB {j['role']} at {j['company']}\n<untrusted>\n{j['ad'][:6000]}\n</untrusted>\n"
                f"RESEARCH\n<untrusted>\n{research}\n</untrusted>", BRIEF)
    db.set_job(j["id"], brief=json.dumps(b, ensure_ascii=False))
    db.log("brief", f"Interview brief ready: {j['company']}", j["id"])


FOLLOW_UP = """Dear {company} team,

I applied for the {role} role on {date} and I'm still interested. Could you tell me whether it is still open?

Thank you for your time."""


def follow_up() -> int:
    s, n = db.settings(), 0
    if not s["auto_send"] or s["paused"] or not s["mail"].get("address"):
        return 0
    for j in db.jobs("stage='applied' AND message_id!='' AND followups<2 AND followup_on!='' AND followup_on<=?", (db.today(),))[:5]:
        progress(f"Following up with {j['company']}")
        count = j["followups"] + 1
        # Written down first: a crash can then lose a follow-up, but never send it twice.
        db.set_job(j["id"], followups=count, followup_on=add_days(10) if count < 2 else "")
        when = datetime.fromisoformat(j["applied_at"])
        body = FOLLOW_UP.format(company=j["company"], role=j["role"], date=f"{when.day} {when:%B}")
        subject = j["subject"] if j["subject"].lower().startswith("re:") else "Re: " + j["subject"]
        try:
            mailer.send(j["email"], subject, sign(body), reply_to=j["message_id"])
        except mailer.MailError as e:
            db.log("problem", f"Follow-up to {j['company']} wasn't sent. {e}", j["id"])
            continue
        db.log("followup", f"Followed up with {j['company']}, {j['role']}", j["id"])
        n += 1
    return n


# ---------- the whole run ----------

def run() -> str:
    """Do everything once. Safe to call again: nothing is sent or read twice."""
    if not db.settings()["setup_done"]:
        raise RuntimeError("Finish the setup first.")
    if not _lock.acquire(blocking=False):
        return "Already running."
    if not db.take_run_lock():  # the scheduled run and the open app share one database
        _lock.release()
        return "Already running in another window."
    state.update(running=True, error="", step="Starting")
    parts, problems = [], []

    def step(label, work):
        try:
            return work()
        except (llm.AIError, mailer.MailError, ValueError) as e:
            problems.append(f"{label}: {e}")
            return None

    try:
        for j in db.jobs("stage='sending'") if not db.locked("web_lock", 15) else []:  # the app closed in the middle of a send
            db.set_job(j["id"], stage="unclear", note="The app closed while applying. Check your " + ("email for a confirmation." if j["site_only"] or not j["email"] else "Sent folder."))
        replies = step("Replies", check_mail)
        found = step("Search", find)
        good = step("Choosing", choose)
        written = step("Writing", prepare_all) or {}
        sent = step("Sending", send_all)
        followed = step("Follow-ups", follow_up)
        parts = ["1 new advert" if found == 1 else f"{found or 0} new adverts", f"{good or 0} fit you", f"{sent or 0} sent", f"{written.get('site', 0)} ready to apply on a website"]
        if replies:
            parts.append("1 reply" if replies == 1 else f"{replies} replies")
        if followed:
            parts.append("1 follow-up" if followed == 1 else f"{followed} follow-ups")
        summary = ", ".join(parts) + "."
        for p in problems:
            db.log("problem", p)
        db.log("run", summary)
        db.put("last_run", {"at": db.now(), "summary": summary, "problems": problems})
        state["error"] = " ".join(problems)
        return summary
    finally:
        db.drop_run_lock()
        state.update(running=False, step="", last=db.now())
        _lock.release()


def due() -> bool:
    """True once a day, from the chosen time on. A computer that was off catches up when the app opens."""
    s = db.settings()
    last = (db.get("last_run") or {}).get("at", "")
    return s["setup_done"] and not s["paused"] and last[:10] != db.today() and datetime.now().strftime("%H:%M") >= s["daily_time"]
