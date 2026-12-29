from jensher.build_memory import BuildMemory


def _failure(n, category="NX_PROJECT_NOT_FOUND"):
    return {
        "summary": "NX could not find project billing-dashboard",
        "root_cause": "branch behind default branch",
        "category": category,
        "job_name": "my-pipeline",
        "build_number": n,
    }


def test_save_and_search(tmp_path):
    mem = BuildMemory(tmp_path)
    mem.load()
    mem.save("my-pipeline_1", "failures", _failure(1), ["nx", "web-app"])
    mem.save("my-pipeline_2", "failures", {"summary": "Docker image pull failed", "category": "DOCKER_PULL_FAILED"}, ["docker"])

    results = mem.search("nx billing-dashboard")
    assert results and results[0]["key"] == "my-pipeline_1"
    assert mem.search("docker")[0]["key"] == "my-pipeline_2"
    assert mem.search("") == []


def test_memory_persists_across_instances(tmp_path):
    mem = BuildMemory(tmp_path)
    mem.load()
    mem.save("my-pipeline_1", "failures", _failure(1), ["nx"])

    reloaded = BuildMemory(tmp_path)
    reloaded.load()
    assert "my-pipeline_1" in reloaded.failures
    assert reloaded.get_recent_failures(5)[0]["key"] == "my-pipeline_1"


def test_pattern_detected_after_three_similar_failures(tmp_path):
    mem = BuildMemory(tmp_path)
    mem.load()
    pattern = None
    for n in range(1, 4):
        mem.save(f"my-pipeline_{n}", "failures", _failure(n), ["nx"])
        pattern = mem.detect_pattern(_failure(n))
    assert pattern is not None
    assert pattern["occurrences"] == 3
    assert pattern["time_wasted_minutes"] == 3 * 45
    assert mem.get_all_patterns()[0]["key"] == "pattern-NX_PROJECT_NOT_FOUND"


def test_pattern_first_and_last_seen_span_all_occurrences(tmp_path):
    mem = BuildMemory(tmp_path)
    mem.load()
    stamps = ["2026-11-03T14:20:00Z", "2026-11-19T09:05:00Z", "2026-12-08T16:40:00Z"]
    pattern = None
    for n, ts in enumerate(stamps, start=1):
        failure = {**_failure(n), "timestamp": ts}
        mem.save(f"my-pipeline_{n}", "failures", failure, ["nx"])
        pattern = mem.detect_pattern(failure)
    assert pattern["first_seen"] == stamps[0]
    assert pattern["last_seen"] == stamps[-1]
