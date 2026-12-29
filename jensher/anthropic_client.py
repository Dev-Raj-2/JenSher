"""Anthropic API provider.

Exposes the same interface as BedrockClient (``converse_stream`` yielding
Bedrock Converse-style stream events, ``model_name``, ``aws_profile``) so the
agent loop works unchanged. Messages and tool definitions arrive in Converse
format and are translated to the Anthropic Messages API format here.
"""

import json
import os

from .config import DEFAULT_ANTHROPIC_MODEL, get_config

MAX_TOKENS = 64000
FALLBACK_BETA = "server-side-fallback-2026-07-01"


def _block_key(blocks: list[dict]) -> str:
    """Stable key for an assistant turn: its tool-use ids plus its concatenated text.

    Used to find the raw Anthropic content (incl. thinking blocks) for an
    assistant turn the agent stored in Converse format.
    """
    tool_ids = [b["toolUse"]["toolUseId"] for b in blocks if "toolUse" in b]
    text = "".join(b.get("text", "") for b in blocks if "text" in b).strip()
    return json.dumps([tool_ids, text])


def _raw_block_key(blocks: list[dict]) -> str:
    tool_ids = [b["id"] for b in blocks if b.get("type") == "tool_use"]
    text = "".join(b.get("text", "") for b in blocks if b.get("type") == "text").strip()
    return json.dumps([tool_ids, text])


def converse_tools_to_anthropic(tool_config: dict | None) -> list[dict]:
    tools = []
    for tool in (tool_config or {}).get("tools", []):
        spec = tool.get("toolSpec", {})
        tools.append({
            "name": spec["name"],
            "description": spec.get("description", ""),
            "input_schema": spec.get("inputSchema", {}).get("json", {"type": "object", "properties": {}}),
        })
    return tools


def converse_messages_to_anthropic(messages: list[dict], raw_turns: dict[str, list] | None = None) -> list[dict]:
    """Translate Converse-format messages into Anthropic Messages API format.

    ``raw_turns`` maps an assistant turn key to the exact content the API
    returned for it, so thinking blocks are replayed unchanged.
    """
    raw_turns = raw_turns or {}
    out = []
    for msg in messages:
        blocks = msg.get("content", [])
        if msg["role"] == "assistant":
            raw = raw_turns.get(_block_key(blocks))
            if raw is not None:
                out.append({"role": "assistant", "content": raw})
                continue
        content = []
        for b in blocks:
            if "text" in b:
                if b["text"]:
                    content.append({"type": "text", "text": b["text"]})
            elif "toolUse" in b:
                tu = b["toolUse"]
                content.append({
                    "type": "tool_use",
                    "id": tu["toolUseId"],
                    "name": tu["name"],
                    "input": tu.get("input", {}) or {},
                })
            elif "toolResult" in b:
                tr = b["toolResult"]
                result = {
                    "type": "tool_result",
                    "tool_use_id": tr["toolUseId"],
                    "content": [
                        {"type": "text", "text": c.get("text", "")}
                        for c in tr.get("content", []) if "text" in c
                    ] or [{"type": "text", "text": ""}],
                }
                if tr.get("status") == "error":
                    result["is_error"] = True
                content.append(result)
        if content:
            out.append({"role": msg["role"], "content": content})
    return out


def anthropic_event_to_converse(event) -> dict | None:
    """Translate one Anthropic stream event into a Converse stream event (or None)."""
    etype = getattr(event, "type", "")
    if etype == "content_block_start":
        block = event.content_block
        if block.type == "tool_use":
            return {"contentBlockStart": {"start": {"toolUse": {"toolUseId": block.id, "name": block.name}}}}
        return None
    if etype == "content_block_delta":
        delta = event.delta
        if delta.type == "text_delta":
            return {"contentBlockDelta": {"delta": {"text": delta.text}}}
        if delta.type == "input_json_delta":
            return {"contentBlockDelta": {"delta": {"toolUse": {"input": delta.partial_json}}}}
        return None
    if etype == "content_block_stop":
        return {"contentBlockStop": {}}
    if etype == "message_stop":
        return {"messageStop": {}}
    return None


class AnthropicClient:
    provider = "anthropic"

    def __init__(self, config=None):
        try:
            import anthropic
        except ImportError:
            raise SystemExit(
                "The 'anthropic' package is not installed.\n"
                "Install it with: pip install 'jensher[anthropic]'"
            )

        config = config or get_config()
        self.model_id = config.anthropic_model or DEFAULT_ANTHROPIC_MODEL
        self._fallback = bool(config.anthropic_refusal_fallback)
        api_key = os.environ.get("ANTHROPIC_API_KEY") or config.anthropic_api_key or None
        # With no key, the SDK falls back to its own credential resolution.
        self.client = anthropic.Anthropic(api_key=api_key) if api_key else anthropic.Anthropic()
        self._raw_turns: dict[str, list] = {}

    @property
    def aws_profile(self) -> str:
        return ""

    @property
    def model_name(self) -> str:
        return self.model_id

    def _request_kwargs(self, system_prompt: str, messages: list, tool_config: dict | None) -> dict:
        kwargs = {
            "model": self.model_id,
            "max_tokens": MAX_TOKENS,
            "system": system_prompt,
            "messages": converse_messages_to_anthropic(messages, self._raw_turns),
        }
        tools = converse_tools_to_anthropic(tool_config)
        if tools:
            kwargs["tools"] = tools
        return kwargs

    def converse_stream(self, system_prompt: str, messages: list, tool_config: dict = None):
        kwargs = self._request_kwargs(system_prompt, messages, tool_config)
        if self._fallback:
            # Server-side fallback: on a policy refusal the API re-runs the request
            # on a fallback model. Disable with "anthropic_refusal_fallback": false.
            manager = self.client.beta.messages.stream(
                betas=[FALLBACK_BETA], fallbacks="default", **kwargs
            )
        else:
            manager = self.client.messages.stream(**kwargs)
        # Enter now so connection/auth errors surface to the caller immediately.
        stream = manager.__enter__()
        return self._iterate(manager, stream)

    def _iterate(self, manager, stream):
        try:
            for event in stream:
                converted = anthropic_event_to_converse(event)
                if converted is None:
                    continue
                if "messageStop" in converted:
                    break
                yield converted
            final = stream.get_final_message()
            raw = [b.model_dump(exclude_none=True) for b in final.content]
            self._raw_turns[_raw_block_key(raw)] = raw
            if final.stop_reason == "refusal":
                yield {"contentBlockDelta": {"delta": {"text": "\n[The model declined to answer this request.]"}}}
            elif final.stop_reason == "max_tokens":
                yield {"contentBlockDelta": {"delta": {"text": "\n[Response truncated: max_tokens reached.]"}}}
            yield {"messageStop": {}}
        finally:
            manager.__exit__(None, None, None)
