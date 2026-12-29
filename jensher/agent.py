import json
import subprocess
import sys

from rich.console import Console
from rich.panel import Panel
from rich.prompt import Prompt

from prompt_toolkit import prompt as pt_prompt
from prompt_toolkit.formatted_text import HTML
from prompt_toolkit.history import InMemoryHistory

from .config import ensure_cf_session, get_config, job_context_text
from .llm import create_llm_client
from .prompts import SYSTEM_PROMPT
from .tools import registry
from .tools import jenkins_tools, memory_tools, code_tools  # noqa: F401

console = Console()

MAX_ITERATIONS = 15


def _jensher_version() -> str:
    from .cli import get_version

    return get_version()


class Agent:
    def __init__(self):
        self.llm = create_llm_client()
        self.messages: list[dict] = []
        self.tool_config = registry.get_tool_config()
        self._input_history = InMemoryHistory()
        self._system_prompt = self._build_system_prompt()

    def _build_system_prompt(self) -> str:
        import os
        config = get_config()
        username = config.username
        display_name = os.environ.get("USER", "").split(".")[0].capitalize() or username
        user_context = (
            f"\n\n## Current user\n"
            f"- Display name: {display_name}\n"
            f"- Jenkins username: {username}\n"
            f"- When the user says 'my builds', 'I triggered', or 'my failures', "
            f"filter by Jenkins user '{username}'. Do NOT ask for their username.\n"
        )
        job_context = f"\n## Job name mapping\n{job_context_text(config)}\n"
        return SYSTEM_PROMPT + user_context + job_context

    def run(self, initial_message: str = None):
        import os
        import random
        from .build_memory import BuildMemory

        mem = BuildMemory()
        mem.load()
        failures_count = len(mem.failures)
        patterns_count = len(mem.patterns)

        user = os.environ.get("USER", "").split(".")[0].capitalize() or "there"

        greetings = [
            f"Hey {user}! Ready to hunt some build failures.",
            f"What's up {user} — let's see what Jenkins broke today.",
            f"Yo {user}! Builds behaving or do we have fires?",
            f"Hey {user}, your friendly build detective reporting for duty.",
            f"Sup {user} — I've got {failures_count} failures memorized. What's next?",
            f"Hey {user}! Another day, another broken build?",
            f"{user}! Let's figure out what went wrong this time.",
            f"Good to see you {user}. What are we debugging today?",
        ]

        console.print(Panel(
            f"[bold]JenSher — Jenkins Build Intelligence[/bold] [dim]v{_jensher_version()}[/dim]\n"
            f"[dim]Model: {self.llm.model_name} | Tools: {len(registry.tool_names)} | "
            f"Memory: {failures_count} failures, {patterns_count} patterns[/dim]",
            style="blue",
        ))

        if not initial_message:
            console.print()
            console.print(f"[bold green]{random.choice(greetings)}[/bold green]")
            console.print()
            console.print("[bold]I can help with:[/bold]")
            console.print("  [cyan]'why did build 1234 fail?'[/cyan]     — diagnose any build failure")
            console.print("  [cyan]'what failed this week?'[/cyan]        — recent failures + trends")
            console.print("  [cyan]'show patterns'[/cyan]                 — recurring issues + time wasted")
            console.print("  [cyan]'fix it'[/cyan]                        — scan code & propose a fix")
            console.print("  [cyan]'compare build 1230 and 1234'[/cyan]   — diff two builds")
            console.print()
            console.print("[dim]Type anything or 'exit' to quit.[/dim]")

        if initial_message:
            console.print(f"\n[bold yellow]you[/bold yellow] {initial_message}")
            console.print("[bold green]jcli[/bold green]", end="")
            self._process_turn(initial_message)

        while True:
            try:
                print()
                user_input = pt_prompt(
                    HTML("<b><ansiyellow>you:</ansiyellow></b> "),
                    history=self._input_history,
                )
                if user_input.strip().lower() in ("exit", "quit", "q"):
                    console.print("[dim]Goodbye.[/dim]")
                    break
                if not user_input.strip():
                    continue
                console.print("[bold green]jcli:[/bold green]", end="")
                self._process_turn(user_input)
            except (KeyboardInterrupt, EOFError):
                console.print("\n[dim]Goodbye.[/dim]")
                break

    def _process_turn(self, user_message: str):
        self.messages.append({
            "role": "user",
            "content": [{"text": user_message}],
        })

        for iteration in range(MAX_ITERATIONS):
            content_blocks = self._call_llm_streaming()
            if content_blocks is None:
                break

            self.messages.append({"role": "assistant", "content": content_blocks})

            has_tool_use = any("toolUse" in b for b in content_blocks)
            if not has_tool_use:
                break

            tool_results = self._execute_tools(content_blocks)
            self.messages.append({"role": "user", "content": tool_results})

    def _call_llm_streaming(self) -> list[dict] | None:
        try:
            stream = self.llm.converse_stream(
                system_prompt=self._system_prompt,
                messages=self.messages,
                tool_config=self.tool_config,
            )
        except Exception as e:
            error_msg = str(e)
            is_aws_auth_error = (
                "ExpiredToken" in error_msg or "credentials" in error_msg.lower() or "sso" in error_msg.lower()
            )
            if self.llm.provider == "bedrock" and is_aws_auth_error:
                if self._refresh_sso():
                    self.llm = create_llm_client()
                    try:
                        stream = self.llm.converse_stream(
                            system_prompt=self._system_prompt,
                            messages=self.messages,
                            tool_config=self.tool_config,
                        )
                    except Exception as retry_err:
                        console.print(f"[red]Still failing after SSO refresh: {str(retry_err)[:150]}[/red]")
                        return None
                else:
                    return None
            else:
                console.print(f"[red]{self.llm.provider} error: {error_msg[:200]}[/red]")
                return None

        content_blocks = []
        current_text = ""
        current_tool_use = None
        tool_input_buffer = ""
        first_text = True

        try:
            for event in stream:
                if "contentBlockStart" in event:
                    start = event["contentBlockStart"].get("start", {})
                    if "toolUse" in start:
                        if current_text:
                            content_blocks.append({"text": current_text})
                            current_text = ""
                        current_tool_use = {
                            "toolUseId": start["toolUse"]["toolUseId"],
                            "name": start["toolUse"]["name"],
                        }
                        tool_input_buffer = ""

                elif "contentBlockDelta" in event:
                    delta = event["contentBlockDelta"].get("delta", {})
                    if "text" in delta:
                        chunk = delta["text"]
                        current_text += chunk
                        if first_text and chunk.strip():
                            sys.stdout.write(" ")
                            first_text = False
                        sys.stdout.write(chunk)
                        sys.stdout.flush()
                    elif "toolUse" in delta:
                        tool_input_buffer += delta["toolUse"].get("input", "")

                elif "contentBlockStop" in event:
                    if current_tool_use:
                        try:
                            parsed_input = json.loads(tool_input_buffer) if tool_input_buffer else {}
                        except json.JSONDecodeError:
                            parsed_input = {}
                        current_tool_use["input"] = parsed_input
                        content_blocks.append({"toolUse": current_tool_use})
                        current_tool_use = None
                        tool_input_buffer = ""

                elif "messageStop" in event:
                    pass

        except Exception as e:
            console.print(f"\n[red]Stream error: {e}[/red]")

        if current_text:
            content_blocks.append({"text": current_text})
            if not first_text:
                sys.stdout.write("\n")
                sys.stdout.flush()

        return content_blocks

    def _execute_tools(self, content_blocks: list[dict]) -> list[dict]:
        results = []
        for block in content_blocks:
            if "toolUse" not in block:
                continue

            tool_use = block["toolUse"]
            tool_name = tool_use["name"]
            tool_id = tool_use["toolUseId"]
            tool_input = tool_use.get("input", {})

            self._print_tool_indicator(tool_name, tool_input)

            if tool_name == "propose_edit":
                result = self._handle_propose_edit(tool_input, tool_id)
            elif tool_name == "apply_edit":
                result = self._handle_apply_edit(tool_input, tool_id)
            else:
                output = self._execute_with_retry(tool_name, tool_input)
                result = {"toolResult": {"toolUseId": tool_id, "content": [{"text": output}]}}

            results.append(result)
        return results

    def _execute_with_retry(self, tool_name: str, tool_input: dict) -> str:
        output = registry.execute(tool_name, tool_input)
        if "<html" in output[:100].lower() and "cloudflare" in output[:500].lower():
            console.print("  [yellow]↻ Session expired, re-authenticating...[/yellow]")
            config = get_config()
            ensure_cf_session(config)
            import jensher.tools.jenkins_tools as jt
            jt._client = None
            output = registry.execute(tool_name, tool_input)
        return output

    def _refresh_sso(self) -> bool:
        profile = self.llm.aws_profile
        profile_arg = f" --profile {profile}" if profile else ""
        console.print("[yellow]AWS SSO session expired. Logging in...[/yellow]")
        try:
            cmd = ["aws", "sso", "login"]
            if profile:
                cmd.extend(["--profile", profile])
            result = subprocess.run(cmd, timeout=120)
            if result.returncode == 0:
                console.print("[green]✓ SSO login successful. Resuming...[/green]")
                return True
            else:
                console.print("[red]SSO login failed.[/red]")
                return False
        except subprocess.TimeoutExpired:
            console.print(f"[red]SSO login timed out (2 min). Try manually: aws sso login{profile_arg}[/red]")
            return False
        except FileNotFoundError:
            console.print(f"[red]'aws' CLI not found. Install it or run: aws sso login{profile_arg}[/red]")
            return False

    def _print_tool_indicator(self, tool_name: str, tool_input: dict):
        labels = {
            "get_build_info": lambda i: f"build #{i.get('build_number', '?')}",
            "get_build_log": lambda i: f"{i.get('job_name', '')} #{i.get('build_number', '')}",
            "get_recent_builds": lambda i: f"{i.get('job_name', 'default job')} (last {i.get('count', 10)})",
            "get_build_summary": lambda i: f"{i.get('job_name', 'default job')} (last {i.get('count', 20)})",
            "analyze_failure": lambda i: f"#{i.get('build_number', '?')}",
            "search_memory": lambda i: f"\"{i.get('query', '')[:30]}\"",
            "save_to_memory": lambda i: f"{i.get('key', '')}",
            "get_failure_patterns": lambda i: "all patterns",
            "get_recent_failures": lambda i: f"last {i.get('limit', 10)}",
            "search_code": lambda i: f"{i.get('repo', '')}:{i.get('pattern', '')[:20]}",
            "read_file": lambda i: f"{i.get('repo', '')}/{i.get('path', '')}",
            "git_status": lambda i: f"{i.get('repo', '')}",
            "git_checkout_branch": lambda i: f"{i.get('repo', '')} → {i.get('branch', '')}",
        }
        label_fn = labels.get(tool_name)
        detail = f" [dim]{label_fn(tool_input)}[/dim]" if label_fn else ""
        console.print(f"     [cyan]⚙ {tool_name}[/cyan]{detail}")

    def _handle_propose_edit(self, tool_input: dict, tool_id: str) -> dict:
        output = registry.execute("propose_edit", tool_input)

        if output.startswith("PROPOSAL:"):
            parts = output.split(":", 2)
            proposal_id = parts[1] if len(parts) > 1 else ""

            console.print(f"\n[yellow]━━━ Proposed edit: [bold]{tool_input.get('path', '')}[/bold] ━━━[/yellow]")
            console.print(f"[dim]{tool_input.get('explanation', '')}[/dim]\n")

            old_text = tool_input.get("old_text", "")
            new_text = tool_input.get("new_text", "")
            for line in old_text.split("\n"):
                console.print(f"[red]- {line}[/red]")
            for line in new_text.split("\n"):
                console.print(f"[green]+ {line}[/green]")
            console.print("[yellow]━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━[/yellow]")

            confirm = Prompt.ask("\n[bold]Apply this fix?[/bold]", choices=["y", "n"], default="n")
            if confirm == "y":
                apply_result = registry.execute("apply_edit", {"proposal_id": proposal_id})
                console.print(f"[green]✓ {apply_result}[/green]")

                commit = Prompt.ask("[bold]Commit this change?[/bold]", choices=["y", "n"], default="n")
                commit_msg = ""
                if commit == "y":
                    commit_msg = self._do_git_commit(tool_input)

                return {"toolResult": {"toolUseId": tool_id, "content": [{"text": f"Edit applied. {apply_result} {commit_msg}"}]}}
            else:
                console.print("[dim]Edit skipped.[/dim]")
                return {"toolResult": {"toolUseId": tool_id, "content": [{"text": "User declined the edit."}]}}

        return {"toolResult": {"toolUseId": tool_id, "content": [{"text": output}]}}

    def _handle_apply_edit(self, tool_input: dict, tool_id: str) -> dict:
        return {"toolResult": {"toolUseId": tool_id, "content": [{"text": "Edit was already handled during propose_edit."}]}}

    def _do_git_commit(self, tool_input: dict) -> str:
        import subprocess
        from .branch_resolver import get_repo_map, get_repos_dir

        repo = tool_input.get("repo", "")
        repos_dir = get_repos_dir()
        repo_path = None
        for param, name in get_repo_map().items():
            if name == repo:
                repo_path = repos_dir / name
                break
        if not repo_path:
            repo_path = repos_dir / repo

        if not repo_path or not repo_path.exists():
            return ""

        file_path = tool_input.get("path", "")
        msg = Prompt.ask("[bold]Commit message[/bold]", default=f"fix: {tool_input.get('explanation', 'build fix')}")

        try:
            subprocess.run(["git", "add", file_path], cwd=repo_path, capture_output=True, timeout=10)
            result = subprocess.run(
                ["git", "commit", "-m", msg], cwd=repo_path,
                capture_output=True, text=True, timeout=10
            )
            if result.returncode == 0:
                console.print(f"[green]✓ Committed: {msg}[/green]")
                push = Prompt.ask("[bold]Push to remote?[/bold]", choices=["y", "n"], default="n")
                if push == "y":
                    subprocess.run(["git", "push"], cwd=repo_path, capture_output=True, timeout=30)
                    console.print("[green]✓ Pushed.[/green]")
                    return "Committed and pushed."
                return "Committed (not pushed)."
            else:
                console.print(f"[yellow]Commit failed: {result.stderr[:100]}[/yellow]")
                return ""
        except Exception as e:
            console.print(f"[yellow]Commit error: {e}[/yellow]")
            return ""
