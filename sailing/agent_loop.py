"""A small, hand-written agent loop on the Claude Messages API.

The loop:
  1. Send the conversation (plus the tool definitions) to the model.
  2. If the model asks for tools, run them and send the results back.
  3. Repeat until the model answers without asking for a tool.

Guardrails: the model only gets the tools passed in, a tool that fails
returns an error result instead of crashing the loop, and there's a hard
cap on tool calls. Every call is recorded in `trace` so you can see what
the agent did.

Optional: pass thinking={"type": "adaptive", "display": "summarized"} to get a
readable summary of the model's reasoning for each call in `thinking`.
(The raw chain of thought is never returned; this is a summary.)
"""
import json
from dataclasses import dataclass, field
from typing import Any, Callable


@dataclass
class Tool:
    name: str
    description: str
    input_schema: dict
    fn: Callable[..., Any]

    def definition(self):
        # strict: the model's arguments always match the schema exactly.
        return {"name": self.name, "description": self.description,
                "input_schema": self.input_schema, "strict": True}


@dataclass
class AgentResult:
    text: str
    trace: list = field(default_factory=list)
    model_calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    thinking: list = field(default_factory=list)  # [{"call": 1, "text": "..."}], only if requested


class AgentError(Exception):
    pass


def run_agent(client, *, model, system, prompt, tools, max_tool_calls=6, max_tokens=16000, effort="medium",
              output_schema=None, thinking=None):
    """Run the loop. With output_schema, the final answer is guaranteed to be JSON matching it.

    thinking=None sends no thinking setting (the model's default), exactly as before.
    """
    by_name = {t.name: t for t in tools}
    output_config = {"effort": effort}
    if output_schema is not None:
        output_config["format"] = {"type": "json_schema", "schema": output_schema}
    extra = {"thinking": thinking} if thinking is not None else {}
    messages = [{"role": "user", "content": prompt}]
    result = AgentResult(text="")
    budget_spent = False

    # Each round is one model call. Tool calls are capped, so this always ends.
    for _ in range(max_tool_calls + 2):
        response = client.messages.create(
            model=model,
            max_tokens=max_tokens,
            system=system,
            tools=[t.definition() for t in tools],
            output_config=output_config,
            messages=messages,
            **extra,
        )
        result.model_calls += 1
        result.input_tokens += response.usage.input_tokens
        result.output_tokens += response.usage.output_tokens

        # Thinking summaries, when display is "summarized" (empty text otherwise).
        summary = "\n".join(b.thinking for b in response.content if b.type == "thinking" and b.thinking)
        if summary:
            result.thinking.append({"call": result.model_calls, "text": summary})

        if response.stop_reason == "refusal":
            raise AgentError("the model declined this request")
        if response.stop_reason == "max_tokens":
            raise AgentError("the answer was cut off at max_tokens")

        tool_uses = [b for b in response.content if b.type == "tool_use"]
        if not tool_uses:
            result.text = "".join(b.text for b in response.content if b.type == "text").strip()
            return result
        if budget_spent:
            raise AgentError("the model kept calling tools after its tool budget ran out")

        # Keep the assistant turn exactly as returned (thinking blocks included).
        messages.append({"role": "assistant", "content": response.content})

        tool_results = []
        for use in tool_uses:
            if len(result.trace) >= max_tool_calls:
                budget_spent = True
                tool_results.append(_error(use.id, "Tool budget used up. Write your final answer now."))
                continue
            tool = by_name.get(use.name)
            entry = {"tool": use.name, "input": use.input}
            try:
                if tool is None:
                    raise ValueError(f"unknown tool {use.name}")
                output = tool.fn(**use.input)
                tool_results.append({"type": "tool_result", "tool_use_id": use.id,
                                     "content": json.dumps(output, default=str)})
                entry["ok"] = True
            except Exception as e:  # report the problem to the model, don't crash the loop
                tool_results.append(_error(use.id, f"Error: {e}"))
                entry.update(ok=False, error=str(e))
            result.trace.append(entry)

        # All results for this turn go back together, in one user message.
        messages.append({"role": "user", "content": tool_results})

    raise AgentError("the agent did not finish")


def _error(tool_use_id, message):
    return {"type": "tool_result", "tool_use_id": tool_use_id, "content": message, "is_error": True}
