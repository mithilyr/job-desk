"""Email from the user's own address: send applications (SMTP) and read replies (IMAP, read-only)."""

import email
import email.policy
import imaplib
import re
import select
import smtplib
import ssl
import time
from datetime import datetime, timedelta
from email.message import EmailMessage
from email.utils import formataddr, getaddresses, make_msgid, parseaddr, parsedate_to_datetime
from pathlib import Path

from . import db, secrets
from .sources import EMAIL, strip_html

PRESETS = {
    "gmail": {"name": "Gmail", "smtp": "smtp.gmail.com", "smtp_port": 465, "imap": "imap.gmail.com",
              "help": "Turn on 2-Step Verification, then create an app password. Your normal password won't work.",
              "link": "https://myaccount.google.com/apppasswords"},
    "yahoo": {"name": "Yahoo", "smtp": "smtp.mail.yahoo.com", "smtp_port": 465, "imap": "imap.mail.yahoo.com",
              "help": "Create an app password in Yahoo account security.", "link": "https://login.yahoo.com/account/security"},
    "zoho": {"name": "Zoho", "smtp": "smtp.zoho.com", "smtp_port": 465, "imap": "imap.zoho.com",
             "help": "Turn on IMAP in Zoho Mail, then create an app password.", "link": "https://accounts.zoho.com/home#security/app_password"},
    "other": {"name": "Another provider", "smtp": "", "smtp_port": 465, "imap": "",
              "help": "Ask your provider for its SMTP and IMAP server names."},
}


class MailError(Exception):
    pass


class Offline(MailError):
    """The mail server could not be reached. Worth trying again soon."""


class Unclear(MailError):
    """The connection broke after the message was handed over, so it may or may not have gone."""


def config() -> dict:
    m = db.settings()["mail"]
    if not m.get("address"):
        raise MailError("No email is connected.")
    return m


def _password() -> str:
    p = secrets.get("mail")
    if not p:
        raise MailError("The email password isn't saved on this computer. Connect your email again in Settings.")
    return p


def _smtp(m):
    ctx = ssl.create_default_context()
    if int(m["smtp_port"]) == 465:
        s = smtplib.SMTP_SSL(m["smtp"], 465, context=ctx, timeout=40)
    else:
        s = smtplib.SMTP(m["smtp"], int(m["smtp_port"]), timeout=40)
        s.starttls(context=ctx)
    s.login(m["address"], _password())
    return s


def _imap(m):
    box = imaplib.IMAP4_SSL(m["imap"], ssl_context=ssl.create_default_context(), timeout=40)
    box.login(m["address"], _password())
    return box


def test(m):
    """Sign in to both servers. Sends nothing."""
    try:
        _smtp(m).quit()
        _imap(m).logout()
    except (smtplib.SMTPAuthenticationError, imaplib.IMAP4.error):
        raise MailError("The address or app password was not accepted. Use an app password, not your normal one.") from None
    except smtplib.SMTPServerDisconnected:
        raise MailError("The mail server closed the connection. This usually means the address or app password is wrong.") from None
    except (OSError, smtplib.SMTPException) as e:
        raise MailError(f"Could not reach the mail server ({type(e).__name__}). Check the server names.") from None


def send(to: str, subject: str, body: str, cv: Path | None = None, reply_to: str = "") -> str:
    """Send one plain email to one address and return its Message-ID."""
    if not EMAIL.fullmatch(to):
        raise MailError("That is not a valid email address.")
    m = config()
    msg = EmailMessage()
    msg["From"] = formataddr(((db.get("facts") or {}).get("name", ""), m["address"]))
    msg["To"] = to
    msg["Subject"] = re.sub(r"[\r\n]+", " ", subject)
    msg["Message-ID"] = make_msgid(domain=m["address"].split("@")[1])
    if reply_to:
        msg["In-Reply-To"] = msg["References"] = reply_to
    msg.set_content(body)
    if cv:
        msg.add_attachment(cv.read_bytes(), maintype="application", subtype="pdf", filename=cv.name)
    try:
        s = _smtp(m)
    except smtplib.SMTPAuthenticationError:
        raise MailError("Your email account refused the app password. Connect it again in Settings.") from None
    except (OSError, smtplib.SMTPException) as e:
        raise MailError(f"Could not reach your mail server ({type(e).__name__}).") from None
    db.mark_mail(msg["Message-ID"])  # so its copy in the Sent folder isn't taken for one the person wrote
    try:
        s.send_message(msg)
    except smtplib.SMTPResponseException as e:
        raise MailError(f"The mail server refused the message ({e.smtp_code}).") from None
    except (smtplib.SMTPRecipientsRefused, smtplib.SMTPSenderRefused):
        raise MailError("The mail server refused that address.") from None
    except (OSError, smtplib.SMTPException):
        raise Unclear("The connection dropped while sending. Check your Sent folder before trying again.") from None
    finally:
        try:
            s.quit()
        except (OSError, smtplib.SMTPException):
            pass
    return msg["Message-ID"]


def _text(msg) -> str:
    part = msg.get_body(preferencelist=("plain", "html"))
    if part is None:
        return ""
    try:
        raw = part.get_content()
    except (LookupError, UnicodeError, KeyError):
        return ""
    return strip_html(raw) if part.get_content_type() == "text/html" else raw


def _sent_folder(box) -> str:
    """The Sent folder's name, which depends on the provider and language. Empty when the server doesn't mark one."""
    for line in box.list()[1] or []:
        m = re.match(rb'\([^)]*\\Sent\b[^)]*\) (?:"[^"]*"|NIL) (.+)$', line, re.I) if isinstance(line, bytes) else None
        if m:
            return m[1].decode("ascii", "replace").strip()  # already quoted by the server
    return ""


def _when(text) -> float:
    try:
        return parsedate_to_datetime(text).timestamp()
    except (TypeError, ValueError, OverflowError, OSError):
        return 0


def inbox(days: int, wanted) -> list[dict]:
    """New messages from the last `days` for which wanted(headers) is true. Nothing is marked read, moved or deleted."""
    return _read(days, wanted)


def sent(days: int, wanted) -> list[dict]:
    """The same, for the messages the person sent."""
    return _read(days, wanted, in_sent=True)


def _read(days, wanted, in_sent=False) -> list[dict]:
    m = config()
    try:
        box = _imap(m)
    except (imaplib.IMAP4.abort, OSError) as e:
        raise Offline(f"Could not read your email ({type(e).__name__}).") from None
    except imaplib.IMAP4.error as e:
        raise MailError(f"Could not read your email ({type(e).__name__}).") from None
    found = []
    try:
        folder = _sent_folder(box) if in_sent else "INBOX"
        if not folder:
            return []
        box.select(folder, readonly=True)
        months = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
        d = datetime.now() - timedelta(days=days)
        _, ids = box.search(None, f'(SINCE "{d.day:02d}-{months[d.month - 1]}-{d.year}")')
        ids, heads = ids[0].split()[-600:], []
        for i in range(0, len(ids), 200):  # many at once: one request per message takes minutes on a busy inbox
            _, data = box.fetch(b",".join(ids[i:i + 200]).decode(),
                                "(BODY.PEEK[HEADER.FIELDS (FROM TO CC SUBJECT DATE MESSAGE-ID IN-REPLY-TO REFERENCES)])")
            heads += [(d[0].split()[0].decode(), d[1]) for d in data if isinstance(d, tuple)]
        for n, raw in heads:
            h = email.message_from_bytes(raw, policy=email.policy.default)
            head = {"id": str(h.get("Message-ID", "")).strip(), "from": parseaddr(str(h.get("From", "")))[1].lower(),
                    "subject": str(h.get("Subject", "")), "date": str(h.get("Date", "")),
                    "to": [a.lower() for _, a in getaddresses([str(h.get("To", "")), str(h.get("Cc", ""))])], "time": _when(str(h.get("Date", ""))),
                    "refs": f"{h.get('In-Reply-To', '')} {h.get('References', '')}"}
            if not head["id"] or db.mail_seen(head["id"]) or not wanted(head):
                continue
            _, data = box.fetch(n, "(BODY.PEEK[]<0.400000>)")
            if data and isinstance(data[0], tuple):
                head["text"] = _text(email.message_from_bytes(data[0][1], policy=email.policy.default))[:8000]
                found.append(head)
    except (imaplib.IMAP4.abort, OSError) as e:
        raise Offline(f"Reading your email stopped early ({type(e).__name__}).") from None
    except imaplib.IMAP4.error as e:
        raise MailError(f"Reading your email stopped early ({type(e).__name__}).") from None
    finally:
        try:
            box.logout()
        except (imaplib.IMAP4.error, OSError):
            pass
    return found


# ---------- being told about new mail (IMAP IDLE) ----------

def listen(m) -> list:
    """Open connections on which the server reports changes in the inbox and the Sent folder. Empty if it can't do that."""
    boxes = []
    try:
        for in_sent in (False, True):
            box = _imap(m)
            boxes.append(box)
            if b"IDLE" not in box.capability()[1][0].upper().split():
                hang_up(boxes)
                return []
            folder = _sent_folder(box) if in_sent else "INBOX"
            if not folder:
                hang_up([boxes.pop()])
                continue
            box.select(folder, readonly=True)
            box.send(b"JD1 IDLE\r\n")
            while not (line := box.readline()).startswith(b"+"):
                if not line or line.startswith(b"JD1"):
                    raise OSError("The server ended the connection.")
            box.sock.settimeout(1)
    except (imaplib.IMAP4.abort, OSError) as e:
        hang_up(boxes)
        raise Offline(f"Could not reach your mail server ({type(e).__name__}).") from None
    except imaplib.IMAP4.error:
        hang_up(boxes)
        raise MailError("Your email account refused the app password. Connect it again in Settings.") from None
    return boxes


def wait(boxes, seconds) -> bool:
    """True as soon as a message arrives in one of the folders, False when the time is up."""
    if not boxes:
        time.sleep(seconds)
        return False
    end = time.monotonic() + seconds
    try:
        while (left := end - time.monotonic()) > 0:
            for sock in select.select([b.sock for b in boxes], [], [], left)[0]:
                try:
                    data = sock.recv(65536)
                    while sock.pending():
                        data += sock.recv(65536)
                except TimeoutError:  # only encryption housekeeping, no message
                    continue
                if not data:
                    raise OSError("closed")
                if b"EXISTS" in data.upper():
                    return True
    except (OSError, ValueError) as e:
        raise Offline(f"The connection to your mail server ended ({type(e).__name__}).") from None
    return False


def hang_up(boxes):
    for box in boxes:
        try:
            box.send(b"DONE\r\nJD2 LOGOUT\r\n")
        except (OSError, ValueError, imaplib.IMAP4.error):
            pass
        try:
            box.shutdown()
        except (OSError, ValueError, imaplib.IMAP4.error):
            pass
