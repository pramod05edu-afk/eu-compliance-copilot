import pytest
from fastapi.testclient import TestClient

from compliance_copilot import __version__
from compliance_copilot.api.main import app
from compliance_copilot.config import get_settings

client = TestClient(app)


def test_health_returns_ok() -> None:
    response = client.get("/health")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["version"] == __version__
    assert body["git_sha"] == "dev"  # not set outside the container


def test_health_reports_the_deployed_commit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GIT_SHA", "abc1234")
    get_settings.cache_clear()
    try:
        assert client.get("/health").json()["git_sha"] == "abc1234"
    finally:
        get_settings.cache_clear()


def test_unknown_route_returns_404() -> None:
    assert client.get("/does-not-exist").status_code == 404
