#!/usr/bin/env python3
"""Reproduce the README demo GIF against demo/fake_jenkins.py (all data is fictional).

    python3 demo/fake_jenkins.py &          # 1. start the fake Jenkins
    python3 demo/demo.py setup /tmp/jsh     # 2. demo config + seeded memory in /tmp/jsh
    python3 demo/demo.py replay /tmp/jsh    # 3. what demo/jensher.tape records

`replay` runs the real skill tools (`.claude/skills/jensher/scripts/jensher.py`) live
against the fake Jenkins, then prints the diagnosis Claude Code gave for that same
output in a real session. It is a replay for the GIF, not a live model call.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILL = ROOT / ".claude" / "skills" / "jensher" / "scripts" / "jensher.py"

DIM, BOLD, CYAN, GREEN, YELLOW, RESET = "\033[2m", "\033[1m", "\033[36m", "\033[32m", "\033[33m", "\033[0m"

PAST_FAILURES = [  # build, timestamp, project, minutes lost
    (1198, "2026-11-03T14:20:00Z", "reporting-widgets", 47),
    (1211, "2026-11-19T09:05:00Z", "loyalty-panel", 52),
    (1222, "2026-12-08T16:40:00Z", "gift-cards", 36),
]

# Claude Code's answer in a real session over the tool output above (fictional data).
ANSWER = f"""\
{BOLD}my-pipeline #1234{RESET} failed in its sub-job {BOLD}deploy-web-app #567{RESET}.

{BOLD}Root cause:{RESET} NX can't find the project {YELLOW}'billing-dashboard'{RESET}. The branch
{CYAN}feature/new-checkout{RESET} builds it (its last commit, 4f2c9e1 "Add billing-dashboard
to checkout nav", wires it in), but the workspace on that branch only has
storefront, checkout, admin-console and shared-ui. The project was most likely
added on main and the branch is behind it, the same cause as the last 3 times.

{BOLD}Fix:{RESET}
  {GREEN}git fetch origin && git rebase origin/main{RESET}
  {GREEN}npx nx show project billing-dashboard{RESET}   {DIM}# should resolve now{RESET}

{BOLD}Seen 3 times before{RESET} (#1198, #1211, #1222), about {BOLD}2h15m{RESET} of lost builds.
Systemic fix: a CI pre-check that every --projects name exists in the NX
workspace before deploy-web-app is triggered.
"""


def run_tool(home: Path, tool: str, payload: dict) -> object:
    out = subprocess.run(
        [sys.executable, str(SKILL), tool, json.dumps(payload)],
        env={**os.environ, "HOME": str(home)}, capture_output=True, text=True, check=True,
    ).stdout
    try:
        return json.loads(out)
    except json.JSONDecodeError:
        return out.strip()


def setup(home: Path) -> None:
    cfg_dir = home / ".config" / "jenkins-cli"
    cfg_dir.mkdir(parents=True, exist_ok=True)
    cfg = {
        "url": "http://127.0.0.1:8765", "username": "arivera", "api_token": "demo-token",
        "cloudflared_path": "", "default_job": "my-pipeline",
        "job_aliases": {"deploy": "deploy-web-app", "nightly": "nightly-integration-tests"},
        "repos_dir": "~/repos", "repo_map": {"WebBranch": "web-app", "ApiBranch": "api-service"},
    }
    (cfg_dir / "config.json").write_text(json.dumps(cfg, indent=2))
    (cfg_dir / "config.json").chmod(0o600)
    for build, ts, project, minutes in PAST_FAILURES:
        run_tool(home, "save_to_memory", {
            "key": f"my-pipeline_{build}", "type_name": "failures", "tags": ["nx", "web-app"],
            "content": {
                "summary": f"NX could not find project '{project}'",
                "root_cause": f"Branch was behind main; '{project}' had been added on main",
                "category": "NX_PROJECT_NOT_FOUND", "job_name": "my-pipeline",
                "build_number": build, "timestamp": ts, "affected_service": "web-app",
                "duration_minutes": minutes,
            },
        })
    print(f"Demo home ready: {home}")


def slow(text: str, delay: float) -> None:
    for ch in text:
        sys.stdout.write(ch)
        sys.stdout.flush()
        time.sleep(delay)


def step(label: str, cmd: str) -> None:
    print(f"{GREEN}●{RESET} {BOLD}{label}{RESET} {DIM}{cmd}{RESET}")
    time.sleep(0.5)


def result(text: str) -> None:
    print(f"  {DIM}└{RESET} {text}")
    time.sleep(0.7)


def replay(home: Path) -> None:
    print(f"{DIM}Claude Code · JenSher skill · fictional demo data{RESET}\n")
    sys.stdout.write(f"{BOLD}>{RESET} ")
    slow("why did build 1234 fail?", 0.05)
    print("\n")
    time.sleep(0.6)

    step("Skill", "jensher")
    step("Bash", "jensher.py analyze_failure '{\"build_number\": 1234}'")
    a = run_tool(home, "analyze_failure", {"build_number": 1234})
    result(f"drilled into {a['analyzed_job']} #{a['analyzed_build']} · {a['category']}"
           f" · known pattern: {str(a['known_pattern']).lower()}")
    nx_line = next(line.strip() for line in a["relevant_lines"] if "Cannot find project" in line)
    result(f"{YELLOW}{nx_line}{RESET}")

    step("Bash", "jensher.py search_memory '{\"query\": \"NX cannot find project\"}'")
    hits = run_tool(home, "search_memory", {"query": "NX cannot find project web-app"})
    pattern = next(h["content"] for h in hits if h["type"] == "patterns")
    result(f"pattern {pattern['category']} · {pattern['occurrences']} occurrences"
           f" · {pattern['time_wasted_minutes']} min lost")
    print()
    time.sleep(0.8)

    for line in ANSWER.splitlines():
        print(line)
        time.sleep(0.12)


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] not in {"setup", "replay"}:
        sys.exit(__doc__)
    {"setup": setup, "replay": replay}[sys.argv[1]](Path(sys.argv[2]).expanduser())
