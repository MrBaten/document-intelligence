"""Client for OpenRouter chat completions with schema-checked JSON replies."""

import base64
import json
import logging
import random
import re
import time
from collections.abc import Sequence
from datetime import UTC, datetime
from decimal import Decimal
from email.utils import parsedate_to_datetime
from typing import Any, Self

import httpx
from pydantic import BaseModel, SecretStr, ValidationError

from app.core.config import Settings, get_settings
from app.schemas.pipeline import DocumentError, LlmUsage

logger = logging.getLogger(__name__)

MAX_OUTPUT_TOKENS = 16_000
# A longer wait would hold a worker thread; the job is retried later instead.
MAX_WAIT_SECONDS = 60.0
_CONNECT_TIMEOUT_SECONDS = 10.0
_RETRY_STATUSES = frozenset({408, 429})


class LlmError(DocumentError):
    """`transient` errors may succeed if the same job runs again later."""

    def __init__(
        self, code: str, message: str, *, transient: bool = False, usage: LlmUsage | None = None
    ) -> None:
        super().__init__(code, message)
        self.transient = transient
        # Tokens already paid for when the call failed.
        self.usage = usage


def add_usage(first: LlmUsage, second: LlmUsage) -> LlmUsage:
    models = dict.fromkeys([*first.model.split(", "), *second.model.split(", ")])
    return LlmUsage(
        model=", ".join(model for model in models if model),
        prompt_tokens=first.prompt_tokens + second.prompt_tokens,
        completion_tokens=first.completion_tokens + second.completion_tokens,
        cost_usd=first.cost_usd + second.cost_usd,
        duration_ms=first.duration_ms + second.duration_ms,
    )


class LlmClient:
    """Safe to share between threads: it keeps no state between calls."""

    def __init__(self, settings: Settings | None = None) -> None:
        self._settings = settings or get_settings()
        self._http = httpx.Client(
            timeout=httpx.Timeout(
                self._settings.llm_timeout_seconds, connect=_CONNECT_TIMEOUT_SECONDS
            )
        )

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def close(self) -> None:
        self._http.close()

    def complete[T: BaseModel](
        self, *, system: str, user: str, reply_type: type[T], images: Sequence[bytes] = ()
    ) -> tuple[T, LlmUsage]:
        """Returns a reply that passed `reply_type` validation, and what it cost.

        An invalid reply is sent back once with the validation errors.
        """
        model, api_key = self._access(vision=bool(images))
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": system},
            {"role": "user", "content": _user_content(user, images)},
        ]
        usage = LlmUsage(model=model)
        for attempt in range(2):
            try:
                content, call_usage = self._send(model, api_key, messages, reply_type)
            except LlmError as error:
                error.usage = add_usage(usage, error.usage) if error.usage else usage
                raise
            usage = add_usage(usage, call_usage)
            try:
                return reply_type.model_validate_json(_strip_fence(content)), usage
            except ValidationError as error:
                problems = _describe(error)
            logger.warning("LLM reply failed validation, attempt %d", attempt + 1)
            messages += [
                {"role": "assistant", "content": content},
                {
                    "role": "user",
                    "content": "That reply does not match the required JSON schema. "
                    f"Send the whole corrected JSON object only.\n{problems}",
                },
            ]
        raise LlmError(
            "llm_invalid_response",
            "The AI model returned data in the wrong format twice.",
            usage=usage,
        )

    def _access(self, *, vision: bool) -> tuple[str, SecretStr]:
        settings = self._settings
        api_key = settings.openrouter_api_key
        if api_key is None or not api_key.get_secret_value().strip():
            raise LlmError("llm_not_configured", "No OpenRouter API key is configured.")
        model = settings.llm_vision_model if vision else settings.llm_model
        if not model:
            name = "LLM_VISION_MODEL" if vision else "LLM_MODEL"
            raise LlmError("llm_not_configured", f"No AI model is configured. Set {name}.")
        return model, api_key

    def _send(
        self,
        model: str,
        api_key: SecretStr,
        messages: list[dict[str, Any]],
        reply_type: type[BaseModel],
    ) -> tuple[str, LlmUsage]:
        payload = {
            "model": model,
            "messages": messages,
            "max_tokens": MAX_OUTPUT_TOKENS,
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": reply_type.__name__,
                    "strict": True,
                    "schema": strict_schema(reply_type),
                },
            },
            "provider": {"zdr": True, "require_parameters": True},
        }
        headers = {"Authorization": f"Bearer {api_key.get_secret_value()}"}
        usage = LlmUsage(model=model)
        retries = self._settings.llm_max_retries
        for attempt in range(retries + 1):
            started = time.monotonic()
            wait: float | None = None
            try:
                status, response_headers, body = self._post(payload, headers)
            except httpx.TimeoutException:
                error = LlmError(
                    "llm_unavailable", "The AI model took too long to answer.", transient=True
                )
            except httpx.RequestError:
                error = LlmError(
                    "llm_unavailable", "The AI service could not be reached.", transient=True
                )
            else:
                call_usage = _read_usage(model, body, started)
                usage = add_usage(usage, call_usage)
                try:
                    return _read_content(status, body), usage
                except LlmError as failure:
                    error = failure
                wait = _retry_after(response_headers)
                if response_headers.get("x-should-retry") == "false" or not _may_retry(error):
                    error.usage = usage
                    raise error
            if attempt == retries or (wait is not None and wait > MAX_WAIT_SECONDS):
                error.usage = usage
                raise error
            if wait is None:
                wait = 2**attempt * random.uniform(0.75, 1.25)  # noqa: S311
            logger.warning("LLM call failed (%s), retrying in %.1f s", error.code, wait)
            time.sleep(min(wait, MAX_WAIT_SECONDS))
        raise AssertionError("unreachable")

    def _post(
        self, payload: dict[str, Any], headers: dict[str, str]
    ) -> tuple[int, httpx.Headers, Any]:
        """OpenRouter keeps slow calls alive by sending whitespace, which resets the read
        timeout, so the whole call is timed here."""
        url = f"{self._settings.openrouter_base_url.rstrip('/')}/chat/completions"
        deadline = time.monotonic() + self._settings.llm_timeout_seconds
        chunks = []
        with self._http.stream("POST", url, json=payload, headers=headers) as response:
            for chunk in response.iter_bytes():
                chunks.append(chunk)
                if time.monotonic() > deadline:
                    raise httpx.ReadTimeout("deadline exceeded")
        try:
            body = json.loads(b"".join(chunks), parse_float=Decimal)
        except ValueError:
            body = None
        return response.status_code, response.headers, body


class _RejectedCall(LlmError):
    """The failure is final for this call, even if a later job may succeed."""


def _may_retry(error: LlmError) -> bool:
    return error.transient and not isinstance(error, _RejectedCall)


def _user_content(text: str, images: Sequence[bytes]) -> str | list[dict[str, Any]]:
    if not images:
        return text
    parts: list[dict[str, Any]] = [{"type": "text", "text": text}]
    for image in images:
        encoded = base64.b64encode(image).decode()
        parts.append(
            {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{encoded}"}}
        )
    return parts


def strict_schema(reply_type: type[BaseModel]) -> dict[str, Any]:
    """The model's JSON schema with references written out, as some providers reject them."""
    schema = reply_type.model_json_schema()
    definitions = schema.pop("$defs", {})

    def expand(node: Any) -> Any:
        if isinstance(node, list):
            return [expand(item) for item in node]
        if not isinstance(node, dict):
            return node
        if "$ref" in node:
            return expand(definitions[node["$ref"].rsplit("/", 1)[-1]])
        result = {}
        for name, value in node.items():
            if name == "properties":
                result[name] = {key: expand(item) for key, item in value.items()}
            elif name not in ("title", "default"):
                result[name] = expand(value)
        if "properties" in result:
            result["required"] = list(result["properties"])
            result["additionalProperties"] = False
        return result

    return expand(schema)


def _strip_fence(content: str) -> str:
    match = re.fullmatch(r"\s*```(?:json)?\s*(.*?)\s*```\s*", content, re.DOTALL)
    return match[1] if match else content


def _describe(error: ValidationError) -> str:
    lines = []
    for item in error.errors(include_input=False, include_url=False)[:10]:
        place = ".".join(str(part) for part in item["loc"]) or "reply"
        lines.append(f"- {place}: {item['msg']}")
    return "\n".join(lines)


def _read_usage(model: str, body: Any, started: float) -> LlmUsage:
    usage = body.get("usage") if isinstance(body, dict) else None
    usage = usage if isinstance(usage, dict) else {}
    return LlmUsage(
        model=model,
        prompt_tokens=int(usage.get("prompt_tokens") or 0),
        completion_tokens=int(usage.get("completion_tokens") or 0),
        cost_usd=Decimal(usage.get("cost") or 0),
        duration_ms=round((time.monotonic() - started) * 1000),
    )


def _read_content(status: int, body: Any) -> str:
    """The reply text, or an LlmError. A failed call can also arrive with status 200."""
    body = body if isinstance(body, dict) else {}
    if status != 200 or body.get("error"):
        raise _service_error(status, body.get("error"))
    choices = body.get("choices")
    choice = choices[0] if isinstance(choices, list) and choices else None
    if not isinstance(choice, dict):
        raise _empty_reply()
    if choice.get("error") or choice.get("finish_reason") == "error":
        raise _service_error(502, choice.get("error"))
    message = choice.get("message")
    message = message if isinstance(message, dict) else {}
    if message.get("refusal") or choice.get("finish_reason") == "content_filter":
        raise LlmError("llm_refused", "The AI model refused to read this document.")
    if choice.get("finish_reason") == "length":
        raise LlmError("llm_truncated", "The document has more data than the AI model can return.")
    content = message.get("content")
    if not isinstance(content, str) or not content.strip():
        raise _empty_reply()
    return content


def _empty_reply() -> LlmError:
    return LlmError("llm_invalid_response", "The AI model returned no answer.", transient=True)


def _service_error(status: int, error: Any) -> LlmError:
    error = error if isinstance(error, dict) else {}
    metadata = error.get("metadata")
    metadata = metadata if isinstance(metadata, dict) else {}
    code = error.get("code")
    if status == 200:
        status = code if isinstance(code, int) else 502
    limit = metadata.get("limit_source")
    # The upstream message is not logged because it can quote the request.
    logger.warning("OpenRouter error: status=%s type=%s", status, metadata.get("error_type"))

    if status == 401:
        return LlmError("llm_auth", "The OpenRouter API key was rejected.")
    if status == 402 or limit == "openrouter_key_limit":
        if limit == "openrouter_in_flight_budget":
            message = "Too many AI requests are running for the available OpenRouter credit."
            return _RejectedCall("llm_credits", message, transient=True)
        return LlmError("llm_credits", "The OpenRouter account or key has no credit left.")
    if status == 403:
        if metadata.get("error_type") in ("refusal", "content_policy_violation"):
            return LlmError("llm_refused", "The AI model refused to read this document.")
        return LlmError("llm_forbidden", "OpenRouter did not allow this request.")
    if status in _RETRY_STATUSES or status >= 500:
        return LlmError("llm_unavailable", "The AI service is busy or unavailable.", transient=True)
    if status == 404:
        message = "No provider offers the configured AI model with the required privacy settings."
        return LlmError("llm_model_unavailable", message)
    if status == 413 or metadata.get("error_type") == "context_length_exceeded":
        return LlmError("llm_too_large", "The document is too large for the AI model.")
    return LlmError("llm_request_rejected", "The AI service rejected the request.")


def _retry_after(headers: httpx.Headers) -> float | None:
    value = headers.get("retry-after", "").strip()
    if not value:
        return None
    try:
        seconds = float(value)
    except ValueError:
        try:
            seconds = (parsedate_to_datetime(value) - datetime.now(UTC)).total_seconds()
        except (TypeError, ValueError):
            return None
    return max(0.0, seconds)
