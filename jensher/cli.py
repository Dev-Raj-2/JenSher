"""JenSher (Jenkins Sherlock) — entry point."""

import sys
from pathlib import Path

from rich.console import Console

from .config import DEFAULT_ANTHROPIC_MODEL, JenkinsConfig, get_config, save_config

console = Console()


def get_version() -> str:
    try:
        from importlib.metadata import version

        return version("jensher")
    except Exception:
        return "dev"


def main():
    args = sys.argv[1:]

    if not args:
        _start_agent()
        return

    command = args[0]
    if command in ("-h", "--help"):
        _cmd_help()
        return
    if command in ("-V", "--version"):
        print(f"jcli {get_version()}")
        return
    job = _default_job_phrase()

    if command == "configure":
        _cmd_configure()
    elif command == "why":
        build_num = args[1] if len(args) > 1 else None
        if not build_num:
            console.print("[red]Usage: jcli why <build_number> \\[job_name][/red]")
            return
        if len(args) > 2:
            job = f"the job '{' '.join(args[2:])}'"
        _start_agent(f"Analyze build #{build_num} of {job} and explain why it failed. Drill into sub-jobs if needed. Check memory for past occurrences. After explaining, offer to fix the code if possible.")
    elif command == "history":
        _start_agent(f"Show me recent build failures from memory. If memory is empty, fetch the last 10 builds of {job} from Jenkins and analyze any failures.")
    elif command == "patterns":
        _start_agent("Show all known recurring failure patterns with their occurrence count, time wasted estimate, and suggested systemic fixes.")
    elif command == "summary":
        _start_agent(f"Give me a build health summary. Use get_build_summary to get recent stats for {job}, then show failure patterns from memory with time wasted. Be concise — this is a quick status check.")
    elif command == "diff":
        if len(args) >= 3:
            _start_agent(f"Compare builds #{args[1]} and #{args[2]} of {job}. Show what parameters changed and explain what likely caused any difference in outcome.")
        else:
            console.print("[red]Usage: jcli diff <build_a> <build_b>[/red]")
    elif command == "jobs":
        _start_agent("List all Jenkins jobs with their current status.")
    elif command == "tool":
        _cmd_tool(args[1:])
    elif command == "help":
        _cmd_help()
    else:
        _start_agent(f"{' '.join(args)}")


def _cmd_tool(tool_args):
    """Headless tool runner — executes a single JenSher tool and prints its raw
    result as text/JSON. No LLM, no agent loop. Used by the Claude Code skill
    so the host model does the reasoning while JenSher supplies the data."""
    import json

    from .tools import registry
    from .tools import jenkins_tools, memory_tools, code_tools  # noqa: F401 (registers tools)

    if not tool_args or tool_args[0] in ("list", "--list", "-l"):
        print(json.dumps(sorted(registry.tool_names), indent=2))
        return

    tool_name = tool_args[0]
    raw_input = tool_args[1] if len(tool_args) > 1 else "{}"
    try:
        tool_input = json.loads(raw_input)
    except json.JSONDecodeError as e:
        print(json.dumps({"error": f"Invalid JSON input: {e}. Pass tool args as a single JSON string."}))
        return

    print(registry.execute(tool_name, tool_input))


def _default_job_phrase() -> str:
    try:
        default_job = get_config().default_job
    except SystemExit:
        default_job = ""
    return f"the job '{default_job}'" if default_job else "the default job"


def _start_agent(initial_message: str = None):
    try:
        get_config()
    except SystemExit:
        console.print("[yellow]No configuration found. Let's set it up.[/yellow]\n")
        _cmd_configure()

    from .agent import Agent
    agent = Agent()
    agent.run(initial_message)


def _cmd_configure():
    from InquirerPy import inquirer

    try:
        existing = get_config()
    except SystemExit:
        existing = None

    def _d(attr, fallback=""):
        return getattr(existing, attr, fallback) if existing else fallback

    console.print("[bold blue]JenSher Configuration[/bold blue]\n")

    console.print("[dim]── Jenkins Connection ──[/dim]")
    url = inquirer.text(
        message="Jenkins URL:",
        default=_d("url"),
        long_instruction="Your Jenkins server URL (e.g., https://jenkins.example.com)",
    ).execute()
    username = inquirer.text(
        message="Jenkins username:",
        default=_d("username"),
        long_instruction="Your Jenkins username. Find it at: Jenkins → top-right → your name",
    ).execute()
    api_token = inquirer.secret(
        message="Jenkins API token:",
        long_instruction="Generate at: Jenkins → your username → Configure → API Token → Add new Token",
    ).execute() or _d("api_token")
    cloudflared = inquirer.text(
        message="Path to cloudflared (leave blank if not needed):",
        default=_d("cloudflared_path"),
        long_instruction="Only needed if Jenkins is behind Cloudflare Access. Leave blank to use plain curl.",
    ).execute()
    default_job = inquirer.text(
        message="Default Jenkins job:",
        default=_d("default_job"),
        long_instruction="The job used when you don't name one (e.g., 'my-pipeline'). Aliases can be added to config.json later.",
    ).execute()

    console.print("\n[dim]── Local Repos (for code fix feature) ──[/dim]")
    repos_dir = inquirer.text(
        message="Local repos directory:",
        default=_d("repos_dir") or str(Path.home() / "repos"),
        long_instruction="Path where your project repos are cloned (e.g., ~/repos). JenSher scans these to propose code fixes.",
    ).execute()

    console.print("\n[dim]── AI Model ──[/dim]")
    provider = inquirer.select(
        message="LLM provider:",
        choices=["anthropic", "bedrock"],
        default=_d("llm_provider", "anthropic") if existing else "anthropic",
    ).execute()

    anthropic_model = _d("anthropic_model", DEFAULT_ANTHROPIC_MODEL) or DEFAULT_ANTHROPIC_MODEL
    anthropic_api_key = _d("anthropic_api_key")
    aws_profile = _d("aws_profile")
    aws_region = _d("aws_region")
    bedrock_arn = _d("bedrock_model_arn")

    if provider == "anthropic":
        anthropic_model = inquirer.text(
            message="Anthropic model:",
            default=anthropic_model,
        ).execute()
        anthropic_api_key = inquirer.secret(
            message="Anthropic API key (blank = use ANTHROPIC_API_KEY env var):",
            long_instruction="Stored in config.json if given. The ANTHROPIC_API_KEY env var takes precedence.",
        ).execute() or anthropic_api_key
    else:
        aws_profile = inquirer.text(
            message="AWS profile name:",
            default=aws_profile,
            long_instruction="The AWS CLI profile with Bedrock access. Leave empty to use default credentials/env vars",
        ).execute()
        aws_region = inquirer.text(
            message="AWS region (blank = AWS_REGION / profile default):",
            default=aws_region,
            long_instruction="Region where your Bedrock model or inference profile is available",
        ).execute()
        bedrock_arn = inquirer.text(
            message="Bedrock model ID or inference profile ARN:",
            default=bedrock_arn,
            long_instruction="e.g. arn:aws:bedrock:<region>:<account-id>:application-inference-profile/<id>",
        ).execute()

    config = JenkinsConfig(
        url=url,
        username=username,
        api_token=api_token,
        cloudflared_path=cloudflared,
        repos_dir=repos_dir,
        default_job=default_job,
        job_aliases=_d("job_aliases", {}) or {},
        repo_map=_d("repo_map", {}) or {},
        patterns_file=_d("patterns_file"),
        provider=provider,
        anthropic_model=anthropic_model,
        anthropic_api_key=anthropic_api_key,
        anthropic_refusal_fallback=_d("anthropic_refusal_fallback", True),
        aws_profile=aws_profile,
        aws_region=aws_region,
        bedrock_model_arn=bedrock_arn,
    )
    save_config(config)
    console.print("\n[green]✓ Configuration saved to ~/.config/jenkins-cli/config.json[/green]")
    console.print("[dim]Edit that file to add job_aliases, repo_map or patterns_file. Run 'jcli' to start the agent.[/dim]")


def _cmd_help():
    console.print("""
[bold blue]JenSher — Jenkins Build Intelligence[/bold blue]

[bold]Usage:[/bold]
  jcli                  Start conversational agent
  jcli why <num> \\[job]  Analyze why a build failed (default job if omitted)
  jcli summary          Build health overview with failure rates
  jcli history          Show recent failure history from memory
  jcli patterns         Show recurring failure patterns + time wasted
  jcli diff <a> <b>     Compare two builds
  jcli jobs             List all Jenkins jobs
  jcli configure        Set up credentials
  jcli tool <name> <json>  Run a single tool headlessly (no LLM)
  jcli help             Show this help

[bold]Examples:[/bold]
  jcli why 1234         → explains failure, offers to fix code
  jcli summary          → pass/fail rate and time wasted for the default job
  jcli                  → "what failed this week?"
  jcli                  → "fix the NX issue on my branch"

[bold]In conversation:[/bold]
  "fix it"              → scans code, proposes edit, commits
  "what's the pattern?" → shows recurring failures + systemic fix
  "exit" / Ctrl+C       → quit
""")


if __name__ == "__main__":
    main()
