"""Email is noticed as it arrives: what a new or sent message changes, and how the watcher waits."""
import socket
import time

import pytest

from job_desk import db, llm, mailer, pipeline, schedule, watch

read_sent_folder = mailer.sent  # conftest replaces it for the other tests


def written(desk, monkeypatch, **mail):
    """The person writes this from their own email program."""
    m = {"id": "<s1>", "from": "amaya@example.com", "to": ["jobs@lakefoods.example"], "refs": "", "subject": "Data Analyst", "text": "I apply for this role.", "time": time.time() + 5} | mail
    db.put("sent_since", db.get("sent_since") or time.time() - 60)
    monkeypatch.setattr(pipeline.mailer, "sent", lambda days, wanted: [m] if wanted(m) and not db.mail_seen(m["id"]) else [])
    return pipeline.check_mail()


def test_an_application_the_person_sent_is_marked_and_not_sent_again(desk, monkeypatch):
    job = desk.add()
    pipeline.choose()
    written(desk, monkeypatch)
    j = db.job(job)
    assert (j["stage"], j["message_id"], j["followup_on"]) == ("applied", "<s1>", "")
    pipeline.run()
    assert desk.sent == []


def test_a_question_to_an_employer_is_not_an_application(desk, monkeypatch):
    job = desk.add()
    pipeline.choose()
    written(desk, monkeypatch, text="Is the office near the station?")
    assert db.job(job)["stage"] == "new" and db.mail_seen("<s1>")


def test_writing_again_moves_the_follow_up_and_withdrawing_closes(desk, monkeypatch):
    job = desk.add()
    pipeline.run()
    db.set_job(job, followup_on=db.today())
    written(desk, monkeypatch, text="Any news?")
    assert db.job(job)["followup_on"] == pipeline.add_days(10)
    written(desk, monkeypatch, id="<s2>", to=["someone@else.example"], refs="<1@example.com>", text="I withdraw my application.")
    assert (db.job(job)["stage"], db.job(job)["followup_on"]) == ("closed", "")


def test_old_and_unrelated_sent_mail_is_not_read(desk, monkeypatch):
    desk.add()
    pipeline.choose()
    monkeypatch.setattr(llm, "ask", lambda *a, **k: pytest.fail("the AI was given a private email"))
    written(desk, monkeypatch, to=["friend@else.example"])
    written(desk, monkeypatch, time=time.time() - 9999)


def test_one_address_for_two_adverts_needs_the_role_in_the_subject(desk):
    a, b = desk.add(), desk.add(role="Reporting Analyst")
    pipeline.choose()
    waiting = [db.job(a), db.job(b)]
    head = {"to": ["jobs@lakefoods.example"], "refs": "", "subject": "Hello"}
    assert pipeline.match_sent(head, [], waiting) is None
    assert pipeline.match_sent(head | {"subject": "Reporting Analyst role"}, [], waiting)["id"] == b


def test_two_checks_never_read_the_same_mail_together(desk):
    assert db.take_run_lock("mail_lock", 30)
    assert pipeline.check_mail() is None
    assert db.take_run_lock()  # the daily check is not held up by it
    db.drop_run_lock("mail_lock")
    assert pipeline.check_mail() == 0


def test_the_sent_folder_is_found_in_any_language():
    def box(*lines):
        return type("Box", (), {"list": lambda self: ("OK", list(lines))})()
    assert mailer._sent_folder(box(rb'(\HasNoChildren) "/" "INBOX"', rb'(\HasNoChildren \Sent) "/" "[Gmail]/Gesendet"')) == '"[Gmail]/Gesendet"'
    assert mailer._sent_folder(box(rb'(\Sent) NIL Sent')) == "Sent"
    assert mailer._sent_folder(box(rb'(\HasNoChildren) "/" "Sent"', None)) == ""


class Sock(socket.socket):
    def pending(self):
        return 0


def pair():
    ours, server = socket.socketpair()
    s = Sock(ours.family, ours.type, ours.proto, fileno=ours.detach())
    s.settimeout(1)
    return type("Box", (), {"sock": s})(), server


def test_waiting_ends_at_once_for_a_message_and_not_for_small_talk():
    (a, a_server), (b, b_server) = pair(), pair()
    a_server.sendall(b"* OK Still here\r\n")
    assert mailer.wait([a, b], 0.3) is False
    b_server.sendall(b"* 24 EXISTS\r\n")
    start = time.monotonic()
    assert mailer.wait([a, b], 20) is True and time.monotonic() - start < 5
    a_server.close()
    with pytest.raises(mailer.Offline):
        mailer.wait([a, b], 20)
    for x in (a.sock, b.sock, b_server):
        x.close()


def test_the_watcher_listens_before_it_looks_and_tells_trouble_once(desk, monkeypatch):
    did = []
    monkeypatch.setattr(mailer, "listen", lambda m: did.append("listen") or ["box"])
    monkeypatch.setattr(mailer, "wait", lambda boxes, s: did.append("wait") or True)
    monkeypatch.setattr(mailer, "hang_up", lambda boxes: did.append("end"))
    monkeypatch.setattr(pipeline, "check_mail", lambda: did.append("look") or 0)
    assert watch.once() == 0 and did == ["listen", "look", "wait", "end"]
    assert watch.status()["background"] is False

    def refuse(m):
        raise mailer.MailError("Refused.")
    monkeypatch.setattr(mailer, "listen", refuse)
    assert watch.once() == watch.once() == watch.LOOK_ANYWAY
    assert [u["text"] for u in db.updates()].count("Refused.") == 1

    def offline(m):
        raise mailer.Offline("No internet.")
    monkeypatch.setattr(mailer, "listen", offline)
    watch.once()
    assert "No internet." not in [u["text"] for u in db.updates()]


def test_the_background_watcher_ends_when_switched_off(desk):
    db.save_settings({"when_closed": False})
    watch.run(background=True)  # returns instead of running for ever


def test_people_who_already_check_when_closed_get_the_watcher_once(desk, monkeypatch):
    did = []
    monkeypatch.setitem(schedule.__dict__, "_windows_on", did.append)
    monkeypatch.setitem(schedule.__dict__, "_mac_on", did.append)
    monkeypatch.setitem(schedule.__dict__, "_linux_on", did.append)
    schedule.add_watching()
    assert did == []
    db.save_settings({"when_closed": True})
    schedule.add_watching()
    schedule.add_watching()
    assert did == ["08:00"]
