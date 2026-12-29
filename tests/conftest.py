import pytest

from jensher import config as config_mod
from jensher import failure_analyzer


@pytest.fixture(autouse=True)
def isolated_config(tmp_path, monkeypatch):
    """Never read the developer's real ~/.config/jenkins-cli during tests."""
    monkeypatch.setattr(config_mod, "CONFIG_FILE", tmp_path / "config" / "config.json")
    monkeypatch.setattr(failure_analyzer, "PATTERNS_FILE", tmp_path / "config" / "failure_patterns.json")
    monkeypatch.delenv("JENSHER_PROVIDER", raising=False)
    yield


@pytest.fixture
def make_config():
    def _make(**overrides):
        base = {"url": "https://jenkins.example.com", "username": "alice", "api_token": "secret"}
        base.update(overrides)
        return config_mod.config_from_dict(base)
    return _make
