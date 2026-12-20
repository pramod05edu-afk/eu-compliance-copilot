"""Download regulation texts from the EU Publications Office (Cellar API).

EUR-Lex web pages are protected against automated access. Cellar is the official
machine interface: we ask for a CELEX number with content negotiation
(Accept + Accept-Language) and it redirects to the exact document version.
"""

import time
from dataclasses import dataclass
from pathlib import Path

import httpx

from compliance_copilot.ingest.sources import CELLAR_BASE, LANGUAGES, Regulation

USER_AGENT = "eu-compliance-copilot/0.1 (research project)"
TIMEOUT = httpx.Timeout(60.0, connect=15.0)
RETRIES = 3


@dataclass(frozen=True)
class Downloaded:
    """Result of one download."""

    path: Path
    source_url: str


def resolve_document_url(client: httpx.Client, celex: str, lang: str) -> str:
    """Ask Cellar which document version serves this CELEX number in this language."""
    response = _request_with_retry(
        client,
        "HEAD",
        CELLAR_BASE + celex,
        headers={"Accept": "application/xhtml+xml", "Accept-Language": LANGUAGES[lang]},
    )
    location = response.headers.get("location")
    if response.status_code not in (301, 302, 303, 307, 308) or not location:
        raise RuntimeError(f"Cellar did not redirect for {celex}/{lang}: {response.status_code}")
    # Cellar answers with http:// links; the same URLs work over https.
    return location.replace("http://", "https://", 1)


def download_regulation(
    client: httpx.Client, regulation: Regulation, lang: str, raw_dir: Path
) -> Downloaded:
    """Download one regulation in one language to ``raw_dir`` and return where it went."""
    url = resolve_document_url(client, regulation.celex, lang)
    response = _request_with_retry(client, "GET", url)
    response.raise_for_status()
    raw_dir.mkdir(parents=True, exist_ok=True)
    path = raw_dir / f"{regulation.key}_{lang}.xhtml"
    path.write_bytes(response.content)
    return Downloaded(path=path, source_url=url)


def _request_with_retry(
    client: httpx.Client,
    method: str,
    url: str,
    headers: dict[str, str] | None = None,
    backoff: float = 2.0,
) -> httpx.Response:
    """Send a request, retrying network errors and 5xx answers with exponential backoff."""
    for attempt in range(1, RETRIES + 1):
        try:
            response = client.request(method, url, headers=headers)
        except httpx.TransportError:
            if attempt == RETRIES:
                raise
        else:
            if response.status_code < 500 or attempt == RETRIES:
                return response
        time.sleep(backoff ** (attempt - 1))
    raise AssertionError("unreachable")  # pragma: no cover


def make_client() -> httpx.Client:
    """HTTP client with a descriptive User-Agent and timeouts. Redirects are handled by us."""
    return httpx.Client(headers={"User-Agent": USER_AGENT}, timeout=TIMEOUT, follow_redirects=False)
