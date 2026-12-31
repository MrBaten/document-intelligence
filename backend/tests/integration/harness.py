"""Runs documents through the pipeline in one process, with a stand-in for the AI model."""

import io
import re
from collections import deque
from decimal import Decimal

from reportlab.pdfgen.canvas import Canvas

from app.core import storage
from app.db.models import Document
from app.schemas.pipeline import DocumentError, LlmUsage
from app.workers import pipeline

LABELS = {
    "invoice_number": r"Invoice No: (\S+)",
    "invoice_date": r"Date: (\S+)",
    "supplier_name": r"Supplier: (.+)",
    "customer_name": r"Customer: (.+)",
    "currency": r"Total: \S+ (\S+)",
    "subtotal": r"Subtotal: (\S+)",
    "tax": r"Tax: (\S+)",
    "total": r"Total: (\S+)",
}


class FakeClient:
    """Answers from the text it is given, as a perfect model would."""

    def __init__(self):
        self.calls = 0
        self.failures = {}

    def complete(self, *, system, user, reply_type, images=()):
        self.calls += 1
        for text, error in self.failures.items():
            if text in user:
                raise error
        page = int(re.search(r'number="(\d+)"', user)[1])
        reply = {}
        for name in reply_type.model_fields:
            if name == "line_items":
                rows = re.findall(r"Item: (.+?) +(\d+) +([\d.]+) +([\d.]+)", user)
                reply[name] = [
                    {
                        "description": d, "quantity": q, "unit_price": u, "amount": a,
                        "evidence": f"Item: {d} {q} {u} {a}", "page": page,
                    }
                    for d, q, u, a in rows
                ]  # fmt: skip
                continue
            found = re.search(LABELS[name], user) if name in LABELS else None
            reply[name] = {
                "value": found[1] if found else None,
                "evidence": found[0] if found else None,
                "page": page if found else None,
            }
        usage = LlmUsage(
            model="test/model", prompt_tokens=100, completion_tokens=20, cost_usd=Decimal("0.001")
        )
        return reply_type.model_validate(reply), usage


class Queue:
    def __init__(self, client):
        self.client = client
        self.messages = deque()
        self.copies = 1
        self.drop = set()

    def send(self, name, document_id, attempt, *args):
        if name not in self.drop:
            self.messages.extend([(name, document_id, attempt, *args)] * self.copies)

    def run(self):
        steps = {
            "read_batch": pipeline.read_batch,
            "plan_extraction": pipeline.plan_extraction,
            "extract_segment": lambda *a: pipeline.extract_segment(*a, self.client),
            "extract_sheets": lambda *a: pipeline.extract_sheets(*a, None),
            "finish_document": pipeline.finish,
        }
        while self.messages:
            name, *args = self.messages.popleft()
            self.attempt(steps[name], *args)

    def attempt(self, step, document_id, attempt, *args):
        try:
            step(document_id, attempt, *args)
        except DocumentError as error:
            pipeline.fail_document(document_id, attempt, error)

    def process(self, document):
        self.attempt(pipeline.start, document.id, document.attempt)
        self.run()


def invoice_lines(number, total="120.00", supplier="Northwind Traders"):
    return [
        "INVOICE", f"Supplier: {supplier}", "Customer: Contoso Retail", f"Invoice No: {number}",
        "Date: 2026-03-14", "Item: Steel bolts 10 10.00 100.00",
        "Subtotal: 100.00", "Tax: 20.00", f"Total: {total} EUR",
    ]  # fmt: skip


def pdf(*pages):
    buffer = io.BytesIO()
    canvas = Canvas(buffer)
    for lines in pages:
        for row, line in enumerate(lines):
            canvas.drawString(72, 760 - row * 18, line)
        canvas.showPage()
    canvas.save()
    return buffer.getvalue()


def add_document(db, content, file_type="pdf", filename="a.pdf"):
    name, size, digest = storage.save_upload(io.BytesIO(content))
    document = Document(
        filename=filename, stored_name=name, file_type=file_type, size_bytes=size, sha256=digest
    )
    db.add(document)
    db.commit()
    return document
