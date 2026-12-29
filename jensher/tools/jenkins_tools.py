
from . import registry
from ..config import get_config, resolve_job_name
from ..jenkins_client import JenkinsClient
from ..failure_analyzer import analyze_log, find_failed_subjob, extract_context_window

_client: JenkinsClient | None = None


def _job(job_name: str | None) -> str:
    return resolve_job_name(job_name, get_config())


def _get_client() -> JenkinsClient:
    global _client
    if _client is None:
        config = get_config()
        _client = JenkinsClient(config)
    return _client


@registry.register(
    name="get_build_info",
    description="Get build status, result, parameters, and duration for a specific build number. Use this to check if a build passed/failed and what branches were used.",
    parameters_schema={
        "type": "object",
        "properties": {
            "job_name": {"type": "string", "description": "Jenkins job name or configured alias. Defaults to the configured default_job."},
            "build_number": {"type": "integer", "description": "Build number to check"},
        },
        "required": ["build_number"],
    },
)
def get_build_info(build_number: int, job_name: str | None = None) -> dict:
    job_name = _job(job_name)
    client = _get_client()
    info = client.get_build_info(job_name, build_number)
    return {
        "number": info.number,
        "url": info.url,
        "result": info.result or ("BUILDING" if info.building else "UNKNOWN"),
        "building": info.building,
        "duration_seconds": info.duration // 1000 if info.duration else 0,
        "triggered_by": info.triggered_by,
        "parameters": info.parameters,
    }


@registry.register(
    name="get_build_log",
    description="Fetch the console log for a build. Returns the last 300 lines by default. Use this to investigate what went wrong in a build.",
    parameters_schema={
        "type": "object",
        "properties": {
            "job_name": {"type": "string", "description": "Jenkins job name or configured alias"},
            "build_number": {"type": "integer", "description": "Build number"},
            "tail_lines": {"type": "integer", "description": "Number of lines from the end to return. Default 300."},
        },
        "required": ["job_name", "build_number"],
    },
)
def get_build_log(job_name: str, build_number: int, tail_lines: int = 300) -> str:
    job_name = _job(job_name)
    client = _get_client()
    log = client.get_build_log(job_name, build_number)
    lines = log.split("\n")
    if len(lines) > tail_lines:
        lines = lines[-tail_lines:]
    return "\n".join(lines)


@registry.register(
    name="get_recent_builds",
    description="Get the last N builds for a job with their status. Use this to see build history and failure trends.",
    parameters_schema={
        "type": "object",
        "properties": {
            "job_name": {"type": "string", "description": "Jenkins job name or configured alias. Defaults to the configured default_job."},
            "count": {"type": "integer", "description": "Number of recent builds. Default 10."},
        },
        "required": [],
    },
)
def get_recent_builds(job_name: str | None = None, count: int = 10) -> list[dict]:
    job_name = _job(job_name)
    client = _get_client()
    builds = client.get_recent_builds(job_name, count)
    return [
        {
            "number": b["number"],
            "result": "BUILDING" if b.get("building") else (b.get("result") or "UNKNOWN"),
            "duration_seconds": b.get("duration", 0) // 1000,
            "triggered_by": b.get("triggered_by", ""),
        }
        for b in builds
    ]


@registry.register(
    name="list_jobs",
    description="List all Jenkins jobs with their current status (OK, FAILING, BUILDING, DISABLED).",
    parameters_schema={"type": "object", "properties": {}, "required": []},
)
def list_jobs() -> list[dict]:
    client = _get_client()
    jobs = client.list_jobs()
    color_map = {
        "blue": "OK", "red": "FAILING", "disabled": "DISABLED",
        "aborted": "ABORTED", "blue_anime": "BUILDING",
        "red_anime": "BUILDING (last failed)", "aborted_anime": "BUILDING (last aborted)",
    }
    return [{"name": j["name"], "status": color_map.get(j.get("color", ""), j.get("color", ""))} for j in jobs]


@registry.register(
    name="analyze_failure",
    description="Analyze a failed build using regex patterns and sub-job drilling. Returns the failure summary, root cause, and relevant log lines. Always use this first before reading full logs.",
    parameters_schema={
        "type": "object",
        "properties": {
            "job_name": {"type": "string", "description": "Jenkins job name or configured alias. Defaults to the configured default_job."},
            "build_number": {"type": "integer", "description": "Build number to analyze"},
        },
        "required": ["build_number"],
    },
)
def analyze_failure(build_number: int, job_name: str | None = None) -> dict:
    job_name = _job(job_name)
    client = _get_client()
    log = client.get_build_log(job_name, build_number)

    subjob = find_failed_subjob(log)
    analyzed_job = job_name
    analyzed_build = build_number
    if subjob:
        sub_name, sub_num = subjob
        log = client.get_build_log(sub_name, sub_num)
        analyzed_job = sub_name
        analyzed_build = sub_num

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


@registry.register(
    name="get_build_summary",
    description="Get a summary of recent builds: total count, pass/fail rate, failures grouped by type. Use this for 'what happened this week?' or overview questions.",
    parameters_schema={
        "type": "object",
        "properties": {
            "job_name": {"type": "string", "description": "Jenkins job name or configured alias. Defaults to the configured default_job."},
            "count": {"type": "integer", "description": "Number of recent builds to summarize. Default 20."},
        },
        "required": [],
    },
)
def get_build_summary(job_name: str | None = None, count: int = 20) -> dict:
    job_name = _job(job_name)
    client = _get_client()
    builds = client.get_recent_builds(job_name, count)

    total = len(builds)
    passed = sum(1 for b in builds if b.get("result") == "SUCCESS")
    failed = sum(1 for b in builds if b.get("result") == "FAILURE")
    building = sum(1 for b in builds if b.get("building"))
    aborted = total - passed - failed - building

    failed_builds = [b for b in builds if b.get("result") == "FAILURE"]
    failure_rate = round(failed / total * 100, 1) if total > 0 else 0
    time_wasted_estimate = failed * 45

    return {
        "job_name": job_name,
        "total_builds": total,
        "passed": passed,
        "failed": failed,
        "building": building,
        "aborted": aborted,
        "failure_rate_percent": failure_rate,
        "time_wasted_estimate_minutes": time_wasted_estimate,
        "failed_build_numbers": [b["number"] for b in failed_builds[:10]],
    }
