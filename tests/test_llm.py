"""The API providers, against a small local server that answers the way the real ones document."""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from job_desk import llm, secrets


@pytest.fixture
def api(desk, monkeypatch):
    monkeypatch.undo()
    seen, answers = [], []

    class Handler(BaseHTTPRequestHandler):
        def answer(self, body=None):
            seen.append((self.path, dict(self.headers), body))
            status, data = answers.pop(0)
            raw = data if isinstance(data, bytes) else json.dumps(data).encode()
            self.send_response(status)
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self):
            self.answer()

        def do_POST(self):
            self.answer(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))

        def log_message(self, *a):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}/v1"
    monkeypatch.setattr(secrets, "get", lambda name: "sk-test")
    monkeypatch.setitem(llm.PROVIDERS["anthropic"], "base", base)
    yield type("Api", (), {"seen": seen, "answers": answers, "base": base})
    server.shutdown()


def chat(text):
    return 200, {"choices": [{"message": {"role": "assistant", "content": text}}]}


def test_openai_style(api):
    p = {"id": "custom_api", "model": "some-model", "base": api.base}
    api.answers.append(chat('```json\n{"word": "ready"}\n```'))
    assert llm.test(p) == "ready"
    path, headers, body = api.seen[0]
    assert path == "/v1/chat/completions" and headers["Authorization"] == "Bearer sk-test" and body["model"] == "some-model"
    assert [m["role"] for m in body["messages"]] == ["system", "user"]


def test_anthropic_style(api):
    api.answers.append((200, {"content": [{"type": "text", "text": '{"word": "ready"}'}]}))
    assert llm.test({"id": "anthropic", "model": "m"}) == "ready"
    path, headers, body = api.seen[0]
    names = {k.lower(): v for k, v in headers.items()}
    assert path == "/v1/messages" and names["x-api-key"] == "sk-test" and names["anthropic-version"] and body["max_tokens"]


def test_a_broken_reply_is_asked_for_again_once(api):
    p = {"id": "custom_api", "model": "m", "base": api.base}
    api.answers += [chat("Sorry, here you go"), chat('{"word": "ready"}')]
    assert llm.test(p) == "ready" and "could not be used" in api.seen[1][2]["messages"][1]["content"]
    api.answers += [chat("no"), chat("no")]
    with pytest.raises(llm.AIError, match="could not be read"):
        llm.test(p)


@pytest.mark.parametrize("status,says", [(401, "isn't signed in"), (429, "limit"), (500, "error")])
def test_errors_are_explained(api, status, says):
    api.answers.append((status, {"error": {"message": "x"}}))
    with pytest.raises(llm.AIError, match=says):
        llm.test({"id": "custom_api", "model": "m", "base": api.base})


def test_a_page_instead_of_json_is_explained(api):
    api.answers.append((200, b"<html>login</html>"))
    with pytest.raises(llm.AIError):
        llm.test({"id": "custom_api", "model": "m", "base": api.base})


def test_nothing_listening_is_explained(desk, monkeypatch):
    monkeypatch.undo()
    monkeypatch.setattr(secrets, "get", lambda name: None)
    with pytest.raises(llm.AIError, match="Could not reach"):
        llm.test({"id": "custom_api", "model": "m", "base": "http://127.0.0.1:9"})


def test_model_list(api):
    api.answers.append((200, {"data": [{"id": "models/b"}, {"id": "a"}]}))
    assert llm.models({"id": "custom_api", "base": api.base}) == ["a", "b"]
