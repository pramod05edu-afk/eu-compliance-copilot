from pathlib import Path

import httpx
import pytest

from compliance_copilot.ingest import download
from compliance_copilot.ingest.sources import REGULATIONS, get_regulation

DOC_URL = "http://publications.europa.eu/resource/cellar/abc.0006.03/DOC_1"


def make_client(handler: httpx.MockTransport) -> httpx.Client:
    return httpx.Client(transport=handler, follow_redirects=False)


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(download.time, "sleep", lambda _seconds: None)


def test_downloads_via_cellar_redirect(tmp_path: Path) -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.method == "HEAD":
            return httpx.Response(303, headers={"location": DOC_URL})
        return httpx.Response(200, content=b"<html/>")

    with make_client(httpx.MockTransport(handler)) as client:
        result = download.download_regulation(client, REGULATIONS[0], "de", tmp_path)

    assert result.path == tmp_path / "ai_act_de.xhtml"
    assert result.path.read_bytes() == b"<html/>"
    assert result.source_url.startswith("https://")  # upgraded from http
    assert seen[0].headers["accept-language"] == "deu"
    assert str(seen[1].url) == result.source_url


def test_missing_redirect_is_an_error() -> None:
    transport = httpx.MockTransport(lambda request: httpx.Response(200))

    with make_client(transport) as client, pytest.raises(RuntimeError, match="did not redirect"):
        download.resolve_document_url(client, "32024R1689", "en")


def test_retries_server_errors_then_succeeds() -> None:
    answers = iter([httpx.Response(503), httpx.Response(200, content=b"ok")])
    transport = httpx.MockTransport(lambda request: next(answers))

    with make_client(transport) as client:
        response = download._request_with_retry(client, "GET", "https://example.test/doc")

    assert response.status_code == 200


def test_retries_network_errors_and_gives_up() -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        raise httpx.ConnectError("down", request=request)

    with make_client(httpx.MockTransport(handler)) as client, pytest.raises(httpx.ConnectError):
        download._request_with_retry(client, "GET", "https://example.test/doc")
    assert calls == download.RETRIES


def test_make_client_sets_user_agent() -> None:
    with download.make_client() as client:
        assert "eu-compliance-copilot" in client.headers["user-agent"]


def test_get_regulation() -> None:
    assert get_regulation("cra").celex == "32024R2847"
    with pytest.raises(KeyError):
        get_regulation("gdpr")
