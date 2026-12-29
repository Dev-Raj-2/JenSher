import subprocess
from pathlib import Path

from . import registry
from ..branch_resolver import get_repo_map, get_repos_dir

_pending_edits: dict[str, dict] = {}


def _resolve_repo_path(repo_name: str) -> Path | None:
    repos_dir = get_repos_dir()
    for param, name in get_repo_map().items():
        if name == repo_name or param.lower().replace("branch", "") == repo_name.lower():
            path = repos_dir / name
            if path.exists():
                return path
    path = repos_dir / repo_name
    if path.exists():
        return path
    return None


@registry.register(
    name="search_code",
    description="Search for a pattern (regex) across files in a local repo. Use this to find where a problematic file/config is located.",
    parameters_schema={
        "type": "object",
        "properties": {
            "pattern": {"type": "string", "description": "Search pattern (regex supported)"},
            "repo": {"type": "string", "description": "Repository folder name under the repos directory (e.g., 'api-service', 'web-app')"},
            "file_pattern": {"type": "string", "description": "File glob to filter (e.g., '*.json', '*.ts'). Default: all files."},
        },
        "required": ["pattern", "repo"],
    },
)
def search_code(pattern: str, repo: str, file_pattern: str = None) -> str:
    repo_path = _resolve_repo_path(repo)
    if not repo_path:
        repos_dir = get_repos_dir()
        return f"Error: Repository '{repo}' not found in {repos_dir}. Make sure the repo is cloned there."

    exclude_dirs = ["node_modules", ".git", "vendor", "dist", ".next", "coverage", "__pycache__", ".terraform"]
    cmd = ["grep", "-rn"]
    for d in exclude_dirs:
        cmd.extend(["--exclude-dir", d])
    if file_pattern:
        cmd.extend(["--include", file_pattern])
    cmd.extend([pattern, "."])

    try:
        result = subprocess.run(
            cmd, cwd=repo_path, capture_output=True, text=True, timeout=15
        )
        lines = result.stdout.strip().split("\n")
        if len(lines) > 30:
            lines = lines[:30] + [f"... ({len(lines) - 30} more matches)"]
        return "\n".join(lines) if lines[0] else "No matches found."
    except subprocess.TimeoutExpired:
        return "Error: Search timed out (15s limit)"


@registry.register(
    name="read_file",
    description="Read the contents of a file from a local repo. Specify line range for large files.",
    parameters_schema={
        "type": "object",
        "properties": {
            "repo": {"type": "string", "description": "Repository name"},
            "path": {"type": "string", "description": "Relative file path within the repo"},
            "start_line": {"type": "integer", "description": "Start line (1-indexed). Default: 1"},
            "end_line": {"type": "integer", "description": "End line. Default: 100"},
        },
        "required": ["repo", "path"],
    },
)
def read_file(repo: str, path: str, start_line: int = 1, end_line: int = 100) -> str:
    repo_path = _resolve_repo_path(repo)
    if not repo_path:
        return f"Error: Repository '{repo}' not found"
    file_path = repo_path / path
    if not file_path.exists():
        return f"Error: File '{path}' not found in {repo}"
    try:
        lines = file_path.read_text().split("\n")
        selected = lines[start_line - 1:end_line]
        numbered = [f"{i + start_line}: {line}" for i, line in enumerate(selected)]
        return "\n".join(numbered)
    except Exception as e:
        return f"Error reading file: {e}"


@registry.register(
    name="propose_edit",
    description="Propose a code edit by showing the old and new text. The user will be asked to confirm before applying. Returns a proposal ID.",
    parameters_schema={
        "type": "object",
        "properties": {
            "repo": {"type": "string", "description": "Repository name"},
            "path": {"type": "string", "description": "Relative file path"},
            "old_text": {"type": "string", "description": "Exact text to replace"},
            "new_text": {"type": "string", "description": "New text to insert"},
            "explanation": {"type": "string", "description": "Brief explanation of the change"},
        },
        "required": ["repo", "path", "old_text", "new_text", "explanation"],
    },
)
def propose_edit(repo: str, path: str, old_text: str, new_text: str, explanation: str) -> str:
    repo_path = _resolve_repo_path(repo)
    if not repo_path:
        return f"Error: Repository '{repo}' not found"
    file_path = repo_path / path
    if not file_path.exists():
        return f"Error: File '{path}' not found"

    content = file_path.read_text()
    if old_text not in content:
        return f"Error: Could not find the specified text in {path}. The file may have changed."

    proposal_id = f"edit-{len(_pending_edits) + 1}"
    _pending_edits[proposal_id] = {
        "repo": repo,
        "path": path,
        "file_path": str(file_path),
        "old_text": old_text,
        "new_text": new_text,
        "explanation": explanation,
    }
    return f"PROPOSAL:{proposal_id}:{explanation}:OLD:{old_text}:NEW:{new_text}"


@registry.register(
    name="apply_edit",
    description="Apply a previously proposed edit after user confirmation. Use the proposal_id from propose_edit.",
    parameters_schema={
        "type": "object",
        "properties": {
            "proposal_id": {"type": "string", "description": "The proposal ID from propose_edit"},
        },
        "required": ["proposal_id"],
    },
)
def apply_edit(proposal_id: str) -> str:
    if proposal_id not in _pending_edits:
        return f"Error: No pending edit with ID '{proposal_id}'"
    edit = _pending_edits.pop(proposal_id)
    file_path = Path(edit["file_path"])
    content = file_path.read_text()
    if edit["old_text"] not in content:
        return "Error: File has changed since proposal. Cannot apply."
    new_content = content.replace(edit["old_text"], edit["new_text"], 1)
    file_path.write_text(new_content)
    return f"Applied edit to {edit['path']}"


@registry.register(
    name="git_status",
    description="Check the git status of a local repo — current branch, uncommitted changes.",
    parameters_schema={
        "type": "object",
        "properties": {
            "repo": {"type": "string", "description": "Repository name"},
        },
        "required": ["repo"],
    },
)
def git_status(repo: str) -> str:
    repo_path = _resolve_repo_path(repo)
    if not repo_path:
        return f"Error: Repository '{repo}' not found"
    try:
        branch = subprocess.run(
            ["git", "branch", "--show-current"], cwd=repo_path,
            capture_output=True, text=True, timeout=5
        ).stdout.strip()
        status = subprocess.run(
            ["git", "status", "--short"], cwd=repo_path,
            capture_output=True, text=True, timeout=5
        ).stdout.strip()
        return f"Branch: {branch}\nChanges:\n{status or '(clean)'}"
    except Exception as e:
        return f"Error: {e}"


@registry.register(
    name="git_checkout_branch",
    description="Switch a local repo to a specific branch. Use this before reading/editing files on a feature branch.",
    parameters_schema={
        "type": "object",
        "properties": {
            "repo": {"type": "string", "description": "Repository name"},
            "branch": {"type": "string", "description": "Branch name to checkout"},
        },
        "required": ["repo", "branch"],
    },
)
def git_checkout_branch(repo: str, branch: str) -> str:
    repo_path = _resolve_repo_path(repo)
    if not repo_path:
        return f"Error: Repository '{repo}' not found"
    try:
        subprocess.run(["git", "fetch", "origin"], cwd=repo_path, capture_output=True, timeout=30)
        result = subprocess.run(
            ["git", "checkout", branch], cwd=repo_path,
            capture_output=True, text=True, timeout=10
        )
        if result.returncode != 0:
            result = subprocess.run(
                ["git", "checkout", "-b", branch, f"origin/{branch}"],
                cwd=repo_path, capture_output=True, text=True, timeout=10
            )
        if result.returncode != 0:
            return f"Error: Could not checkout '{branch}': {result.stderr}"
        return f"Switched to branch '{branch}' in {repo}"
    except Exception as e:
        return f"Error: {e}"
