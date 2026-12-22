"""A minimal client for OpenAI-compatible chat completion APIs (Groq, Gemini, OpenAI, ...).

We only need one call: "here is a system prompt, a user prompt and a JSON schema; give me
JSON that matches it". Keeping that behind the ``LLMClient`` protocol means tests use a fake,
and switching provider is a config change (base URL + model), not a code change.
"""

import json
import logging
import time
from typing import Any, Protocol

import httpx

RETRIES = 3
RETRYABLE_STATUS = {429, 500, 502, 503, 504}
MAX_RETRY_WAIT_SECONDS = 10.0


logger = logging.getLogger(__name__)


class LLMError(RuntimeError):
    """The LLM call failed or returned something unusable."""

    def __init__(
        self,
        message: str,
        status: int | None = None,
        retry_after: float | None = None,
        code: str | None = None,
    ) -> None:
        super().__init__(message)
        self.status = status  # upstream HTTP status, if there was a response
        self.retry_after = retry_after  # seconds, when the provider said when to retry
        self.code = code  # provider error code, e.g. "json_validate_failed"


# Groq sometimes fails strict decoding with this code (often with an empty generation).
SCHEMA_FAILURE = "json_validate_failed"


class LLMClient(Protocol):
    """Anything that can return schema-shaped JSON for a prompt."""

    model: str

    def complete_json(self, system: str, user: str, schema: dict[str, Any]) -> dict[str, Any]: ...


def _retry_wait(response: httpx.Response | None, attempt: int) -> float:
    """Honour Retry-After when the server sends it, else exponential backoff (1, 2, 4 s)."""
    if response is not None:
        header = response.headers.get("retry-after")
        if header:
            try:
                return min(float(header), MAX_RETRY_WAIT_SECONDS)
            except ValueError:
                pass
    return float(2 ** (attempt - 1))


class OpenAICompatibleClient:
    """Calls ``POST {base_url}/chat/completions`` with a strict JSON schema."""

    def __init__(
        self,
        api_key: str,
        model: str,
        base_url: str,
        reasoning_effort: str | None = None,
        timeout: float = 30.0,
        transport: httpx.BaseTransport | None = None,
        sleep: Any = time.sleep,
    ) -> None:
        self.model = model
        self._reasoning_effort = reasoning_effort
        self._sleep = sleep
        self._http = httpx.Client(
            base_url=base_url.rstrip("/") + "/",
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=timeout,
            transport=transport,
        )

    def _payload(
        self, system: str, user: str, schema: dict[str, Any], strict: bool = True
    ) -> dict[str, Any]:
        if strict:
            response_format: dict[str, Any] = {
                "type": "json_schema",
                "json_schema": {"name": "answer", "strict": True, "schema": schema},
            }
        else:  # JSON mode: valid JSON, but the schema is only a request in the prompt
            response_format = {"type": "json_object"}
            system = f"{system}\nReturn only a JSON object matching this JSON schema:\n" + (
                json.dumps(schema)
            )
        payload: dict[str, Any] = {
            "model": self.model,
            "temperature": 0,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "response_format": response_format,
        }
        if self._reasoning_effort:
            payload["reasoning_effort"] = self._reasoning_effort
        return payload

    def complete_json(self, system: str, user: str, schema: dict[str, Any]) -> dict[str, Any]:
        """Strict schema first. If the provider's strict decoding fails, try strict once more,
        then fall back to JSON mode. The caller validates the result in every case."""
        for strict in (True, True, False):
            try:
                return self._send(self._payload(system, user, schema, strict=strict))
            except LLMError as exc:
                if exc.code != SCHEMA_FAILURE or not strict:
                    raise
                logger.warning("LLM strict JSON failed (%s); retrying", exc.code)
        raise AssertionError("unreachable")  # pragma: no cover

    def _send(self, payload: dict[str, Any]) -> dict[str, Any]:
        response: httpx.Response | None = None
        for attempt in range(1, RETRIES + 1):
            try:
                response = self._http.post("chat/completions", json=payload)
            except httpx.TransportError as exc:
                logger.warning("LLM transport error (attempt %d/%d): %s", attempt, RETRIES, exc)
                if attempt == RETRIES:
                    raise LLMError(f"LLM request failed: {exc}") from exc
                self._sleep(_retry_wait(None, attempt))
                continue
            if response.status_code in RETRYABLE_STATUS and attempt < RETRIES:
                wait = _retry_wait(response, attempt)
                logger.warning(
                    "LLM HTTP %d (attempt %d/%d), retrying in %.1fs",
                    response.status_code,
                    attempt,
                    RETRIES,
                    wait,
                )
                self._sleep(wait)
                continue
            break
        assert response is not None  # noqa: S101 - the loop always sets it or raises
        if response.status_code != 200:
            retry_after = _retry_wait(response, RETRIES) if response.status_code == 429 else None
            raise LLMError(
                f"LLM returned HTTP {response.status_code}: {response.text[:300]}",
                status=response.status_code,
                retry_after=retry_after,
                code=_error_code(response),
            )
        try:
            content = response.json()["choices"][0]["message"]["content"]
            data = json.loads(content)
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise LLMError("LLM response was not valid JSON") from exc
        if not isinstance(data, dict):
            raise LLMError("LLM response was not a JSON object")
        return data


def _error_code(response: httpx.Response) -> str | None:
    """``error.code`` from an OpenAI-style error body, if there is one."""
    try:
        code = response.json()["error"]["code"]
    except (KeyError, TypeError, ValueError):
        return None
    return code if isinstance(code, str) else None
