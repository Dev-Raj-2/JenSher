from typing import Callable


class ToolRegistry:
    def __init__(self):
        self._tools: dict[str, dict] = {}

    def register(self, name: str, description: str, parameters_schema: dict):
        def decorator(func: Callable):
            self._tools[name] = {
                "name": name,
                "description": description,
                "parameters_schema": parameters_schema,
                "function": func,
            }
            return func
        return decorator

    def execute(self, tool_name: str, tool_input: dict) -> str:
        tool = self._tools.get(tool_name)
        if not tool:
            return f"Error: Unknown tool '{tool_name}'"
        try:
            result = tool["function"](**tool_input)
            if isinstance(result, str):
                return result
            import json
            return json.dumps(result, indent=2, default=str)
        except Exception as e:
            return f"Error executing {tool_name}: {e}"

    def get_tool_config(self) -> dict:
        tools = []
        for name, tool in self._tools.items():
            tools.append({
                "toolSpec": {
                    "name": name,
                    "description": tool["description"],
                    "inputSchema": {"json": tool["parameters_schema"]},
                }
            })
        return {"tools": tools}

    @property
    def tool_names(self) -> list[str]:
        return list(self._tools.keys())


registry = ToolRegistry()
