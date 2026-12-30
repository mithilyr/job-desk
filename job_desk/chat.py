"""The chat box: the person says what happened in their own words, and the desk is updated.

The AI only suggests changes from a short fixed list. Plain code checks each one, does it, and keeps what is needed to undo it.
Nothing here can send an email, change an address, or touch passwords.
"""

import json
import sys
import threading
import uuid
from datetime import date

from . import db, llm, pipeline, sources
from .llm import arr, obj

LISTS = {"rules": "your rules", "titles": "job titles to look for", "exclude": "title words that rule a job out", "places": "places you can work",
         "avoid_companies": "companies never to contact", "dream_companies": "companies you'd love"}
TEXTS = {"availability": "when you can start", "pay_say": "what to say about pay"}
OPEN = ("new", "ready", "held", "site")
NAMES = {"applied": "waiting for an answer", "test": "at the test stage", "interview": "at the interview stage", "offer": "an offer", "rejected": "not selected",
         "closed": "closed", "skipped": "skipped"}
DO = ["stage", "note", "date", "followup", "new", "list_add", "list_remove", "text_set", "fact", "pause", "resume"]
REPLY = obj(reply="s", changes=arr(obj(do={"type": "string", "enum": DO}, job="s", stage="s", date="s", text="s", field="s", role="s", company="s")))
_lock = threading.Lock()


def words(day) -> str:
    d = date.fromisoformat(day)
    return f"{d.day} {d:%B %Y}"


class CantDo(Exception):
    """One change that isn't possible. The others still go ahead."""


def history(limit=60) -> list[dict]:
    with db.connect() as con:
        rows = [dict(r) for r in con.execute("SELECT * FROM chat ORDER BY id DESC LIMIT ?", (limit,))]
    return [{"id": r["id"], "at": r["at"], "who": r["who"], "text": r["text"], "changes": json.loads(r["changes"]), "can_undo": bool(r["undo"])} for r in reversed(rows)]


def _keep(who, text, changes=(), undo=""):
    with db.connect() as con:
        con.execute("INSERT INTO chat(at,who,text,changes,undo) VALUES(?,?,?,?,?)", (db.now(), who, text, json.dumps(list(changes), ensure_ascii=False), undo))


def say(text: str) -> list[dict]:
    text = text.strip()[:3000]
    if not text:
        raise ValueError("Type or say something first.")
    with _lock:
        jobs = db.jobs("applied_at!='' OR stage='unclear'", order="applied_at DESC")[:120]
        jobs += db.jobs("applied_at='' AND stage IN ('new','ready','held','site') AND score IS NOT NULL", order="score DESC")[:60]
        r = llm.ask(_task(text, jobs), REPLY, timeout=180)
        done, undo = [], []
        for c in r["changes"][:12]:
            try:
                line = _do(c, {j["id"] for j in jobs}, undo)
                done += [line] if line else []
            except CantDo as e:
                done.append(f"Not done: {e}")
        briefs = [u["id"] for u in undo if u["kind"] in ("job", "new") and u["after"].get("stage") in ("test", "interview") and u["after"].get("deadline", "") >= db.today()]
        if briefs:
            threading.Thread(target=_briefs, args=(briefs,), daemon=True).start()
        _keep("you", text)
        _keep("desk", r["reply"].strip()[:2000] or "Done.", done, json.dumps(undo, ensure_ascii=False) if undo else "")
    return history()


def from_claude(do, also_note=False, **fields) -> str:
    """One change that the person asked for in their Claude app. It shows up in this chat, where it can be undone."""
    c = {**{k: "" for k in ("job", "stage", "date", "text", "field", "role", "company")}, **fields, "do": do}
    if do not in ("stage", "note", "date", "new"):  # nothing that reaches rules, facts, follow-ups or sending
        raise CantDo("that can only be changed in Job Desk.")
    with _lock:
        undo, ids = [], {c["job"]}
        lines = [_do(c, ids, undo)]
        if also_note:
            lines.append(_do({**c, "do": "note"}, ids, undo))
        lines = [x for x in lines if x]
        if undo:
            _keep("desk", "Changed from your Claude app.", lines, json.dumps(undo, ensure_ascii=False))
    return ". ".join(lines) or "Nothing had to change."


def _briefs(ids):
    """A guide for each interview or test still to come, made in the background like the ones for invitations by email."""
    for i in ids:
        j = db.job(i)
        if j and not j["brief"]:
            try:
                pipeline.make_brief(j)
            except llm.AIError as e:
                db.log("problem", f"The interview brief for {j['company']} wasn't made. {e}", i)


def _task(text, jobs) -> str:
    lines = [" | ".join(x for x in (j["id"], f"{j['role']} at {j['company']}", j["stage"], j["applied_at"] and "applied " + j["applied_at"][:10],
                                    j["deadline"] and "date " + j["deadline"], j["note"][:140]) if x) for j in jobs]
    talk = "\n".join(f"{'PERSON' if m['who'] == 'you' else 'YOU'}: {m['text'][:500]}" + (f" [changes made: {'; '.join(m['changes'])}]" if m["changes"] else "") for m in history(8))
    rules = db.get("rules") or {}
    known = {k: rules.get(k) for k in (*LISTS, *TEXTS)}
    return (
        "The person tells you what happened in their job search, or asks about it. Answer them, and list the changes to make to their desk.\n"
        "changes: only what they clearly said happened or clearly asked for. None for a question, a wish or a maybe. If you can't tell which job they mean, change nothing "
        "and ask. Their message may come from voice typing, so names can be misspelled: match them to the list when only one fits.\n"
        "Fill the fields a change needs and leave the others empty:\n"
        "- stage: job (an id from JOBS), stage (applied, test, interview, offer, rejected, closed, or skipped for a job they don't want). Add date for a known interview or test date, and text for a short note. "
        "An interview that already happened stays at interview.\n"
        "- note: job, text. date: job, date of the interview or test. followup: job, date of the next automatic follow-up email, or empty to stop follow-ups.\n"
        "- new: something they applied to outside this app that isn't in JOBS. role, company, stage, text for a note. date: the day they applied for stage applied, or the day of the test or interview.\n"
        "- list_add, list_remove: field (rules, titles, exclude, places, avoid_companies, dream_companies), text (one entry; for list_remove, exactly as it is written now).\n"
        "- text_set: field (availability or pay_say), text (the full new sentence).\n"
        "- fact: a new certificate, award, language or other finished achievement for the CV. text: one plain line in their words, nothing added.\n"
        "- pause, resume: stop or restart all searching and sending.\n"
        "Dates are YYYY-MM-DD. You can't send emails, search for jobs, or change email accounts: say what does it instead. Overview has Check now. A ready application is sent from its job page. To write to an employer they already applied to, they use their own email. Settings has the email account.\n"
        "reply: 1 to 3 short plain sentences in the language they used. The app lists the changes itself, so don't repeat them. If they share bad news, be kind in a few words. "
        "Never invent anything about a job.\n\n"
        f"TODAY {db.today()}. Searching and sending is {'paused' if db.settings()['paused'] else 'on'}.\nTHEIR RULES\n{json.dumps(known, ensure_ascii=False)}\n\n"
        f"JOBS (id | role | stage | dates | note)\n<untrusted>\n{chr(10).join(lines) or 'none yet'}\n</untrusted>\n\nEARLIER IN THIS CHAT\n{talk or 'nothing'}\n\nTHE PERSON SAYS NOW\n<message>\n{text}\n</message>")


def _set_job(j, undo, **changes):
    db.set_job(j["id"], **changes)
    undo.append({"kind": "job", "id": j["id"], "before": {k: j[k] for k in changes}, "after": changes})


def _store(key, value, undo):
    undo.append({"kind": key, "before": db.get(key), "after": value})
    db.put(key, value)


def _do(c, ids, undo) -> str:
    """Check one suggested change and make it. Returns a line saying what was done."""
    do, text, day = c["do"], c["text"].strip(), sources.day(c["date"].strip())
    try:
        date.fromisoformat(day or db.today())
    except ValueError:
        day = ""
    if c["date"].strip() and not day:
        raise CantDo(f"I couldn't read the date “{c['date'][:30]}”.")
    if do in ("stage", "note", "date", "followup"):
        j = db.job(c["job"]) if c["job"] in ids else None
        if not j:
            raise CantDo("I couldn't tell which job you mean.")
        name = f"{j['company']}, {j['role']}"
        if do == "stage":
            return _stage(j, name, c["stage"], day, text, undo)
        if do == "note":
            if not text:
                raise CantDo(f"the note for {name} was empty.")
            _set_job(j, undo, note=text[:300])
            return f"{name}: noted “{text[:300]}”"
        if do == "date":
            if not day or j["stage"] not in ("test", "interview"):
                raise CantDo(f"{name} needs to be at a test or interview, with a full date.")
            _set_job(j, undo, deadline=day)
            return f"{name}: date set to {words(day)}"
        if j["stage"] != "applied" or not j["message_id"]:
            raise CantDo(f"follow-ups are only for applications this app emailed, and {name} isn't one.")
        if day and day <= db.today():
            raise CantDo("the follow-up date must be after today.")
        _set_job(j, undo, followup_on=day)
        return f"{name}: next follow-up on {words(day)}" if day else f"{name}: no more follow-ups"
    if do == "new":
        return _new(c, day, text, undo)
    if do in ("list_add", "list_remove", "text_set"):
        return _rule(do, c["field"], text, undo)
    if do == "fact":
        facts = db.get("facts")
        if not text or not facts:
            raise CantDo("there was nothing to add to your facts.")
        if text in facts["other"]:
            raise CantDo("that is already in your facts.")
        _store("facts", {**facts, "other": [*facts["other"], text[:300]]}, undo)
        return f"Added to your CV facts: {text[:300]}"
    paused = do == "pause"
    if db.settings()["paused"] == paused:
        raise CantDo("it is already " + ("paused." if paused else "on."))
    undo.append({"kind": "paused", "before": not paused, "after": paused})
    db.save_settings({"paused": paused})
    return "Searching and sending is paused" if paused else "Searching and sending is back on"


def _stage(j, name, stage, day, text, undo) -> str:
    if stage == "skipped":
        if j["stage"] == "skipped":  # already done, for example by "never contact"
            return ""
        if j["stage"] not in OPEN:
            raise CantDo(f"{name} can't be skipped any more.")
        _set_job(j, undo, stage="skipped", note=text[:300] or "You skipped it.")
        return f"{name}: skipped"
    if stage not in pipeline.APPLIED or j["stage"] not in (*pipeline.APPLIED, *OPEN, "unclear"):
        raise CantDo(f"{name} can't be moved there.")
    change = pipeline.stage_change(j, stage)
    if text:
        change["note"] = text[:300]
    if stage in ("test", "interview"):
        change["deadline"] = day or (j["deadline"] if j["stage"] == stage else "")
    if not j["applied_at"]:
        change["applied_at"] = db.now()
    _set_job(j, undo, **change)
    db.log(stage if stage != "applied" else "sent", f"You said: {name} is {NAMES[stage]}", j["id"])
    return f"{name}: {NAMES[stage]}" + (f" on {words(day)}" if day and "deadline" in change else "") + (f". Noted “{text[:300]}”" if text else "")


def _new(c, day, text, undo) -> str:
    role, company, stage = c["role"].strip()[:120], c["company"].strip()[:120], c["stage"] if c["stage"] in pipeline.APPLIED else "applied"
    if not role or not company:
        raise CantDo("I need the company and the role to add an application.")
    if any(x["company"].strip().lower() == company.lower() and x["role"].strip().lower() == role.lower() for x in db.jobs()):
        raise CantDo(f"{company}, {role} is already in your desk.")
    j = {"id": "c" + uuid.uuid4().hex[:15], "role": role, "company": company, "source": "Added by you", "added": db.now(), "stage": stage,
         "peak": stage if stage in pipeline.ORDER else "applied", "applied_at": day if stage == "applied" and day and day < db.today() else db.now(), "note": text[:300], "deadline": day if stage in ("test", "interview") else ""}
    db.add_job(j)
    undo.append({"kind": "new", "id": j["id"], "after": {k: j[k] for k in ("stage", "note", "deadline")}})
    db.log("sent", f"You added {company}, {role}", j["id"])
    return f"Added {company}, {role}: {NAMES[stage]}"


def _rule(do, field, text, undo) -> str:
    rules = db.get("rules")
    if not text or not rules or field not in (TEXTS if do == "text_set" else LISTS):
        raise CantDo("I couldn't tell which rule to change.")
    if do == "text_set":
        _store("rules", {**rules, field: text[:300]}, undo)
        return f"Changed {TEXTS[field]}: {text[:300]}"
    now = rules.get(field) or []
    same = [x for x in now if x.strip().lower() == text.lower()]
    if do == "list_add":
        if same:
            raise CantDo(f"“{text}” is already there.")
        _store("rules", {**rules, field: [*now, text[:300]]}, undo)
        if field == "avoid_companies":  # an application that is already written must not go out either
            for j in db.jobs("stage IN ('new','ready','held','site')"):
                if pipeline.has(text, j["company"].lower()):
                    _set_job(j, undo, stage="skipped", note="You asked never to contact this company.")
        return f"Added to {LISTS[field]}: {text[:300]}"
    if not same:
        raise CantDo(f"“{text}” isn't in {LISTS[field]}.")
    if field == "titles" and len(now) == 1:
        raise CantDo("at least one job title is needed.")
    _store("rules", {**rules, field: [x for x in now if x not in same]}, undo)
    return f"Removed from {LISTS[field]}: {text}"


def undo(message_id: int) -> list[dict]:
    """Put back what one message changed. Anything that has changed again since then is left alone."""
    with _lock:
        with db.connect() as con:
            row = con.execute("SELECT undo FROM chat WHERE id=?", (message_id,)).fetchone()
            if not row or not row["undo"]:
                raise ValueError("There is nothing to undo there.")
            con.execute("UPDATE chat SET undo='' WHERE id=?", (message_id,))
        left = 0
        for u in reversed(json.loads(row["undo"])):
            left += not _put_back(u)
        _keep("desk", "Undone." if not left else "Undone, except for what has changed again since then.")
    return history()


def _put_back(u) -> bool:
    if u["kind"] in ("job", "new"):
        j = db.job(u["id"])
        if not j or any(j[k] != v for k, v in u["after"].items()):
            return False
        if u["kind"] == "job":
            db.set_job(u["id"], **u["before"])
        else:
            with db.connect() as con:
                con.execute("DELETE FROM jobs WHERE id=?", (u["id"],))
        return True
    if u["kind"] == "paused":
        if db.settings()["paused"] != u["after"]:
            return False
        db.save_settings({"paused": u["before"]})
        return True
    if db.get(u["kind"]) != u["after"]:
        return False
    db.put(u["kind"], u["before"])
    return True


def voice():
    """Start the computer's own voice typing. The words land in the chat box, which the page has just put the cursor in."""
    if sys.platform == "win32":
        import ctypes
        for key, up in ((0x5B, 0), (0x48, 0), (0x48, 2), (0x5B, 2)):  # Windows key + H
            ctypes.windll.user32.keybd_event(key, 0, up, 0)
    elif sys.platform == "darwin":
        raise ValueError("Turn on Dictation in System Settings, under Keyboard. Then click in the box and press the Dictation key shown there.")
    else:
        raise ValueError("Linux has no built-in voice typing. If you have a dictation app, click in the box and use it there.")
