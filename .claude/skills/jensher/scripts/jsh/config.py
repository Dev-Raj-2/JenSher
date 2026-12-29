# Vendored copy of jensher/config.py for the Claude Code skill (stdlib only). Keep in sync.
from __future__ import annotations

import json
import os
import subprocess
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

CONFIG_DIR = Path.home() / ".config" / "jenkins-cli"
CONFIG_FILE = CONFIG_DIR / "config.json"
USER_PATTERNS_FILE = CONFIG_DIR / "failure_patterns.json"

DEFAULT_ANTHROPIC_MODEL = "claude-sonnet-5-5"


@dataclass
class JenkinsConfig:
    url: str
    username: str
    api_token: str
    # Set to the cloudflared binary (e.g. "cloudflared") only if Jenkins sits
    # behind Cloudflare Access. Empty means plain curl.
    cloudflared_path: str = ""
    repos_dir: str = ""

    # Jenkins job defaults
    default_job: str = ""
    job_aliases: dict[str, str] = field(default_factory=dict)
    # Maps Jenkins build parameter names (e.g. "ApiBranch") to local repo folder names.
    repo_map: dict[str, str] = field(default_factory=dict)
    # Extra failure-pattern file (JSON list) loaded on top of the built-ins.
    patterns_file: str = ""

    # LLM provider: "anthropic" or "bedrock". Empty = auto (bedrock if an ARN is set).
    provider: str = ""
    anthropic_model: str = DEFAULT_ANTHROPIC_MODEL
    anthropic_api_key: str = ""
    anthropic_refusal_fallback: bool = True
    aws_profile: str = ""
    aws_region: str = ""
    bedrock_model_arn: str = ""

    def auth_tuple(self) -> tuple[str, str]:
        return (self.username, self.api_token)

    @property
    def llm_provider(self) -> str:
        provider = (os.environ.get("JENSHER_PROVIDER") or self.provider or "").strip().lower()
        if provider:
            return provider
        return "bedrock" if self.bedrock_model_arn else "anthropic"

    @property
    def resolved_aws_region(self) -> str | None:
        return self.aws_region or os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION") or None


def config_from_dict(data: dict) -> JenkinsConfig:
    known = {f.name for f in fields(JenkinsConfig)}
    return JenkinsConfig(**{k: v for k, v in data.items() if k in known})


def get_config() -> JenkinsConfig:
    if not CONFIG_FILE.exists():
        raise SystemExit(
            "No configuration found. Run 'jcli configure' first."
        )
    data = json.loads(CONFIG_FILE.read_text())
    return config_from_dict(data)


def save_config(config: JenkinsConfig) -> None:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    CONFIG_FILE.write_text(json.dumps(asdict(config), indent=2))
    CONFIG_FILE.chmod(0o600)


def resolve_job_name(job_name: str | None, config: JenkinsConfig) -> str:
    """Turn a user-supplied job name or alias into a real Jenkins job name.

    - empty/None  -> config.default_job
    - an alias    -> the mapped job name (case-insensitive)
    - anything else is passed through unchanged
    """
    if not job_name:
        if not config.default_job:
            raise ValueError(
                "No job_name given and no 'default_job' set in "
                f"{CONFIG_FILE}. Pass job_name explicitly or set default_job."
            )
        return config.default_job
    aliases = {k.lower(): v for k, v in (config.job_aliases or {}).items()}
    return aliases.get(job_name.strip().lower(), job_name)


def job_context_text(config: JenkinsConfig) -> str:
    """Human-readable description of the configured default job and aliases (for prompts)."""
    lines = []
    if config.default_job:
        lines.append(f"- Default job (use when the user doesn't name one): \"{config.default_job}\"")
    else:
        lines.append("- No default job is configured; ask the user which job they mean, or use list_jobs.")
    for alias, job in (config.job_aliases or {}).items():
        lines.append(f"- \"{alias}\" → job name: \"{job}\"")
    return "\n".join(lines)


def ensure_cf_session(config: JenkinsConfig) -> None:
    if not config.cloudflared_path:
        raise SystemExit(
            "Jenkins returned a login page. If Jenkins is behind Cloudflare Access, "
            "set 'cloudflared_path' in your config."
        )
    print("Cloudflare session expired — opening browser for login...")
    result = subprocess.run(
        [config.cloudflared_path, "access", "login", config.url],
    )
    if result.returncode != 0:
        raise SystemExit(
            "Cloudflare login failed.\n"
            "Make sure you can reach Jenkins and try: "
            f"cloudflared access login {config.url}"
        )
