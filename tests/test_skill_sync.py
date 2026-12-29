"""The Claude Code skill vendors a stdlib-only copy of a few modules; keep them in sync."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SKILL_SCRIPTS = ROOT / ".claude" / "skills" / "jensher" / "scripts"


def _normalise(text: str) -> str:
    lines = [
        line for line in text.splitlines()
        if not line.startswith("# Vendored copy of") and line != "from __future__ import annotations"
    ]
    return "\n".join(line for line in lines if line.strip())


@pytest.mark.parametrize("module", ["config", "failure_analyzer", "build_memory", "jenkins_client"])
def test_vendored_module_matches_src(module):
    src = (ROOT / "jensher" / f"{module}.py").read_text()
    vendored = (SKILL_SCRIPTS / "jsh" / f"{module}.py").read_text()
    assert _normalise(src) == _normalise(vendored), f"Re-sync jsh/{module}.py from jensher/{module}.py"


def test_skill_script_lists_tools():
    out = subprocess.run(
        [sys.executable, str(SKILL_SCRIPTS / "jensher.py"), "list"],
        capture_output=True, text=True, check=True,
    )
    tools = json.loads(out.stdout)
    assert "analyze_failure" in tools and "get_job_config" in tools
