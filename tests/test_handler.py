"""The Lambda handler, offline: run() and Secrets Manager are faked."""
import sys
from types import SimpleNamespace as NS

import pytest

import sailing.handler as handler_module
from sailing.agent_loop import AgentResult


@pytest.fixture
def fake_run(monkeypatch):
    calls = []

    def run(as_of, client):
        calls.append({"as_of": as_of, "client": client})
        result = AgentResult(text="{}", trace=[{"tool": "get_weekend_dates", "input": {}, "ok": True}],
                             model_calls=3, input_tokens=9000, output_tokens=1200)
        return {"weekend": "not a good weekend"}, result, []

    monkeypatch.setattr(handler_module, "run", run)
    monkeypatch.setattr(handler_module, "get_client", lambda: "client")
    return calls


def test_returns_answer_check_and_trace(fake_run):
    out = handler_module.handler({"as_of": "2026-12-03"}, None)
    assert out["as_of"] == "2026-12-03"
    assert out["answer"] == {"weekend": "not a good weekend"}
    assert out["check"] == {"passed": True, "problems": []}
    assert out["model_calls"] == 3 and out["tokens"] == {"input": 9000, "output": 1200}
    assert fake_run[0] == {"as_of": "2026-12-03", "client": "client"}


def test_as_of_defaults_to_today_in_seattle(fake_run, monkeypatch):
    monkeypatch.setattr(handler_module, "today_in_seattle", lambda: "2026-12-03")
    assert handler_module.handler({}, None)["as_of"] == "2026-12-03"
    assert handler_module.handler(None, None)["as_of"] == "2026-12-03"


def test_clears_the_forecast_cache_each_run(fake_run, monkeypatch):
    cleared = []
    monkeypatch.setattr(handler_module.forecast._download, "cache_clear", lambda: cleared.append(True))
    handler_module.handler({"as_of": "2026-12-03"}, None)
    handler_module.handler({"as_of": "2026-12-03"}, None)
    assert len(cleared) == 2


def test_secret_is_read_once_per_container(monkeypatch):
    reads = []
    fake_boto3 = NS(client=lambda service: NS(
        get_secret_value=lambda SecretId: reads.append(SecretId) or {"SecretString": "test-key"}))
    monkeypatch.setitem(sys.modules, "boto3", fake_boto3)
    monkeypatch.setenv("ANTHROPIC_SECRET_ID", "sailing/anthropic-api-key")
    monkeypatch.setattr(handler_module, "_client", None)

    first, second = handler_module.get_client(), handler_module.get_client()
    assert first is second                          # reused while warm
    assert reads == ["sailing/anthropic-api-key"]   # Secrets Manager called once
