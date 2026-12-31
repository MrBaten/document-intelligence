# API

Base path `/api/v1`. Bodies are JSON unless noted. Shapes are defined in
`backend/app/schemas/api.py`; the running server serves OpenAPI docs at `/docs`.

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
| `POST /documents/{id}/reprocess` | `from_start`=false | 202 `DocumentOut`. 409 while queued or processing |
| `GET /invoices` | `document_id`, `needs_review`, filters below, `limit`, `offset` | `ListPage[InvoiceSummary]` |
| `GET /invoices/{id}` | | `InvoiceDetail` |
| `PATCH /invoices/{id}` | `InvoicePatch` | `InvoiceDetail`. 409 if `version` is stale |
| `GET /invoices/export` | same filters as the list | `text/csv` |
| `GET /search` | `q`, `mode`=`keyword`, `semantic` or `hybrid`, filters below, `limit`=20 | `SearchHit[]` |
| `POST /reconciliations` | `ReconciliationRequest` | 201 `ReconciliationOut`. 409 if a document is not finished |
| `GET /reconciliations/{id}` | | `ReconciliationOut` |
| `GET /health` | | `{"status": "ok"}` or 503. No login |
| `GET /metrics` | | document counts by status, average processing time |

Filters: `supplier`, `customer`, `invoice_number`, `currency`, `date_from`, `date_to`,
`total_min`, `total_max`.

Document `status` moves `queued` -> `processing` -> `completed`, `needs_review` or `failed`.
`stage` is `read`, `extract`, `validate` or `index`.
