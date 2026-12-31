import json
from typing import Any

import httpx

from app.schemas.pipeline import PageContent, ReadMethod

URL = "https://openrouter.test/api/v1/chat/completions"
EMPTY = {"value": None, "evidence": None, "page": None}
FIELD_NAMES = (
    "invoice_number",
    "invoice_date",
    "supplier_name",
    "customer_name",
    "currency",
    "subtotal",
    "tax",
    "discount",
    "shipping",
    "total",
)


def answer(content: Any, *, finish_reason: str = "stop", **message: Any) -> httpx.Response:
    text = content if isinstance(content, str) or content is None else json.dumps(content)
    return httpx.Response(
        200,
        json={
            "model": "served/model",
            "choices": [
                {
                    "finish_reason": finish_reason,
                    "message": {"role": "assistant", "content": text, **message},
                }
            ],
            "usage": {"prompt_tokens": 100, "completion_tokens": 20, "cost": 0.00125},
        },
    )


def failure(status: int, *, headers: dict[str, str] | None = None, **metadata: Any):
    body = {"error": {"code": status, "message": "upstream text", "metadata": metadata}}
    return httpx.Response(status, json=body, headers=headers)


def field(value: str | None, evidence: str | None = None, page: int | None = 1) -> dict[str, Any]:
    return {"value": value, "evidence": evidence or value, "page": page}


def item(evidence: str, page: int = 1, **values: str | None) -> dict[str, Any]:
    names = ("description", "quantity", "unit_price", "amount")
    return {name: values.get(name) for name in names} | {"evidence": evidence, "page": page}


def header_reply(**fields: Any) -> dict[str, Any]:
    return {name: fields.get(name, EMPTY) for name in FIELD_NAMES}


def invoice_reply(*lines: dict[str, Any], **fields: Any) -> dict[str, Any]:
    return header_reply(**fields) | {"line_items": list(lines)}


def digital(number: int, text: str) -> PageContent:
    return PageContent(page_number=number, method=ReadMethod.DIGITAL, text=text)


def scanned(number: int, text: str, confidence: float, **extra: Any) -> PageContent:
    return PageContent(
        page_number=number, method=ReadMethod.OCR, text=text, confidence=confidence, **extra
    )
