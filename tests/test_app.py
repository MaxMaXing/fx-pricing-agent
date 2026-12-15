from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import app
from agent.schemas import FinalAnswer


def test_api_ask_uses_fake_agent_without_an_api_call(monkeypatch) -> None:
    calls: list[str] = []

    def fake_agent(question: str, trace_callback=None) -> FinalAnswer:
        calls.append(question)
        trace_callback({"steps": [{"tools": [{"name": "get_historical_price", "arguments": {"token": "BTC", "quote": "USD", "datetime_utc": "2026-11-03T14:00:00Z"}, "output": {"price": "1", "observed_at": "2026-11-03T14:00:00Z"}}]}], "latency_ms": 2})
        return FinalAnswer(value="123.45", currency="USD", observed_at="2026-11-03T14:00:00Z", source_tool="fake", refused=False, refusal_reason=None, text="fake")

    monkeypatch.setitem(app.RUNNERS, "agent", fake_agent)
    monkeypatch.setattr(app, "limiter", app.RateLimiter())
    response = TestClient(app.app).post("/api/ask", json={"question": "test", "mode": "agent"}, headers={"X-Session-ID": "test-session"})

    assert response.status_code == 200
    assert response.json()["answer"]["value"] == "123.45"
    assert response.json()["steps"]["understood"]["tool"] == "get_historical_price"
    assert response.json()["steps"]["checked"]["status"] == "passed"
    assert calls == ["test"]


def test_health_is_available_without_rate_limit(monkeypatch) -> None:
    monkeypatch.setattr(app, "limiter", app.RateLimiter(daily_limit=0))
    client = TestClient(app.app)
    for _ in range(3):
        response = client.get("/health")
        assert response.status_code == 200
        assert response.json() == {"status": "ok"}


def test_cors_allows_demo_and_localhost_but_denies_other_origins() -> None:
    client = TestClient(app.app)
    for origin in ("https://fx.maxmadata.com", "http://localhost", "http://localhost:5173"):
        response = client.options("/health", headers={"Origin": origin, "Access-Control-Request-Method": "GET"})
        assert response.headers.get("access-control-allow-origin") == origin
    denied = client.options("/health", headers={"Origin": "https://example.com", "Access-Control-Request-Method": "GET"})
    assert "access-control-allow-origin" not in denied.headers


def test_render_root_redirects_to_cloudflare(monkeypatch) -> None:
    monkeypatch.delenv("SERVE_UI", raising=False)
    response = TestClient(app.app).get("/", follow_redirects=False)
    assert response.status_code == 302
    assert response.headers["location"] == "https://fx.maxmadata.com"


def test_local_root_serves_ui(monkeypatch) -> None:
    monkeypatch.setenv("SERVE_UI", "true")
    response = TestClient(app.app).get("/")
    assert response.status_code == 200
    assert "FX Pricing Agent" in response.text


def test_api_ask_returns_steps_for_no_data_refusal(monkeypatch) -> None:
    def fake_agent(question: str, trace_callback=None) -> FinalAnswer:
        trace_callback({"steps": [{"tools": [{"name": "get_historical_price", "arguments": {"token": "BTC", "quote": "USD", "datetime_utc": "2026-11-08T11:00:00Z"}, "output": {"error": "NO_DATA_WITHIN_TOLERANCE", "requested_at": "2026-11-08T11:00:00Z"}}]}]})
        return FinalAnswer(value=None, currency=None, observed_at="", source_tool="", refused=True, refusal_reason="NO_DATA_WITHIN_TOLERANCE", text="ignored")

    monkeypatch.setitem(app.RUNNERS, "agent", fake_agent)
    monkeypatch.setattr(app, "limiter", app.RateLimiter())
    body = TestClient(app.app).post("/api/ask", json={"question": "missing", "mode": "agent"}).json()

    assert body["answer"]["text"].startswith("There is no BTC price")
    assert body["steps"]["calculated"]["error_code"] == "NO_DATA_WITHIN_TOLERANCE"
    assert body["steps"]["checked"]["status"] == "skipped"


def test_api_ask_returns_steps_for_prediction_refusal(monkeypatch) -> None:
    def fake_agent(question: str, trace_callback=None) -> FinalAnswer:
        trace_callback({"steps": []})
        return FinalAnswer(value=None, currency=None, observed_at="", source_tool="", refused=True, refusal_reason="some prediction text", text="ignored")

    monkeypatch.setitem(app.RUNNERS, "agent", fake_agent)
    monkeypatch.setattr(app, "limiter", app.RateLimiter())
    body = TestClient(app.app).post("/api/ask", json={"question": "predict", "mode": "agent"}).json()

    assert body["answer"]["refusal_reason"] == "PREDICTION_NOT_SUPPORTED"
    assert body["steps"]["understood"]["sentence"] == "Not a historical price question"


def test_steps_use_last_successful_tool_call(monkeypatch) -> None:
    def fake_agent(question: str, trace_callback=None) -> FinalAnswer:
        trace_callback({"steps": [{"tools": [
            {"name": "get_historical_price", "arguments": {"token": "BTC", "quote": "EUR", "datetime_utc": "2026-11-03T14:00:00Z"}, "output": {"error": "UNKNOWN_CURRENCY"}},
            {"name": "convert", "arguments": {"amount": "10000", "from_ccy": "EUR", "to_ccy": "BTC", "datetime_utc": "2026-11-03T14:00:00Z"}, "output": {"path": ["EUR/USD", "USD/BTC"], "observed_at": "2026-11-03T14:00:00Z"}},
        ]}]})
        return FinalAnswer(value="0.15699182", currency="BTC", observed_at="2026-11-03T14:00:00Z", source_tool="convert", refused=False, refusal_reason=None, text="")

    monkeypatch.setitem(app.RUNNERS, "agent", fake_agent)
    monkeypatch.setattr(app, "limiter", app.RateLimiter())
    body = TestClient(app.app).post("/api/ask", json={"question": "convert", "mode": "agent"}).json()

    assert body["steps"]["calculated"]["ok"] is True
    assert body["steps"]["calculated"]["path"] == "EUR/USD → USD/BTC"
    assert body["steps"]["understood"]["sentence"].startswith("Convert 10000 EUR → BTC")


def test_remaining_today_is_for_this_identifier(monkeypatch) -> None:
    def fake_agent(question: str, trace_callback=None) -> FinalAnswer:
        return FinalAnswer(value="1", currency="USD", observed_at="", source_tool="fake", refused=False, refusal_reason=None, text="")

    monkeypatch.setitem(app.RUNNERS, "agent", fake_agent)
    monkeypatch.setattr(app, "limiter", app.RateLimiter(identifier_limit=3))
    client = TestClient(app.app)
    headers = {"X-Forwarded-For": "203.0.113.77"}

    first = client.post("/api/ask", json={"question": "one", "mode": "agent"}, headers=headers).json()
    second = client.post("/api/ask", json={"question": "two", "mode": "agent"}, headers=headers).json()

    assert first["remaining_today"] == 2
    assert second["remaining_today"] == 1


@pytest.mark.parametrize("code", ["NO_DATA_WITHIN_TOLERANCE", "NO_ALIGNED_DATA", "UNKNOWN_TOKEN", "UNKNOWN_CURRENCY", "FUTURE_DATETIME", "INVALID_DATETIME", "PREDICTION_NOT_SUPPORTED", "REQUEST_REFUSED", "RATE_LIMITED", "RUNTIME_ERROR"])
def test_message_table_covers_error_codes(code: str) -> None:
    assert app._code_owned_text(code, {"arguments": {"token": "BTC", "datetime_utc": "2026-11-08T11:00:00Z"}, "output": {}})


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
    assert response.json()["answer"]["refusal_reason"] == "RATE_LIMITED"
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


def test_cloudflare_client_ip_wins_over_xff_and_true_client_ip(monkeypatch) -> None:
    request = SimpleNamespace(headers={"cf-connecting-ip": "203.0.113.1", "true-client-ip": "203.0.113.2", "x-forwarded-for": "1.2.3.4, 203.0.113.3"}, client=SimpleNamespace(host="203.0.113.4"))

    assert app._identifier(request) == "203.0.113.1"


def test_client_ip_fallbacks_work_in_order(monkeypatch) -> None:
    true_request = SimpleNamespace(headers={"true-client-ip": "203.0.113.2", "x-forwarded-for": "1.2.3.4, 203.0.113.3"}, client=SimpleNamespace(host="203.0.113.4"))
    xff_request = SimpleNamespace(headers={"x-forwarded-for": "1.2.3.4, 203.0.113.3"}, client=SimpleNamespace(host="203.0.113.4"))
    local_request = SimpleNamespace(headers={}, client=SimpleNamespace(host="203.0.113.4"))

    assert app._identifier(true_request) == "203.0.113.2"
    assert app._identifier(xff_request) == "203.0.113.3"
    assert app._identifier(local_request) == "203.0.113.4"

    monkeypatch.setenv("CLIENT_IP_HEADER", "x-real-ip")
    custom_request = SimpleNamespace(headers={"x-real-ip": "203.0.113.5", "cf-connecting-ip": "203.0.113.1"}, client=SimpleNamespace(host="203.0.113.4"))
    assert app._identifier(custom_request) == "203.0.113.5"


def test_runtime_error_is_generic_and_does_not_leak_secret(monkeypatch) -> None:
    def fake_agent(question: str, trace_callback=None) -> FinalAnswer:
        raise RuntimeError("provider failed with sk-test-secret")

    monkeypatch.setitem(app.RUNNERS, "agent", fake_agent)
    monkeypatch.setattr(app, "limiter", app.RateLimiter())
    response = TestClient(app.app).post("/api/ask", json={"question": "test", "mode": "agent"})

    body = response.text
    assert response.json()["answer"]["refusal_reason"] == "RUNTIME_ERROR"
    assert response.json()["answer"]["text"] == "Something went wrong. Please try again."
    assert "sk-test-secret" not in body


def test_question_text_is_returned_as_plain_json_text(monkeypatch) -> None:
    malicious = "<img src=x onerror=alert(1)>"

    def fake_agent(question: str, trace_callback=None) -> FinalAnswer:
        trace_callback({"steps": [{"tools": [{"name": "get_historical_price", "arguments": {"token": malicious, "quote": "USD", "datetime_utc": "2026-11-03T14:00:00Z"}, "output": {"error": "UNKNOWN_TOKEN"}}]}]})
        return FinalAnswer(value=None, currency=None, observed_at="", source_tool="", refused=True, refusal_reason="UNKNOWN_TOKEN", text="ignored")

    monkeypatch.setitem(app.RUNNERS, "agent", fake_agent)
    monkeypatch.setattr(app, "limiter", app.RateLimiter())
    body = TestClient(app.app).post("/api/ask", json={"question": malicious, "mode": "agent"}).json()

    assert malicious in body["answer"]["text"]
    assert "&lt;img" not in body["answer"]["text"]
