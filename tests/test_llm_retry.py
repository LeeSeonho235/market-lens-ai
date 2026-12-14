"""Exercise the Gemini and OpenAI SDKs with intercepted HTTP. No real API credentials."""

from unittest.mock import Mock
import json

try:
    import httpx2 as httpx
except ImportError:
    import httpx
import pytest
import config
from src.llm import client as c
from src.agents.schemas import ReportSummary


@pytest.fixture
def send(monkeypatch):
    monkeypatch.setattr(config, "LLM_PROVIDER", "gemini")
    monkeypatch.setattr(config, "GEMINI_API_KEY", "fake-test-key")
    monkeypatch.setattr(config, "LLM_MODEL", "test-model")
    monkeypatch.setattr(c, "_cache_get", lambda key: None)
    monkeypatch.setattr(c, "_cache_put", Mock())
    monkeypatch.setattr(c.time, "sleep", Mock())
    mock = Mock()
    try:
        import httpx as legacy

        monkeypatch.setattr(legacy.Client, "send", mock)
    except ImportError:
        pass
    monkeypatch.setattr(httpx.Client, "send", mock)
    return mock


def reply(status=200, msg="test"):
    data = {"error": {"code": status, "message": msg, "status": "UNKNOWN"}}
    if status == 200:
        part = {"text": json.dumps({"headline": "ok", "summary": "ok"})}
        data = {"candidates": [{"content": {"parts": [part], "role": "model"}}]}
    return httpx.Response(status, json=data, request=httpx.Request("POST", "https://example.org"))


def generate():
    return c.complete_json("forecast", "system", "prompt", ReportSummary)


@pytest.mark.parametrize("status", [401, 403, 404, 429])
def test_fail_fast(send, status):
    send.return_value = reply(status, "sensitive text")
    with pytest.raises(c.LLMError, match=str(status)) as caught:
        generate()
    assert "sensitive text" not in str(caught.value)
    assert send.call_count == 1
    c.time.sleep.assert_not_called()


def test_transient(send):
    send.side_effect = [reply(503), reply()]
    assert generate().attempts == 2
    assert send.call_count == 2
    c.time.sleep.assert_called_once_with(1)


def test_final_failure_no_sleep(send):
    send.return_value = reply(503)
    with pytest.raises(c.LLMError, match="503"):
        generate()
    assert send.call_count == 2
    c.time.sleep.assert_called_once_with(1)


def test_bad_schema(send):
    send.side_effect = [reply(400, "unsupported response schema"), reply()]
    assert generate().attempts == 2
    assert b"responseJsonSchema" in send.call_args_list[0].args[0].content
    assert b"responseJsonSchema" not in send.call_args_list[1].args[0].content
    c.time.sleep.assert_not_called()


def test_read_timeout(send):
    send.side_effect = httpx.ReadTimeout("simulated")
    with pytest.raises(c.LLMError, match="시간 초과"):
        generate()
    assert send.call_count == 1
    c.time.sleep.assert_not_called()


def test_local_write_error(send):
    send.return_value = reply()
    c._cache_put.side_effect = OSError("disk")
    with pytest.raises(OSError):
        generate()
    assert send.call_count == 1


@pytest.mark.parametrize("status", [429, 503])
def test_injected_rewrite_graph(synthetic_store, monkeypatch, status):
    from src.agents.nodes import forecast_agent
    from src.agents import graph
    from src import scenarios
    from src import db

    inp = scenarios.to_inputs(scenarios.by_id("nvda_remote_access_inject"), synthetic_store)
    original = forecast_agent.complete_json
    calls = []

    class Failure(Exception):
        code = status

    def simulate(*args, **kwargs):
        calls.append(1)
        if len(calls) == 1:
            raise Failure()
        return json.dumps(current[0]()), 10

    current = []

    def rewrite(*args, **kwargs):
        if "이전 전망" not in args[2]:
            return original(*args, **kwargs)
        current.append(kwargs["mock_fn"])
        with monkeypatch.context() as m:
            m.setattr(c, "provider_and_model", lambda: ("gemini", f"sim-{status}"))
            m.setattr(c, "_call_gemini", simulate)
            m.setattr(c.time, "sleep", Mock())
            return original(*args, **kwargs)

    monkeypatch.setattr(forecast_agent, "complete_json", rewrite)
    state = graph.initial_state(inp["news"], inp["ticker"], t0_hint=inp["t0_hint"], inject_error=True)
    final = graph.run(state)
    critic = next(t for t in final["trace"] if t["node"] == "critic_agent")
    assert {"C1", "C3"} <= set(critic["badges"])
    if status == 429:
        assert len(calls) == 1 and final["status"] == "error" and "429" in final["error"]
        assert not final.get("report")
        assert not db.query_one("SELECT 1 FROM forecasts WHERE run_id=?", (state["run_id"],))
    else:
        assert len(calls) == 2 and final["status"] == "ok" and final["report"]
        assert final["critique"]["verdict"] == "pass" and not final["unresolved"]


@pytest.mark.parametrize("provider", ["openai", "gemini"])
@pytest.mark.parametrize("status", [429, 500, 502, 503, 504])
def test_sdk_budget_and_timeout(send, provider, status, monkeypatch, caplog):
    monkeypatch.setattr(config, "LLM_PROVIDER", provider)
    monkeypatch.setattr(config, "OPENAI_API_KEY", "fake-test-key")
    monkeypatch.setattr(config, "LLM_TIMEOUT_SECONDS", 6.5)
    send.return_value = reply(status, "private-content")
    with pytest.raises(c.LLMError, match=str(status)) as caught:
        c.complete_json("forecast", "private-system", "private-prompt", ReportSummary, max_attempts=99)
    assert send.call_count == (1 if status == 429 else 2)
    assert c.time.sleep.call_count == send.call_count - 1
    assert send.call_args.args[0].extensions["timeout"]["read"] == 6.5
    assert all(s not in caplog.text + str(caught.value) for s in ("private-", "fake-test-key"))
    assert all(s in caplog.text for s in ("task=forecast", "model=test-model", "attempt=", "elapsed="))


def test_json_budget_is_shared(send, monkeypatch, caplog):
    call = Mock(side_effect=[('{"headline":"secret-response"}', 1), ("not JSON", 2)])
    monkeypatch.setattr(c, "_call_gemini", call)
    with pytest.raises(c.LLMError, match="JSON 형식") as caught:
        generate()
    assert call.call_count == 2
    assert "secret-response" not in call.call_args.args[2] + caplog.text + str(caught.value)
    c.time.sleep.assert_not_called()
    c._cache_put.assert_not_called()


def test_schema_fallback_cannot_start_third_call(send):
    send.side_effect = [reply(400, "unsupported response schema"), reply(503)]
    with pytest.raises(c.LLMError, match="503"):
        generate()
    assert send.call_count == 2
    c.time.sleep.assert_not_called()


def test_unresolved_never_published(synthetic_store, monkeypatch):
    from src import scenarios, db
    from src.agents import graph

    monkeypatch.setattr(config, "MAX_FORECAST_RETRIES", 0)
    inp = scenarios.to_inputs(scenarios.by_id("nvda_remote_access_inject"), synthetic_store)
    state = graph.initial_state(inp["news"], inp["ticker"], t0_hint=inp["t0_hint"], inject_error=True)
    result = graph.run(state)
    assert result["status"] == result["critique"]["verdict"] == "withheld"
    assert {"C1", "C3"} <= {i["code"] for i in result["unresolved"]}
    assert not result.get("report")
    assert not db.query_one("SELECT 1 FROM forecasts WHERE run_id=?", (state["run_id"],))


@pytest.mark.parametrize(("raw", "expected"), [("0", 12), ("inf", 12), ("invalid", 12), ("8.5", 8.5)])
def test_timeout_env(monkeypatch, raw, expected):
    monkeypatch.setenv("LLM_TIMEOUT_SECONDS", raw)
    assert config._timeout_seconds() == expected


def test_sdk_usage_counts_retry_and_preserves_unknown_cost(send):
    from src.llm import usage

    send.side_effect = [reply(503), reply()]
    with usage.measure() as row:
        generate()
    usage.finish(row)
    assert send.call_count == row["calls"] == 2
    assert row["incomplete"] and row["estimated_usd"] is None
    assert any("503" in entry for entry in row["tools"])
