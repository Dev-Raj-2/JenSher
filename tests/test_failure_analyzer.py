import json

import pytest

from jensher.failure_analyzer import (
    analyze_log,
    extract_context_window,
    find_failed_subjob,
    get_patterns,
    load_custom_patterns,
    save_pattern,
)

LOG_SNIPPETS = {
    "NX_PROJECT_NOT_FOUND": "> nx run web-app:build\n NX   Cannot find project 'billing-dashboard'\n",
    "NPM_DEPENDENCY_CONFLICT": "npm ERR! code ERESOLVE\nnpm ERR! ERESOLVE unable to resolve dependency tree\n",
    "LIQUIBASE_CHECKSUM_MISMATCH": (
        "liquibase.exception.ValidationFailedException: Validation Failed:\n"
        "     1 changesets check sum\n"
        "          db/changelog/2024-01-add-index.xml::42::dev was: 9:abc but is now: 9:def\n"
    ),
    "DOCKER_PULL_FAILED": "CannotPullContainerError: pull image manifest has been retried 5 time(s)\n",
    "DATABASE_CONNECTION": "psql: error: connection refused on host db.internal port 5432\n",
    "GIT_BRANCH_NOT_FOUND": "fatal: Remote branch feature/new-login not found in upstream origin\n",
    "BUILD_TIMEOUT": "Build timed out (after 60 minutes). Marking the build as failed.\n",
    "OOM_KILLED": "Container api-service exited: OOMKilled\n",
    "LAMBDA_CONCURRENCY_EXHAUSTED": (
        "Resource handler returned message: \"Specified ReservedConcurrentExecutions for function decreases "
        "account's UnreservedConcurrentExecution below its minimum value of [100].\"\n"
    ),
}


@pytest.mark.parametrize("category,log", LOG_SNIPPETS.items())
def test_builtin_patterns_match(category, log):
    report = analyze_log("Started by user alice\n[Pipeline] stage\n" + log + "Finished: FAILURE\n")
    assert report.known_pattern is True
    assert report.category == category
    assert report.relevant_lines


def test_unknown_failure_falls_back_to_error_lines():
    report = analyze_log("step 1 ok\nsomething weird happened\nERROR: frobnicator exploded\nFinished: FAILURE\n")
    assert report.known_pattern is False
    assert report.category == ""
    assert any("frobnicator" in line for line in report.relevant_lines)


def test_find_failed_subjob_returns_last_failure():
    log = (
        "Finished Build : #10 of Job : build-api with status : SUCCESS\n"
        "Finished Build : #567 of Job : deploy-web-app with status : FAILURE\n"
    )
    assert find_failed_subjob(log) == ("deploy-web-app", 567)
    assert find_failed_subjob("no sub jobs here") is None


def test_extract_context_window_centers_on_failure():
    lines = [f"line {i}" for i in range(1000)]
    lines[700] = "Error: boom"
    window = extract_context_window("\n".join(lines), window_size=20)
    assert "Error: boom" in window
    assert "line 0\n" not in window


def test_custom_patterns_are_loaded_and_take_precedence(tmp_path):
    patterns_file = tmp_path / "my_patterns.json"
    patterns_file.write_text(json.dumps([
        {"pattern": r"npm ERR! code ERESOLVE", "summary": "Our npm issue", "category": "OUR_NPM", "fix": "run our script"},
        {"pattern": "([unclosed", "summary": "invalid regex is skipped"},
        {"summary": "missing pattern is skipped"},
    ]))
    custom = load_custom_patterns([patterns_file])
    assert [p["category"] for p in custom] == ["OUR_NPM"]

    report = analyze_log(LOG_SNIPPETS["NPM_DEPENDENCY_CONFLICT"], patterns=get_patterns([patterns_file]))
    assert report.category == "OUR_NPM"
    assert report.fix_suggestion == "run our script"


def test_user_patterns_file_is_used_by_default(tmp_path):
    from jensher import failure_analyzer

    save_pattern(
        summary="Agent disk full",
        pattern=r"No space left on device",
        root_cause="Disk full",
        fix="Clean the workspace",
        category="DISK_FULL",
    )
    assert failure_analyzer.PATTERNS_FILE.exists()
    report = analyze_log("cp: write error: No space left on device\n")
    assert report.category == "DISK_FULL"


def test_save_pattern_rejects_invalid_regex(tmp_path):
    import re

    with pytest.raises(re.error):
        save_pattern("bad", "([", "x", "y", path=tmp_path / "p.json")
