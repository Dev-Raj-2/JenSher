from . import registry
from ..build_memory import BuildMemory

_memory: BuildMemory | None = None


def _get_memory() -> BuildMemory:
    global _memory
    if _memory is None:
        _memory = BuildMemory()
        _memory.load()
    return _memory


@registry.register(
    name="search_memory",
    description="Search past build failures and patterns by keyword. Returns relevant past failures, known patterns, and resolutions. Use this to check if a failure has been seen before.",
    parameters_schema={
        "type": "object",
        "properties": {
            "query": {"type": "string", "description": "Search query (e.g., 'NX project not found', 'docker ECR', 'api-service timeout')"},
            "type_filter": {"type": "string", "enum": ["failures", "patterns", "resolutions"], "description": "Optionally filter by memory type"},
        },
        "required": ["query"],
    },
)
def search_memory(query: str, type_filter: str = None) -> list[dict]:
    memory = _get_memory()
    return memory.search(query, type_filter)


@registry.register(
    name="save_to_memory",
    description="Save a build failure analysis, pattern, or resolution to memory for future reference. Always save after analyzing a failure.",
    parameters_schema={
        "type": "object",
        "properties": {
            "key": {"type": "string", "description": "Unique key (e.g., 'my-pipeline_1234', 'pattern-nx-missing')"},
            "type_name": {"type": "string", "enum": ["failures", "patterns", "resolutions"], "description": "Memory type"},
            "content": {"type": "object", "description": "Content to save (summary, root_cause, category, etc.)"},
            "tags": {"type": "array", "items": {"type": "string"}, "description": "Tags for searchability"},
        },
        "required": ["key", "type_name", "content", "tags"],
    },
)
def save_to_memory(key: str, type_name: str, content: dict, tags: list[str]) -> str:
    memory = _get_memory()
    memory.save(key, type_name, content, tags)
    pattern = memory.detect_pattern(content)
    if pattern:
        return f"Saved. Pattern detected: '{pattern.get('description', '')}' (seen {pattern.get('occurrences', 0)} times)"
    return "Saved to memory."


@registry.register(
    name="get_failure_patterns",
    description="Get all known recurring failure patterns with their occurrence count and details. Use this when asked about trends or common issues.",
    parameters_schema={"type": "object", "properties": {}, "required": []},
)
def get_failure_patterns() -> list[dict]:
    memory = _get_memory()
    return memory.get_all_patterns()


@registry.register(
    name="get_recent_failures",
    description="Get the most recent failure analyses from memory. Use this to answer 'what failed recently?' questions.",
    parameters_schema={
        "type": "object",
        "properties": {
            "limit": {"type": "integer", "description": "Number of recent failures to return. Default 10."},
        },
        "required": [],
    },
)
def get_recent_failures(limit: int = 10) -> list[dict]:
    memory = _get_memory()
    return memory.get_recent_failures(limit)
