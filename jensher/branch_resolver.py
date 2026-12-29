"""Smart branch resolver — finds matching branches across local repos by ticket ID or pattern."""

import subprocess
from dataclasses import dataclass
from pathlib import Path

from .config import get_config

# Example of the "repo_map" config entry, which maps Jenkins build parameter
# names to local repo folder names under repos_dir. Configure your own in
# ~/.config/jenkins-cli/config.json; the default is empty.
EXAMPLE_REPO_MAP = {
    "ApiBranch": "api-service",
    "WebBranch": "web-app",
    "InfraBranch": "infrastructure",
}


def get_repo_map(config=None) -> dict[str, str]:
    config = config or get_config()
    return dict(config.repo_map or {})


def get_repos_dir(config=None) -> Path:
    config = config or get_config()
    if config.repos_dir:
        return Path(config.repos_dir).expanduser()
    return Path.home() / "repos"


@dataclass
class BranchMatch:
    param_name: str
    repo_name: str
    branch_name: str


def find_branches_for_ticket(
    ticket_id: str, repos_dir: Path | None = None, repo_map: dict[str, str] | None = None
) -> list[BranchMatch]:
    base_dir = repos_dir or get_repos_dir()
    repo_map = get_repo_map() if repo_map is None else repo_map
    ticket_lower = ticket_id.lower()
    matches = []

    for param_name, repo_name in repo_map.items():
        repo_path = base_dir / repo_name
        if not repo_path.exists():
            continue

        branches = _get_remote_branches(repo_path)
        for branch in branches:
            if ticket_lower in branch.lower():
                matches.append(BranchMatch(
                    param_name=param_name,
                    repo_name=repo_name,
                    branch_name=branch,
                ))
                break

    return matches


def find_branches_by_pattern(
    pattern: str, repos_dir: Path | None = None, repo_map: dict[str, str] | None = None
) -> list[BranchMatch]:
    base_dir = repos_dir or get_repos_dir()
    repo_map = get_repo_map() if repo_map is None else repo_map
    pattern_lower = pattern.lower()
    matches = []

    for param_name, repo_name in repo_map.items():
        repo_path = base_dir / repo_name
        if not repo_path.exists():
            continue

        branches = _get_remote_branches(repo_path)
        for branch in branches:
            if pattern_lower in branch.lower():
                matches.append(BranchMatch(
                    param_name=param_name,
                    repo_name=repo_name,
                    branch_name=branch,
                ))

    return matches


def _get_remote_branches(repo_path: Path) -> list[str]:
    try:
        result = subprocess.run(
            ["git", "branch", "-r", "--format=%(refname:short)"],
            cwd=repo_path,
            capture_output=True,
            text=True,
            timeout=10,
        )
        if result.returncode != 0:
            return []
        branches = []
        for line in result.stdout.strip().split("\n"):
            line = line.strip()
            if line and "origin/" in line:
                branches.append(line.replace("origin/", ""))
        return branches
    except (subprocess.TimeoutExpired, FileNotFoundError):
        return []
