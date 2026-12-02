"""The agent loop with a fake client: no LLM, no network.

FakeClient replays scripted responses, one per model call, and remembers what it
was sent. That lets us test the loop's mechanics without paying for a model.
"""
from types import SimpleNamespace as NS

import pytest

from sailing.agent_loop import AgentError, Tool, run_agent


def block(type, **fields):
    return NS(type=type, **fields)


def response(*content, stop_reason="end_turn"):
    return NS(content=list(content), stop_reason=stop_reason,
              usage=NS(input_tokens=100, output_tokens=10))


class FakeClient:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []                    # every request the loop sent
        self.messages = self               # so the loop can call client.messages.create

    def create(self, **request):
        self.calls.append(request)
        return self.responses.pop(0)


ECHO = Tool("echo", "returns its input", {"type": "object"}, lambda text: {"echo": text})


def run(client, **kwargs):
    return run_agent(client, model="test", system="s", prompt="p", tools=[ECHO], **kwargs)


def test_tool_call_then_answer():
    client = FakeClient([
        response(block("tool_use", id="t1", name="echo", input={"text": "hi"}), stop_reason="tool_use"),
        response(block("text", text="done")),
    ])
    result = run(client)
    assert result.text == "done"
    assert result.model_calls == 2
    assert result.trace == [{"tool": "echo", "input": {"text": "hi"}, "ok": True}]
    # The second call carried the tool result back to the model (the "observe" step).
    last = client.calls[1]["messages"][-1]
    assert last["role"] == "user" and last["content"][0]["type"] == "tool_result"


def test_no_thinking_setting_by_default():
    client = FakeClient([response(block("text", text="done"))])
    run(client)
    assert "thinking" not in client.calls[0]  # same request as before the change


def test_thinking_summaries_are_recorded():
    client = FakeClient([
        response(block("thinking", thinking="I need the dates first.", signature="x"),
                 block("tool_use", id="t1", name="echo", input={"text": "hi"}), stop_reason="tool_use"),
        response(block("thinking", thinking="", signature="y"),   # empty: nothing recorded
                 block("text", text="done")),
    ])
    result = run(client, thinking={"type": "adaptive", "display": "summarized"})
    assert client.calls[0]["thinking"] == {"type": "adaptive", "display": "summarized"}
    assert result.thinking == [{"call": 1, "text": "I need the dates first."}]


def test_a_failing_tool_is_reported_not_raised():
    broken = Tool("echo", "fails", {"type": "object"}, lambda text: 1 / 0)
    client = FakeClient([
        response(block("tool_use", id="t1", name="echo", input={"text": "hi"}), stop_reason="tool_use"),
        response(block("text", text="sorry")),
    ])
    result = run_agent(client, model="test", system="s", prompt="p", tools=[broken])
    assert result.trace[0]["ok"] is False
    assert client.calls[1]["messages"][-1]["content"][0]["is_error"] is True


def test_refusal_raises():
    client = FakeClient([response(block("text", text=""), stop_reason="refusal")])
    with pytest.raises(AgentError, match="declined"):
        run(client)
