from jensher import branch_resolver
from jensher.config import resolve_job_name


def test_repo_map_comes_from_config(make_config):
    assert branch_resolver.get_repo_map(make_config()) == {}
    cfg = make_config(repo_map={"ApiBranch": "api-service"})
    assert branch_resolver.get_repo_map(cfg) == {"ApiBranch": "api-service"}


def test_find_branches_for_ticket_uses_mapping(tmp_path, monkeypatch):
    (tmp_path / "api-service").mkdir()
    (tmp_path / "web-app").mkdir()
    remote = {
        "api-service": ["main", "feature/PROJ-42-add-endpoint"],
        "web-app": ["main", "bugfix/proj-42-fix-button", "feature/PROJ-7-other"],
    }
    monkeypatch.setattr(branch_resolver, "_get_remote_branches", lambda path: remote[path.name])

    repo_map = {"ApiBranch": "api-service", "WebBranch": "web-app", "MissingBranch": "not-cloned"}
    matches = branch_resolver.find_branches_for_ticket("PROJ-42", repos_dir=tmp_path, repo_map=repo_map)

    assert [(m.param_name, m.repo_name, m.branch_name) for m in matches] == [
        ("ApiBranch", "api-service", "feature/PROJ-42-add-endpoint"),
        ("WebBranch", "web-app", "bugfix/proj-42-fix-button"),
    ]


def test_find_branches_by_pattern_returns_all_matches(tmp_path, monkeypatch):
    (tmp_path / "web-app").mkdir()
    monkeypatch.setattr(branch_resolver, "_get_remote_branches", lambda path: ["feature/a", "feature/b", "main"])
    matches = branch_resolver.find_branches_by_pattern("feature/", repos_dir=tmp_path, repo_map={"WebBranch": "web-app"})
    assert [m.branch_name for m in matches] == ["feature/a", "feature/b"]


def test_empty_repo_map_finds_nothing(tmp_path):
    assert branch_resolver.find_branches_for_ticket("PROJ-1", repos_dir=tmp_path, repo_map={}) == []


def test_resolve_job_name_default_and_aliases(make_config):
    cfg = make_config(default_job="my-pipeline", job_aliases={"Deploy": "deploy-web-app"})
    assert resolve_job_name(None, cfg) == "my-pipeline"
    assert resolve_job_name("", cfg) == "my-pipeline"
    assert resolve_job_name("deploy", cfg) == "deploy-web-app"
    assert resolve_job_name("some-other-job", cfg) == "some-other-job"


def test_resolve_job_name_requires_default(make_config):
    import pytest

    with pytest.raises(ValueError):
        resolve_job_name(None, make_config())


def test_config_ignores_unknown_keys_and_picks_provider(make_config):
    assert make_config(unknown_key=1).llm_provider == "anthropic"
    assert make_config(bedrock_model_arn="arn:aws:bedrock:example").llm_provider == "bedrock"
    assert make_config(provider="Bedrock").llm_provider == "bedrock"
