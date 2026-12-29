#!/usr/bin/env python3
"""Self-contained JenSher tool runner for the Claude Code skill.

Usage:
    python3 jensher.py list
    python3 jensher.py <tool_name> '<json_input>'

Stdlib only — no third-party deps, no LLM provider. Claude Code does the
reasoning; this script just supplies Jenkins data + persistent memory.
job_name may be omitted (uses "default_job" from config) or be an alias
from "job_aliases".
Reads the same config/memory as the `jcli` CLI:
    ~/.config/jenkins-cli/config.json
    ~/.config/jenkins-cli/memory/
"""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from jsh.config import get_config, resolve_job_name
from jsh.jenkins_client import JenkinsClient
from jsh.failure_analyzer import analyze_log, find_failed_subjob, extract_context_window
from jsh.build_memory import BuildMemory

_client = None
_memory = None


def _client_():
    global _client
    if _client is None:
        _client = JenkinsClient(get_config())
    return _client


def _job(job_name):
    return resolve_job_name(job_name, get_config())


def _memory_():
    global _memory
    if _memory is None:
        _memory = BuildMemory()
        _memory.load()
    return _memory


# ── Jenkins tools ────────────────────────────────────────────────────────────

def get_build_info(build_number, job_name=None):
    job_name = _job(job_name)
    info = _client_().get_build_info(job_name, build_number)
    return {
        "number": info.number,
        "url": info.url,
        "result": info.result or ("BUILDING" if info.building else "UNKNOWN"),
        "building": info.building,
        "duration_seconds": info.duration // 1000 if info.duration else 0,
        "triggered_by": info.triggered_by,
        "parameters": info.parameters,
    }


def get_build_log(job_name, build_number, tail_lines=300):
    job_name = _job(job_name)
    log = _client_().get_build_log(job_name, build_number)
    lines = log.split("\n")
    if len(lines) > tail_lines:
        lines = lines[-tail_lines:]
    return "\n".join(lines)


def get_recent_builds(job_name=None, count=10):
    job_name = _job(job_name)
    builds = _client_().get_recent_builds(job_name, count)
    return [
        {
            "number": b["number"],
            "result": "BUILDING" if b.get("building") else (b.get("result") or "UNKNOWN"),
            "duration_seconds": b.get("duration", 0) // 1000,
            "triggered_by": b.get("triggered_by", ""),
        }
        for b in builds
    ]


def list_jobs():
    jobs = _client_().list_jobs()
    color_map = {
        "blue": "OK", "red": "FAILING", "disabled": "DISABLED",
        "aborted": "ABORTED", "blue_anime": "BUILDING",
        "red_anime": "BUILDING (last failed)", "aborted_anime": "BUILDING (last aborted)",
    }
    return [{"name": j["name"], "status": color_map.get(j.get("color", ""), j.get("color", ""))} for j in jobs]


def analyze_failure(build_number, job_name=None):
    job_name = _job(job_name)
    client = _client_()
    log = client.get_build_log(job_name, build_number)

    subjob = find_failed_subjob(log)
    analyzed_job, analyzed_build = job_name, build_number
    if subjob:
        sub_name, sub_num = subjob
        log = client.get_build_log(sub_name, sub_num)
        analyzed_job, analyzed_build = sub_name, sub_num

    report = analyze_log(log)
    context = extract_context_window(log, window_size=200)
    return {
        "analyzed_job": analyzed_job,
        "analyzed_build": analyzed_build,
        "drilled_into_subjob": subjob is not None,
        "summary": report.summary,
        "root_cause": report.root_cause,
        "failed_stage": report.failed_stage,
        "fix_suggestion": report.fix_suggestion,
        "known_pattern": report.known_pattern,
        "category": report.category,
        "relevant_lines": report.relevant_lines[:20],
        "context_window": context[:3000],
    }


def get_build_summary(job_name=None, count=20):
    job_name = _job(job_name)
    builds = _client_().get_recent_builds(job_name, count)
    total = len(builds)
    passed = sum(1 for b in builds if b.get("result") == "SUCCESS")
    failed = sum(1 for b in builds if b.get("result") == "FAILURE")
    building = sum(1 for b in builds if b.get("building"))
    aborted = total - passed - failed - building
    failed_builds = [b for b in builds if b.get("result") == "FAILURE"]
    return {
        "job_name": job_name,
        "total_builds": total,
        "passed": passed,
        "failed": failed,
        "building": building,
        "aborted": aborted,
        "failure_rate_percent": round(failed / total * 100, 1) if total else 0,
        "time_wasted_estimate_minutes": failed * 45,
        "failed_build_numbers": [b["number"] for b in failed_builds[:10]],
    }


def get_job_config():
    """Configured default job and aliases (no credentials)."""
    config = get_config()
    return {"default_job": config.default_job, "job_aliases": config.job_aliases}


# ── Memory tools ───────────────────────────────────────────────────────────────

def search_memory(query, type_filter=None):
    return _memory_().search(query, type_filter)


def save_to_memory(key, type_name, content, tags):
    memory = _memory_()
    memory.save(key, type_name, content, tags)
    pattern = memory.detect_pattern(content)
    if pattern:
        return f"Saved. Pattern detected: '{pattern.get('description', '')}' (seen {pattern.get('occurrences', 0)} times)"
    return "Saved to memory."


def get_failure_patterns():
    return _memory_().get_all_patterns()


def get_recent_failures(limit=10):
    return _memory_().get_recent_failures(limit)


TOOLS = {
    "get_build_info": get_build_info,
    "get_build_log": get_build_log,
    "get_recent_builds": get_recent_builds,
    "list_jobs": list_jobs,
    "get_job_config": get_job_config,
    "analyze_failure": analyze_failure,
    "get_build_summary": get_build_summary,
    "search_memory": search_memory,
    "save_to_memory": save_to_memory,
    "get_failure_patterns": get_failure_patterns,
    "get_recent_failures": get_recent_failures,
}


def main():
    args = sys.argv[1:]
    if not args or args[0] in ("list", "--list", "-l"):
        print(json.dumps(sorted(TOOLS), indent=2))
        return

    name = args[0]
    raw = args[1] if len(args) > 1 else "{}"
    try:
        tool_input = json.loads(raw)
    except json.JSONDecodeError as e:
        print(json.dumps({"error": f"Invalid JSON input: {e}. Pass tool args as a single JSON string."}))
        return

    fn = TOOLS.get(name)
    if fn is None:
        print(json.dumps({"error": f"Unknown tool '{name}'. Run 'list' to see available tools."}))
        return

    try:
        result = fn(**tool_input)
    except Exception as e:
        print(json.dumps({"error": f"Error executing {name}: {_redact(str(e))}"}))
        return

    print(result if isinstance(result, str) else json.dumps(_redact_obj(result), indent=2, default=str))


def _redact(text):
    """Strip the Jenkins API token (and any user:token curl arg) from output —
    error strings can include the full curl command with -u user:token."""
    try:
        token = get_config().api_token
    except Exception:
        token = ""
    if token:
        text = text.replace(token, "***")
    return re.sub(r"(-u['\",\s]+[^:'\"\s]+:)[^'\"\s]+", r"\1***", text)


def _redact_obj(obj):
    if isinstance(obj, str):
        return _redact(obj)
    if isinstance(obj, list):
        return [_redact_obj(x) for x in obj]
    if isinstance(obj, dict):
        return {k: _redact_obj(v) for k, v in obj.items()}
    return obj


if __name__ == "__main__":
    main()
