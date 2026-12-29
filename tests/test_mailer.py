"""Reading the inbox: few requests, only wanted messages opened, nothing marked read."""
from job_desk import db, mailer

read_inbox = mailer.inbox  # conftest replaces it for the other tests


class Box:
    def __init__(self, n):
        self.n, self.calls = n, []

    def select(self, box, readonly=False):
        assert readonly

    def search(self, *_):
        return "OK", [b" ".join(str(i).encode() for i in range(1, self.n + 1))]

    def fetch(self, ids, what):
        assert "PEEK" in what
        self.calls.append(what)
        out = []
        for i in (ids.decode() if isinstance(ids, bytes) else ids).split(","):
            text = f"From: Someone <a{i}@b.lk>\r\nSubject: Mail {i}\r\nMessage-ID: <{i}@b.lk>\r\nReferences: <app{i}@me>\r\n\r\n"
            if "HEADER" not in what:
                text += f"Hello {i}"
            out += [(f"{i} (BODY[] {{{len(text)}}}".encode(), text.encode()), b")"]
        return "OK", out

    def logout(self):
        pass


def test_headers_come_in_batches_and_only_wanted_mail_is_opened(desk, monkeypatch):
    box = Box(450)
    monkeypatch.setattr(mailer, "config", lambda: {"address": "me@example.com"})
    monkeypatch.setattr(mailer, "_imap", lambda m: box)
    got = read_inbox(14, lambda h: "<app321@me>" in h["refs"])
    assert [(g["id"], g["text"]) for g in got] == [("<321@b.lk>", "Hello 321")]
    assert len(box.calls) == 4  # three batches of headers, one message
    db.mark_mail("<321@b.lk>")
    assert read_inbox(14, lambda h: "<app321@me>" in h["refs"]) == []
