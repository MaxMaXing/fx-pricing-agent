from fastapi.testclient import TestClient

import app
from agent.schemas import FinalAnswer


def test_api_ask_uses_fake_agent_without_an_api_call(monkeypatch) -> None:
    calls: list[str] = []

    def fake_agent(question: str, trace_callback=None) -> FinalAnswer:
        calls.append(question)
        return FinalAnswer(value="123.45", currency="USD", observed_at="2026-11-03T14:00:00Z", source_tool="fake", refused=False, refusal_reason=None, text="fake")

    monkeypatch.setitem(app.RUNNERS, "agent", fake_agent)
    monkeypatch.setattr(app, "limiter", app.RateLimiter())
    response = TestClient(app.app).post("/api/ask", json={"question": "test", "mode": "agent"}, headers={"X-Session-ID": "test-session"})

    assert response.status_code == 200
    assert response.json()["answer"]["value"] == "123.45"
    assert calls == ["test"]


def test_api_ask_refuses_at_limit_without_calling_fake_agent(monkeypatch) -> None:
    calls: list[str] = []

    def fake_agent(question: str, trace_callback=None) -> FinalAnswer:
        calls.append(question)
        raise AssertionError("fake agent must not be called")

    monkeypatch.setitem(app.RUNNERS, "agent", fake_agent)
    monkeypatch.setattr(app, "limiter", app.RateLimiter(daily_limit=1))
    client = TestClient(app.app)
    headers = {"X-Session-ID": "limited-session"}
    assert client.post("/api/ask", json={"question": "one", "mode": "agent"}, headers=headers).status_code == 200
    response = client.post("/api/ask", json={"question": "two", "mode": "agent"}, headers=headers)

    assert response.status_code == 200
    assert "daily limit" in response.json()["answer"]["refusal_reason"]
    assert calls == ["one"]


def test_same_forwarded_ip_shares_limit_across_session_headers(monkeypatch) -> None:
    calls: list[str] = []

    def fake_agent(question: str, trace_callback=None) -> FinalAnswer:
        calls.append(question)
        return FinalAnswer(value="1", currency="USD", observed_at="", source_tool="fake", refused=False, refusal_reason=None, text="fake")

    monkeypatch.setitem(app.RUNNERS, "agent", fake_agent)
    monkeypatch.setattr(app, "limiter", app.RateLimiter(daily_limit=10, identifier_limit=1))
    client = TestClient(app.app)
    first = {"X-Forwarded-For": "203.0.113.9", "X-Session-ID": "first"}
    second = {"X-Forwarded-For": "1.2.3.4, 203.0.113.9", "X-Session-ID": "new"}

    assert client.post("/api/ask", json={"question": "one", "mode": "agent"}, headers=first).json()["answer"]["refused"] is False
    limited = client.post("/api/ask", json={"question": "two", "mode": "agent"}, headers=second).json()

    assert limited["answer"]["refused"] is True
    assert calls == ["one"]


def test_different_forwarded_ips_have_separate_limits(monkeypatch) -> None:
    def fake_agent(question: str, trace_callback=None) -> FinalAnswer:
        return FinalAnswer(value="1", currency="USD", observed_at="", source_tool="fake", refused=False, refusal_reason=None, text="fake")

    monkeypatch.setitem(app.RUNNERS, "agent", fake_agent)
    monkeypatch.setattr(app, "limiter", app.RateLimiter(daily_limit=10, identifier_limit=1))
    client = TestClient(app.app)

    first = client.post("/api/ask", json={"question": "one", "mode": "agent"}, headers={"X-Forwarded-For": "1.2.3.4, 203.0.113.10"})
    second = client.post("/api/ask", json={"question": "two", "mode": "agent"}, headers={"X-Forwarded-For": "1.2.3.4, 203.0.113.11"})

    assert first.json()["answer"]["refused"] is False
    assert second.json()["answer"]["refused"] is False


def test_trusted_proxy_hops_selects_configured_entry(monkeypatch) -> None:
    monkeypatch.setenv("TRUSTED_PROXY_HOPS", "2")
    request = type("Request", (), {"headers": {"x-forwarded-for": "1.2.3.4, 203.0.113.10, 10.0.0.2"}, "client": None})()

    assert app._identifier(request) == "203.0.113.10"


def test_runtime_error_is_generic_and_does_not_leak_secret(monkeypatch) -> None:
    def fake_agent(question: str, trace_callback=None) -> FinalAnswer:
        raise RuntimeError("provider failed with sk-test-secret")

    monkeypatch.setitem(app.RUNNERS, "agent", fake_agent)
    monkeypatch.setattr(app, "limiter", app.RateLimiter())
    response = TestClient(app.app).post("/api/ask", json={"question": "test", "mode": "agent"})

    body = response.text
    assert response.json()["answer"]["refusal_reason"] == "RUNTIME_ERROR"
    assert response.json()["answer"]["text"] == "Something went wrong, please try again."
    assert "sk-test-secret" not in body
