import json
from typing import Any

import httpx
import pytest

from compliance_copilot.llm.client import LLMError, OpenAICompatibleClient

SCHEMA = {"type": "object", "properties": {}, "required": [], "additionalProperties": False}


def ok(content: Any) -> httpx.Response:
    text = content if isinstance(content, str) else json.dumps(content)
    return httpx.Response(200, json={"choices": [{"message": {"content": text}}]})


def make(handler: Any, sleeps: list[float] | None = None, **kwargs: Any) -> OpenAICompatibleClient:
    waits = sleeps if sleeps is not None else []
    return OpenAICompatibleClient(
        api_key="test-key",
        model="test-model",
        base_url="https://llm.test/v1",
        transport=httpx.MockTransport(handler),
        sleep=waits.append,
        **kwargs,
    )


def test_sends_strict_schema_and_returns_json() -> None:
    seen: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["auth"] = request.headers["authorization"]
        seen["body"] = json.loads(request.content)
        return ok({"answer": "yes"})

    client = make(handler, reasoning_effort="low")
    assert client.complete_json("sys", "user", SCHEMA) == {"answer": "yes"}
    assert seen["url"] == "https://llm.test/v1/chat/completions"
    assert seen["auth"] == "Bearer test-key"
    body = seen["body"]
    assert body["model"] == "test-model"
    assert body["response_format"]["json_schema"]["strict"] is True
    assert body["reasoning_effort"] == "low"
    assert [m["role"] for m in body["messages"]] == ["system", "user"]


def test_reasoning_effort_is_optional() -> None:
    seen: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["body"] = json.loads(request.content)
        return ok({})

    make(handler).complete_json("s", "u", SCHEMA)
    assert "reasoning_effort" not in seen["body"]


def test_retries_429_using_retry_after() -> None:
    responses = iter([httpx.Response(429, headers={"retry-after": "3"}), ok({"a": 1})])
    sleeps: list[float] = []
    assert make(lambda _: next(responses), sleeps).complete_json("s", "u", SCHEMA) == {"a": 1}
    assert sleeps == [3.0]


def test_retry_wait_falls_back_to_backoff_on_bad_header() -> None:
    responses = iter([httpx.Response(503, headers={"retry-after": "soon"}), ok({})])
    sleeps: list[float] = []
    make(lambda _: next(responses), sleeps).complete_json("s", "u", SCHEMA)
    assert sleeps == [1.0]


def test_gives_up_after_retries() -> None:
    sleeps: list[float] = []
    client = make(lambda _: httpx.Response(500, text="boom"), sleeps)
    with pytest.raises(LLMError, match="HTTP 500"):
        client.complete_json("s", "u", SCHEMA)
    assert sleeps == [1.0, 2.0]


def test_final_429_carries_retry_after(caplog: pytest.LogCaptureFixture) -> None:
    client = make(lambda _: httpx.Response(429, headers={"retry-after": "4"}, text="slow down"))
    with pytest.raises(LLMError) as info:
        client.complete_json("s", "u", SCHEMA)
    assert info.value.status == 429 and info.value.retry_after == 4.0
    assert "retrying" in caplog.text


def test_client_errors_are_not_retried() -> None:
    sleeps: list[float] = []
    with pytest.raises(LLMError, match="HTTP 400"):
        make(lambda _: httpx.Response(400, text="bad"), sleeps).complete_json("s", "u", SCHEMA)
    assert sleeps == []


def test_transport_errors_are_retried_then_raised() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down", request=request)

    sleeps: list[float] = []
    with pytest.raises(LLMError, match="request failed"):
        make(handler, sleeps).complete_json("s", "u", SCHEMA)
    assert len(sleeps) == 2


@pytest.mark.parametrize("content", ["not json", "[1, 2]"])
def test_rejects_unusable_content(content: str) -> None:
    with pytest.raises(LLMError):
        make(lambda _: ok(content)).complete_json("s", "u", SCHEMA)


def schema_failure() -> httpx.Response:
    body = {"error": {"code": "json_validate_failed", "failed_generation": ""}}
    return httpx.Response(400, json=body)


def test_strict_failure_is_retried_then_falls_back_to_json_mode(
    caplog: pytest.LogCaptureFixture,
) -> None:
    formats: list[str] = []
    responses = iter([schema_failure(), schema_failure(), ok({"answer": "fallback"})])

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        formats.append(body["response_format"]["type"])
        if body["response_format"]["type"] == "json_object":
            assert "JSON schema" in body["messages"][0]["content"]
        return next(responses)

    assert make(handler).complete_json("s", "u", SCHEMA) == {"answer": "fallback"}
    assert formats == ["json_schema", "json_schema", "json_object"]
    assert "strict JSON failed" in caplog.text


def test_strict_retry_can_succeed() -> None:
    responses = iter([schema_failure(), ok({"a": 1})])
    assert make(lambda _: next(responses)).complete_json("s", "u", SCHEMA) == {"a": 1}


def test_json_mode_failure_is_raised() -> None:
    client = make(lambda _: schema_failure())
    with pytest.raises(LLMError) as info:
        client.complete_json("s", "u", SCHEMA)
    assert info.value.code == "json_validate_failed"


def test_error_code_missing_from_plain_text_body() -> None:
    with pytest.raises(LLMError) as info:
        make(lambda _: httpx.Response(400, text="bad")).complete_json("s", "u", SCHEMA)
    assert info.value.code is None
