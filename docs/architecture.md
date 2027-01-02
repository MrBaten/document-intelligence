# Architecture

```mermaid
flowchart LR
    user([User]) --> web[Next.js]
    web -->|/api/v1| api[FastAPI]
    api --> db[(PostgreSQL<br/>pgvector)]
    api --> files[(File storage)]
    api -->|jobs| redis[(Redis)]
    redis --> cpu[CPU workers<br/>read, validate, index]
    redis --> llm[LLM workers<br/>extract]
    beat[Scheduler] -->|restart stalled jobs| redis
    cpu --> db
    cpu --> files
    llm --> db
    llm --> files
    llm -->|page images and text| or[OpenRouter]
```

## What happens to a document

```mermaid
flowchart TD
    up[Upload] --> check{Type, size and<br/>content valid?}
    check -->|no| reject[Rejected with a reason]
    check -->|yes| read[Read in batches of up to 20 pages]
    read --> kind{Page}
    kind -->|digital| text[Text layer]
    kind -->|scan or photo| ocr[Clean up and OCR]
    kind -->|spreadsheet| cells[Cells]
    text --> group[Group pages into invoices]
    ocr --> group
    group --> model[LLM reads text or page image]
    cells --> map[Match columns, copy values]
    model --> evidence[Check every value against the page]
    evidence --> rules[Validation and duplicates]
    map --> rules
    rules --> index[Search index]
    index --> done{Any open issue?}
    done -->|yes| review[Needs review]
    done -->|no| completed[Completed]
```

### Reading

Each page is handled on its own, so a PDF can mix digital and scanned pages. The text layer is
used if it is usable; otherwise the page is rendered, cleaned up (rotation, skew, shadows, noise,
small text) and read by Tesseract. A page that is damaged, or that hangs the parser, is skipped and
reported. The other pages continue.

### Extraction

The model returns each field with the exact text it was copied from and the page number. Code then
checks that this text is on the page and that the value can be read from it. For scans the model
reads the page image while the check uses the OCR text, so two independent readings have to agree.
On the tuning documents this raised exact line items from 80% to 99% compared with sending OCR text
to the model.

An amount that OCR missed is still accepted if the arithmetic proves it: quantity times price is the
amount, and the lines add up to the confirmed subtotal.

For spreadsheets code copies the cells. Known column names are matched from a list; amount columns
can also be found because subtotal plus tax equals the total. The model is only asked about names
that remain, and about forms.

### Validation

Missing fields, impossible or ambiguous dates, unknown currencies, line totals, sums, grand total,
and duplicates. A register that lists an invoice is not a second invoice, so spreadsheets are only
checked against spreadsheets, and PDFs and images against each other. An invoice needs review if it has an error or a value that is not confirmed. A
reviewer can correct a value, confirm it, or accept an issue, for example a total that really is
printed wrong. The first extraction is kept unchanged, and every correction is recorded.

### Questions

The AI model never sees an invoice here and never returns a figure. It turns the question into a
lookup with fixed choices: what to add up, how to group it, which filters. Code checks the lookup: a
name to filter by must appear in the question, and a date or amount that cannot be read makes the
model try once more. If the lookup cannot be used, the page says so instead of leaving a filter out.
The database does the arithmetic, and the page shows what was looked up and the invoices behind it.
Amounts in different currencies cannot be compared, so the page shows one currency at a time.

The dashboard uses the same totals. An invoice that is stored twice, or as a PDF and in a register,
counts once.

## Reliability

- Pages and invoices are stored as they finish. A retry continues from there.
- Every step can run twice without harm. A document changes stage under a row lock, so each stage
  starts once.
- Each run has an attempt number. Late messages from an older run are ignored.
- Temporary AI errors are retried with growing pauses. A failure of one invoice does not stop the
  others.
- A scheduler restarts documents whose worker died, up to three times.

Tested by killing both workers during a 1000-page document: see [test results](test-results.md).

## Security

- Argon2 password hashes; sessions in an httpOnly, SameSite=Strict cookie that logout revokes.
- Origin check on requests that change data; login attempts limited per account.
- The session is checked before an upload is read. Size, page, pixel and unpacked-size limits.
- File type decided by content. Generated storage names. Files with macros are refused.
- Document text is untrusted: it is delimited with random tags, the model has no tools, and its
  answer has to match a schema and the page.
- OpenRouter is told to use only providers that keep no data (`zdr`).
- CSV and Excel exports neutralise formulas. Questions are limited per user and minute. Containers run without root, and only on localhost by default.
  Set `COOKIE_SECURE=true` behind HTTPS.

## Scaling

The two worker types scale separately, because OCR needs processors and the LLM step mostly waits:
`docker compose up --scale worker-cpu=4`. On several machines the file storage has to move from the
Docker volume to shared or object storage; only `app/core/storage.py` and the callers of
`stored_path` would change.

## Decisions

| Choice | Instead of | Why |
|---|---|---|
| Python for API and workers | NestJS and BullMQ | OCR, pandas and the API share one language and one set of types |
| Celery with two queues | One queue | Slow AI calls never hold up OCR |
| PostgreSQL with pgvector | A separate vector database | One store; filters and vector search work in one query |
| Tesseract | A cloud OCR service | Runs locally and reports confidence per word |
| Qwen4 35B through OpenRouter | Claude Haiku 5.5 and others | About the same accuracy and speed for roughly a third of the cost; see the evaluation report |
| A lookup chosen by the model | SQL or an answer written by the model | It cannot invent a figure, change data or read other tables |
| Local embedding model | An embedding API | No cost per call, and search text stays on the server |
| Embedding words without numbers | Embedding the full text | Indexing small files took 25 to 40 s with it, 2 to 5 s without; keyword search covers numbers |
| Polling every 2 s | WebSockets | Simpler, and enough for progress that changes every few seconds |
