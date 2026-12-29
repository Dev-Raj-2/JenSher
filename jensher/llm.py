"""LLM provider selection.

Both providers expose the same interface used by the agent loop:
``converse_stream(system_prompt, messages, tool_config)`` returning an iterable
of Bedrock Converse-style stream events, plus ``model_name``, ``aws_profile``
and ``provider``.
"""

from .config import get_config

PROVIDERS = ("anthropic", "bedrock")


def create_llm_client(config=None):
    config = config or get_config()
    provider = config.llm_provider
    if provider == "anthropic":
        from .anthropic_client import AnthropicClient
        return AnthropicClient(config)
    if provider == "bedrock":
        from .bedrock import BedrockClient
        return BedrockClient(config)
    raise SystemExit(f"Unknown LLM provider '{provider}'. Use one of: {', '.join(PROVIDERS)}.")
