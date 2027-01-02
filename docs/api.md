# API

Base path `/api/v1`. Bodies are JSON unless noted. Shapes are defined in
`backend/app/schemas/api.py` and `insights.py`; the running server serves OpenAPI docs at `/docs`.

Authentication is an httpOnly `session` cookie set by login. Errors are
`{"detail": "message"}`; request validation errors (422) carry a list in `detail`.
Amounts are strings, dates are `YYYY-MM-DD`, timestamps are ISO 8601 with a zone.

| Method and path | Request | Response |
|---|---|---|
| `POST /auth/login` | `LoginRequest` | `UserOut`, sets cookie. 401, 429 |
| `POST /auth/logout` | | 204 |
| `GET /auth/me` | | `UserOut`. 401 |
| `POST /documents` | multipart, repeated `files` | 202 `UploadResult`. 413, 429 |
| `GET /documents` | `status`, `q` (filename), `limit`=50, `offset` | `ListPage[DocumentOut]`, newest first |
| `GET /documents/{id}` | | `DocumentOut` |
| `DELETE /documents/{id}` | | 204. 409 while processing |
| `GET /documents/{id}/status` | | `DocumentOut` |
| `GET /documents/{id}/pages/{n}` | | `PageOut` |
| `GET /documents/{id}/pages/{n}/image` | | `image/jpeg`. 404 for spreadsheets |
| `GET /documents/{id}/history` | | `EventOut[]`, oldest first |
| `POST /documents/{id}/reprocess` | `from_start`=false | 202 `DocumentOut`. 409 while queued or processing, or if there is nothing to retry |
| `GET /invoices` | `document_id`, `needs_review`, filters below, `limit`, `offset` | `ListPage[InvoiceSummary]` |
| `GET /invoices/{id}` | | `InvoiceDetail` |
| `GET /invoices/{id}/neighbours` | | `ReviewNeighbours`: the invoices before and after this one in the list with `needs_review=true` |
| `PATCH /invoices/{id}` | `InvoicePatch` | `InvoiceDetail`. 409 if `version` is stale |
| `GET /invoices/export` | `format`=`csv` or `xlsx`, same filters as the list | `text/csv`, or an Excel file with the sheets Invoices and Line items |
| `GET /dashboard` | | `Dashboard`: counts, totals by currency, supplier and month, open problems |
| `POST /questions` | `QuestionRequest` | `Answer`. 429, 503 if the AI service fails |
| `GET /search` | `q`, `mode`=`keyword`, `semantic` or `hybrid`, filters below, `limit`=20 | `SearchHit[]` |
| `POST /reconciliations` | `ReconciliationRequest` | 201 `ReconciliationOut`. 409 if a document is not finished |
| `GET /reconciliations/{id}` | | `ReconciliationOut` |
| `GET /health` | | `{"status": "ok"}` or 503. No login |
| `GET /metrics` | | document counts by status, average processing time |

Filters: `supplier`, `customer`, `invoice_number`, `currency`, `date_from`, `date_to`,
`total_min`, `total_max`.

Document `status` moves `queued` -> `processing` -> `completed`, `needs_review` or `failed`.
`stage` is `read`, `extract`, `validate` or `index`.

`POST /documents` accepts up to 256 MB in one request, 200 MB per file and 50 files.

`reprocess` continues a failed document, or extracts again only the invoices that failed.
Finished pages and invoices are kept. With `from_start=true` all invoices and corrections of
the document are deleted first.

For an invoice that does not need review, `neighbours` has no `previous` and no `position`, and
`next` is the first invoice that does.

A field sent in `PATCH /invoices/{id}` counts as confirmed, even if its value is unchanged.
`accepted_issues` replaces the list of issue keys the user accepts. An accepted issue no longer
forces review. Its key changes with its numbers, so a new problem is never hidden.

In `/dashboard` and `/questions` an invoice that is stored several times counts once: same supplier,
number and year. Amounts of different currencies are never added. `answered` is false if a question
cannot be answered from the invoice fields; `understood` says in words what was looked up.
`parts` holds one answer for each currency, the one with the most invoices first.

Comparisons keep the values the invoices had when they were compared.

Logging out ends all sessions of the user.
