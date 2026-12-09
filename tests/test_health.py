from fastapi.testclient import TestClient

from compliance_copilot import __version__
from compliance_copilot.api.main import app

client = TestClient(app)


def test_health_returns_ok() -> None:
    response = client.get("/health")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["version"] == __version__


def test_unknown_route_returns_404() -> None:
    assert client.get("/does-not-exist").status_code == 404
