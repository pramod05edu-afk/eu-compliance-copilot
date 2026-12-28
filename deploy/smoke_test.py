"""Post-deploy smoke test for the live service (standard library only).

    python deploy/smoke_test.py https://your-app.onrender.com <git sha>

1. Waits until the service serves the commit we just deployed (/health shows its git_sha).
   Until then the old version (or nothing, during a restart) answers, so we keep polling.
2. Checks /ready, input validation (422) and one real question end to end.
Exit code 0 = the new version is live and answers with citations.
"""

import json
import os
import sys
import time
import urllib.error
import urllib.request
from typing import Any

WAIT_SECONDS = int(os.environ.get("SMOKE_WAIT_SECONDS", "900"))  # pull + start on a free plan
QUESTION = "Which AI practices are prohibited under the AI Act?"
EXPECTED_CITATION = "ai_act:art:5"


def request(url: str, body: dict[str, Any] | None = None) -> tuple[int, Any]:
    """GET (or POST JSON when body is given). Returns (status, parsed JSON or None)."""
    if not url.startswith("https://"):
        raise ValueError(f"refusing non-https URL: {url}")
    data = json.dumps(body).encode() if body is not None else None
    headers = {"Content-Type": "application/json", "User-Agent": "deploy-smoke-test"}
    req = urllib.request.Request(url, data=data, headers=headers)  # noqa: S310 (https only)
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:  # noqa: S310
            return resp.status, json.loads(resp.read() or b"null")
    except urllib.error.HTTPError as err:
        raw = err.read()
        try:
            return err.code, json.loads(raw or b"null")
        except json.JSONDecodeError:
            return err.code, None
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError):
        return 0, None  # not reachable yet (still building or restarting)


def wait_for_commit(host: str, sha: str) -> None:
    deadline = time.monotonic() + WAIT_SECONDS
    last = ""
    while time.monotonic() < deadline:
        status, health = request(f"{host}/health")
        live = (health or {}).get("git_sha", "?") if status == 200 else f"HTTP {status}"
        if live != last:
            print(f"/health: {live}", flush=True)
            last = live
        if live == sha:
            print(f"Live: {health}")
            return
        time.sleep(15)
    sys.exit(f"FAIL: {sha[:7]} was not live after {WAIT_SECONDS}s. Check the service's logs.")


def check(name: str, ok: bool, detail: object = "") -> None:
    print(f"{'PASS' if ok else 'FAIL'}  {name}  {detail}", flush=True)
    if not ok:
        sys.exit(1)


def main() -> None:
    host, sha = sys.argv[1].rstrip("/"), sys.argv[2]
    wait_for_commit(host, sha)

    status, _ = request(f"{host}/ready")
    check("/ready", status == 200, status)

    status, _ = request(f"{host}/ask", {"question": "x" * 600})
    check("/ask rejects a 600-character question", status == 422, status)

    status, answer = request(f"{host}/ask", {"question": QUESTION})
    check("/ask answers", status == 200, status if status != 200 else "")
    cited = [c["id"] for c in answer["citations"]]
    check("answer is not a refusal", not answer["refused"], answer.get("refusal_reason") or "")
    check(f"answer cites {EXPECTED_CITATION}", EXPECTED_CITATION in cited, cited)
    print(f"Latency: {answer['latency_ms']} ms, model {answer['model']}")

    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write(f"### Deployed `{sha[:7]}`\n\n{host}\n\n")
            fh.write(f"Smoke test passed: answered in {answer['latency_ms']} ms, cited {cited}.\n")


if __name__ == "__main__":
    main()
