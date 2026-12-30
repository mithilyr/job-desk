"""Notice email the moment it arrives or is sent, and update the jobs. It only reads mail and never sends any.

The mail server tells us over a connection that we open (IMAP IDLE), so no public web address is needed.
The open app runs this in a thread. When the window is closed, the computer's scheduler keeps `job-desk watch` running.
"""

import time
from datetime import datetime, timedelta
from pathlib import Path

from . import db, llm, mailer, pipeline

LOOK_ANYWAY = 15 * 60  # also look this often, in case a connection died quietly
LOOK_WITHOUT_IDLE = 5 * 60  # for the few servers that can't push


def status() -> dict | None:
    """Who is watching, or None. The note is renewed about every 30 seconds."""
    w = db.get("watching")
    return w if w and datetime.now() - datetime.fromisoformat(w["at"]) < timedelta(minutes=2) else None


def _code() -> float:
    """Changes when Job Desk is updated, so a background watcher ends and the scheduler starts the new version."""
    try:
        return (Path(__file__).parent / "__init__.py").stat().st_mtime
    except OSError:
        return 0


def _wanted(s) -> bool:
    return bool(s["setup_done"] and not s["paused"] and s["mail"].get("address"))


def _trouble(text):
    """Tell the person once, not at every try."""
    if text != db.get("mail_trouble"):
        db.put("mail_trouble", text)
        if text:
            db.log("problem", text)


def _hold(boxes, mail, background, seconds):
    """Return when the mail server reports something, or when it is time to look anyway."""
    end = time.time() + seconds
    while time.time() < end:
        s = db.settings()
        if not _wanted(s) or s["mail"] != mail or (background and not s["when_closed"]):
            return
        db.put("watching", {"at": db.now(), "background": background})
        before = time.time()
        if mailer.wait(boxes, 30) or time.time() - before > 90:  # something happened, or the computer was asleep
            return


def once(background=False) -> int:
    """Listen, look, then wait. Returns how many seconds to rest before the next round."""
    mail, boxes = db.settings()["mail"], []
    try:
        # Listening starts before looking, so an email that arrives in between is not missed.
        boxes = mailer.listen(mail)
        busy = False
        try:
            busy = pipeline.check_mail() is None
            _trouble("")
        except mailer.Offline:
            raise
        except (llm.AIError, mailer.MailError, ValueError) as e:
            _trouble(f"New emails could not be read. {e}")
        _hold(boxes, mail, background, 30 if busy else LOOK_ANYWAY if boxes else LOOK_WITHOUT_IDLE)
        return 0
    except mailer.Offline:  # no internet is normal on a laptop: say nothing and try again
        return 60
    except mailer.MailError as e:
        _trouble(str(e))
        return LOOK_ANYWAY  # asking again and again with a wrong password can lock an account
    finally:
        mailer.hang_up(boxes)


def run(background=False):
    code = _code()
    while True:
        rest = 30
        try:
            s, other = db.settings(), status()
            if background and (not s["when_closed"] or _code() != code):
                return
            if _wanted(s) and (background or not (other and other["background"])):
                rest = once(background)
        except Exception as e:  # watching must go on
            rest = 600
            _trouble(f"Watching your email stopped for a moment ({type(e).__name__}).")
        end = time.time() + rest
        while time.time() < end and not (background and (_code() != code or not db.settings()["when_closed"])):
            time.sleep(min(30, max(0.1, end - time.time())))
