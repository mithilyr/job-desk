"""Email from the user's own address: send applications (SMTP) and read replies (IMAP, read-only)."""

import email
import email.policy
import imaplib
import re
import smtplib
import ssl
from datetime import datetime, timedelta
from email.message import EmailMessage
from email.utils import formataddr, make_msgid, parseaddr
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


def inbox(days: int, wanted) -> list[dict]:
    """New messages from the last `days` for which wanted(headers) is true. Nothing is marked read, moved or deleted."""
    m = config()
    try:
        box = _imap(m)
    except (imaplib.IMAP4.error, OSError) as e:
        raise MailError(f"Could not read your inbox ({type(e).__name__}).") from None
    found = []
    try:
        box.select("INBOX", readonly=True)
        months = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
        d = datetime.now() - timedelta(days=days)
        _, ids = box.search(None, f'(SINCE "{d.day:02d}-{months[d.month - 1]}-{d.year}")')
        ids, heads = ids[0].split()[-600:], []
        for i in range(0, len(ids), 200):  # many at once: one request per message takes minutes on a busy inbox
            _, data = box.fetch(b",".join(ids[i:i + 200]).decode(),
                                "(BODY.PEEK[HEADER.FIELDS (FROM SUBJECT DATE MESSAGE-ID IN-REPLY-TO REFERENCES)])")
            heads += [(d[0].split()[0].decode(), d[1]) for d in data if isinstance(d, tuple)]
        for n, raw in heads:
            h = email.message_from_bytes(raw, policy=email.policy.default)
            head = {"id": str(h.get("Message-ID", "")).strip(), "from": parseaddr(str(h.get("From", "")))[1].lower(),
                    "subject": str(h.get("Subject", "")), "date": str(h.get("Date", "")),
                    "refs": f"{h.get('In-Reply-To', '')} {h.get('References', '')}"}
            if not head["id"] or db.mail_seen(head["id"]) or not wanted(head):
                continue
            _, data = box.fetch(n, "(BODY.PEEK[]<0.400000>)")
            if data and isinstance(data[0], tuple):
                head["text"] = _text(email.message_from_bytes(data[0][1], policy=email.policy.default))[:8000]
                found.append(head)
    except (imaplib.IMAP4.error, OSError) as e:
        raise MailError(f"Reading your inbox stopped early ({type(e).__name__}).") from None
    finally:
        try:
            box.logout()
        except (imaplib.IMAP4.error, OSError):
            pass
    return found
