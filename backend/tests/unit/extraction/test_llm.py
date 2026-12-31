import base64
import json
import logging
from decimal import Decimal

import httpx
import pytest
from pydantic import BaseModel

from app.extraction.llm import LlmClient, LlmError, strict_schema
from app.extraction.replies import InvoiceReply
from app.schemas.pipeline import DocumentError
from tests.unit.extraction.helpers import answer, failure


class Answer(BaseModel):
    total: str | None


GOOD = {"total": "5.00"}


def ask(client: LlmClient, **extra):
    return client.complete(system="rules", user="document text", reply_type=Answer, **extra)


def body(route, call: int = -1) -> dict:
    return json.loads(route.calls[call].request.content)


def test_request_and_usage(client, route):
    route.return_value = answer(GOOD)
    reply, usage = ask(client)
    assert reply.total == "5.00"
    assert (usage.model, usage.prompt_tokens, usage.completion_tokens) == ("test/text", 100, 20)
    assert usage.cost_usd == Decimal("0.00125")

    sent = body(route)
    assert sent["model"] == "test/text"
    assert sent["provider"] == {"zdr": True, "require_parameters": True}
    schema = sent["response_format"]["json_schema"]
    assert schema["strict"] is True
    assert schema["schema"]["additionalProperties"] is False
    assert sent["messages"][1] == {"role": "user", "content": "document text"}
    assert route.calls[0].request.headers["authorization"] == "Bearer secret-key"


def test_images_follow_the_text_and_use_the_vision_model(client, route):
    route.return_value = answer(GOOD)
    ask(client, images=[b"one", b"two"])
    sent = body(route)
    parts = sent["messages"][1]["content"]
    assert sent["model"] == "test/vision"
    assert [part["type"] for part in parts] == ["text", "image_url", "image_url"]
    prefix, data = parts[1]["image_url"]["url"].split(",")
    assert prefix == "data:image/jpeg;base64"
    assert base64.b64decode(data) == b"one"


def test_schema_has_no_references_and_every_field_is_required():
    schema = strict_schema(InvoiceReply)
    assert "$ref" not in json.dumps(schema)
    line = schema["properties"]["line_items"]["items"]
    for node in (schema, line, schema["properties"]["total"]):
        assert node["required"] == list(node["properties"])
        assert node["additionalProperties"] is False


def test_invalid_reply_is_sent_back_once_with_the_reason(client, route):
    route.side_effect = [answer("{not json"), answer(GOOD)]
    reply, usage = ask(client)
    assert reply.total == "5.00"
    assert usage.prompt_tokens == 200
    messages = body(route)["messages"]
    assert messages[2] == {"role": "assistant", "content": "{not json"}
    assert "Invalid JSON" in messages[3]["content"]


def test_two_invalid_replies_fail_for_good(client, route):
    route.side_effect = [answer({"total": 5}), answer({"wrong": 1})]
    with pytest.raises(LlmError) as caught:
        ask(client)
    assert (caught.value.code, caught.value.transient) == ("llm_invalid_response", False)
    assert caught.value.usage.cost_usd == Decimal("0.00250")
    assert route.call_count == 2


def test_fenced_json_is_accepted(client, route):
    route.return_value = answer(f"```json\n{json.dumps(GOOD)}\n```")
    assert ask(client)[0].total == "5.00"


@pytest.mark.parametrize("status", [408, 429, 500, 502, 503, 529])
def test_temporary_failures_are_retried(client, route, waits, status):
    route.side_effect = [failure(status), answer(GOOD)]
    assert ask(client)[0].total == "5.00"
    assert len(waits) == 1


def test_waits_get_longer_and_then_give_up(client, route, waits):
    route.return_value = failure(503)
    with pytest.raises(LlmError) as caught:
        ask(client)
    assert (caught.value.code, caught.value.transient) == ("llm_unavailable", True)
    assert route.call_count == 3
    assert waits[1] > waits[0]


def test_timeouts_and_lost_connections(client, route, waits):
    route.side_effect = [httpx.ReadTimeout("slow"), httpx.ConnectError("down"), answer(GOOD)]
    assert ask(client)[0].total == "5.00"

    route.side_effect = httpx.ReadTimeout("slow")
    with pytest.raises(LlmError) as caught:
        ask(client)
    assert (caught.value.code, caught.value.transient) == ("llm_unavailable", True)


def test_whitespace_that_keeps_the_connection_open_does_not_defeat_the_timeout(
    settings, route, waits, monkeypatch
):
    clock = iter(range(0, 10_000, 4))
    monkeypatch.setattr("app.extraction.llm.time.monotonic", lambda: next(clock))

    def drip(request):
        return httpx.Response(200, stream=Drip())

    class Drip(httpx.SyncByteStream):
        def __iter__(self):
            for _ in range(20):
                yield b" "

    route.side_effect = drip
    with LlmClient(settings) as client, pytest.raises(LlmError) as caught:
        ask(client)
    assert caught.value.message == "The AI model took too long to answer."


def test_retry_after_is_honoured(client, route, waits):
    route.side_effect = [failure(429, headers={"Retry-After": "7"}), answer(GOOD)]
    ask(client)
    assert waits == [7]


def test_a_very_long_retry_after_is_left_to_a_later_job(client, route, waits):
    route.return_value = failure(429, headers={"Retry-After": "3600"})
    with pytest.raises(LlmError) as caught:
        ask(client)
    assert caught.value.transient
    assert route.call_count == 1
    assert waits == []


@pytest.mark.parametrize(
    ("status", "code"),
    [
        (400, "llm_request_rejected"),
        (401, "llm_auth"),
        (402, "llm_credits"),
        (403, "llm_forbidden"),
        (404, "llm_model_unavailable"),
        (413, "llm_too_large"),
    ],
)
def test_permanent_failures_are_not_retried(client, route, waits, status, code):
    route.return_value = failure(status)
    with pytest.raises(DocumentError) as caught:
        ask(client)
    assert (caught.value.code, caught.value.transient) == (code, False)
    assert route.call_count == 1


def test_credit_held_by_running_requests_can_be_tried_later(client, route):
    route.return_value = failure(402, limit_source="openrouter_in_flight_budget")
    with pytest.raises(LlmError) as caught:
        ask(client)
    assert (caught.value.code, caught.value.transient) == ("llm_credits", True)
    assert route.call_count == 1


def test_error_inside_a_200_response(client, route, waits):
    overloaded = httpx.Response(200, json={"error": {"code": 502, "message": "x"}})
    route.side_effect = [overloaded, answer(GOOD)]
    assert ask(client)[0].total == "5.00"

    route.side_effect = [httpx.Response(200, json={"error": {"code": 402, "message": "x"}})]
    with pytest.raises(LlmError) as caught:
        ask(client)
    assert caught.value.code == "llm_credits"


def test_provider_error_in_the_middle_of_a_reply_is_retried(client, route, waits):
    route.side_effect = [answer('{"tot', finish_reason="error"), answer(GOOD)]
    assert ask(client)[0].total == "5.00"


@pytest.mark.parametrize(
    "empty",
    [
        answer(""),
        answer(None),
        httpx.Response(200, json={"choices": []}),
        httpx.Response(200, text="<html>"),
    ],
)
def test_empty_replies_are_retried(client, route, waits, empty):
    route.side_effect = [empty, answer(GOOD)]
    assert ask(client)[0].total == "5.00"


def test_truncated_reply_is_reported_even_if_it_is_valid_json(client, route):
    route.return_value = answer(GOOD, finish_reason="length")
    with pytest.raises(LlmError) as caught:
        ask(client)
    assert caught.value.code == "llm_truncated"
    assert caught.value.usage.completion_tokens == 20


@pytest.mark.parametrize(
    "refusal", [answer(None, refusal="I can't"), answer("", finish_reason="content_filter")]
)
def test_refusals_are_final(client, route, refusal):
    route.return_value = refusal
    with pytest.raises(LlmError) as caught:
        ask(client)
    assert (caught.value.code, caught.value.transient) == ("llm_refused", False)
    assert route.call_count == 1


@pytest.mark.parametrize(
    ("change", "images"),
    [
        ({"openrouter_api_key": None}, []),
        ({"llm_model": ""}, []),
        ({"llm_vision_model": ""}, [b"jpeg"]),
    ],
)
def test_missing_configuration(settings, route, change, images):
    with LlmClient(settings.model_copy(update=change)) as client, pytest.raises(LlmError) as caught:
        ask(client, images=images)
    assert caught.value.code == "llm_not_configured"
    assert not route.called


def test_logs_hold_neither_the_document_nor_the_key(client, route, waits, caplog):
    route.side_effect = [failure(500), answer("document text"), answer("document text")]
    with caplog.at_level(logging.DEBUG), pytest.raises(LlmError) as caught:
        ask(client)
    assert caplog.records
    for text in (caplog.text, caught.value.message):
        assert "document text" not in text
        assert "secret-key" not in text
        assert "upstream text" not in text
