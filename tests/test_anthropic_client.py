from types import SimpleNamespace

from jensher.anthropic_client import (
    _block_key,
    _raw_block_key,
    anthropic_event_to_converse,
    converse_messages_to_anthropic,
    converse_tools_to_anthropic,
)


def test_tool_config_translation():
    tool_config = {"tools": [{"toolSpec": {
        "name": "get_build_info",
        "description": "Get build info",
        "inputSchema": {"json": {"type": "object", "properties": {"build_number": {"type": "integer"}}}},
    }}]}
    assert converse_tools_to_anthropic(tool_config) == [{
        "name": "get_build_info",
        "description": "Get build info",
        "input_schema": {"type": "object", "properties": {"build_number": {"type": "integer"}}},
    }]
    assert converse_tools_to_anthropic(None) == []


def test_message_translation():
    messages = [
        {"role": "user", "content": [{"text": "why did build 1234 fail?"}]},
        {"role": "assistant", "content": [
            {"text": "Let me check."},
            {"toolUse": {"toolUseId": "tu_1", "name": "analyze_failure", "input": {"build_number": 1234}}},
        ]},
        {"role": "user", "content": [{"toolResult": {"toolUseId": "tu_1", "content": [{"text": "{}"}]}}]},
        {"role": "assistant", "content": []},
    ]
    out = converse_messages_to_anthropic(messages)
    assert out == [
        {"role": "user", "content": [{"type": "text", "text": "why did build 1234 fail?"}]},
        {"role": "assistant", "content": [
            {"type": "text", "text": "Let me check."},
            {"type": "tool_use", "id": "tu_1", "name": "analyze_failure", "input": {"build_number": 1234}},
        ]},
        {"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": "tu_1", "content": [{"type": "text", "text": "{}"}]},
        ]},
    ]


def test_raw_assistant_content_is_replayed():
    converse_blocks = [
        {"text": "Let me check."},
        {"toolUse": {"toolUseId": "tu_1", "name": "analyze_failure", "input": {}}},
    ]
    raw = [
        {"type": "thinking", "thinking": "", "signature": "sig"},
        {"type": "text", "text": "Let me check."},
        {"type": "tool_use", "id": "tu_1", "name": "analyze_failure", "input": {}},
    ]
    assert _block_key(converse_blocks) == _raw_block_key(raw)
    out = converse_messages_to_anthropic(
        [{"role": "assistant", "content": converse_blocks}], {_raw_block_key(raw): raw}
    )
    assert out == [{"role": "assistant", "content": raw}]


def test_stream_event_translation():
    start = SimpleNamespace(type="content_block_start", content_block=SimpleNamespace(type="tool_use", id="tu_1", name="x"))
    assert anthropic_event_to_converse(start) == {
        "contentBlockStart": {"start": {"toolUse": {"toolUseId": "tu_1", "name": "x"}}}
    }
    text = SimpleNamespace(type="content_block_delta", delta=SimpleNamespace(type="text_delta", text="hi"))
    assert anthropic_event_to_converse(text) == {"contentBlockDelta": {"delta": {"text": "hi"}}}
    js = SimpleNamespace(type="content_block_delta", delta=SimpleNamespace(type="input_json_delta", partial_json='{"a"'))
    assert anthropic_event_to_converse(js) == {"contentBlockDelta": {"delta": {"toolUse": {"input": '{"a"'}}}}
    thinking = SimpleNamespace(type="content_block_delta", delta=SimpleNamespace(type="thinking_delta", thinking="..."))
    assert anthropic_event_to_converse(thinking) is None
    assert anthropic_event_to_converse(SimpleNamespace(type="content_block_stop")) == {"contentBlockStop": {}}
