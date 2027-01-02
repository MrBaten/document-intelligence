# Document Intelligence System

Reads invoices and receipts from PDF, JPG, PNG, TIFF, XLSX, XLS and CSV files, extracts the
fields as structured data, checks them, and makes them searchable through an API and a web
interface. Two documents can be compared invoice by invoice (PDF with PDF, or PDF with Excel).
A dashboard adds up the spending, the invoices can be downloaded as an Excel file, and questions such
as "Which supplier cost us the most in March?" are answered with the invoices behind the figure.

The guiding rule is that a value is never invented: a missing value stays empty, and a value
that cannot be confirmed against the document goes to a person for review.

## Run it

### With Docker

You need Docker with Compose, about 8 GB of memory for it, and an
[OpenRouter](https://openrouter.ai/keys) API key.

```bash
cp .env.example .env
```

Fill in the empty values in `.env`. `openssl rand -hex 32` gives a good `SECRET_KEY`;
`POSTGRES_PASSWORD` and `ADMIN_PASSWORD` are yours to choose. Then:

```bash
docker compose up --build
```

### On a Mac without Docker

You need [Homebrew](https://brew.sh) and the same API key. The script installs PostgreSQL, Redis,
Tesseract, uv and Node, creates `.env` with new passwords, and starts everything:

```bash
./run-local.sh
```

Put the API key into `.env` and start the script again. It uses the same ports as Docker, so only one
of the two can run at a time.

### Use it

- Web interface: http://localhost:3000. Sign in with `ADMIN_EMAIL` and `ADMIN_PASSWORD`.
- API documentation: http://localhost:8080/docs

Files to try are in `evaluation/dataset/synthetic/test`. Without an API key, spreadsheets with
common column names still work; PDFs and images need the key.

## Results

Measured on 84 generated documents (225 invoices) that were kept apart during development.

| Measure | First run, unseen documents | After fixing what it showed | Current model |
|---|---|---|---|
| Model | Claude Haiku 5.5 | Claude Haiku 5.5 | Qwen4 35B |
| Printed header values read correctly | 94.4% | 98.2% | 98.5% |
| Line items, recall | 98.0% | 97.7% | 98.0% |
| Empty fields filled with an invented value | 1 of 459 | 1 of 459 | 1 of 462 |
| Wrong or invented values that were flagged for review | 4 of 5 | 6 of 6 | 8 of 8 |
| Invalid files refused | 6 of 6 | 6 of 6 | 6 of 6 |
| AI cost per document | $0.0017 | $0.0018 | $0.0007 |

Only the first column is a result on unseen data. Accuracy was not measured on real documents,
which will be harder. See the [evaluation report](docs/evaluation-report.md).

## Documents

- [Architecture and design decisions](docs/architecture.md)
- [Database schema](docs/database-schema.md)
- [API](docs/api.md)
- [Evaluation report](docs/evaluation-report.md)
- [Test results](docs/test-results.md)
- [AI prompts and AI-assisted development](AI_USAGE.md)

## Layout

```
backend/app/ingestion       file checks, PDF text, OCR, spreadsheets
backend/app/extraction      page grouping, prompts, LLM client, evidence checks
backend/app/validation      rules, duplicates
backend/app/reconciliation  comparing two documents
backend/app/search          indexing, keyword and semantic search
backend/app/insights        dashboard, questions, Excel file
backend/app/workers         background pipeline
backend/app/api             REST endpoints
frontend/src                web interface
evaluation                  labelled dataset, metrics, results
```

## Develop and test

Needs Python 3.12 with [uv](https://docs.astral.sh/uv/), Node 24 and Tesseract. The integration
tests use a separate database on the Compose PostgreSQL.

```bash
docker compose up -d db redis
```

```bash
cd backend && uv sync && uv run pytest
```

```bash
cd backend && uv run pytest ../evaluation/tests
```

```bash
cd frontend && npm ci && npm test
```

`docker compose up --build` picks up every change. To rebuild only the backend, build `migrate`; the
other backend services use its image, so `docker compose build api` builds nothing:

```bash
docker compose build migrate && docker compose up -d
```

To repeat the evaluation against a running system (it costs about $0.05 in AI calls), set
`EVAL_EMAIL` and `EVAL_PASSWORD` to your login and run:

```bash
cd backend && uv run python ../evaluation/run_eval.py --split test --run-name my-run
```

## Known limits

- Questions can only use the stored invoice fields, not products, payments or due dates. The page
  shows what was looked up, because the AI can misunderstand a question.
- Amounts are never converted, so each currency has its own total.
- An Excel file of 50,000 invoices with 250,000 lines takes about 23 s to create.
- Several invoices on one page are read as one. The page is sent to review, but the other
  invoices have to be entered by hand.
- A bare `$` or `Rs.` does not say which currency it is. The field stays empty and goes to review.
- Values on pages that OCR can hardly read always go to review, even if the model read them well.
- Photos taken at more than about 15 degrees of tilt are not straightened. OCR can lose numbers on
  photos taken from the side; those values then go to review.
- An invoice that arrives both as a PDF and in a spreadsheet is not reported as a duplicate.
  Comparing the two documents finds it.
- Excel formulas without a saved result are read as empty cells.
- If the AI service fails in the middle of a very long invoice, that invoice starts again from
  its beginning. Finished invoices are kept.
- OCR is set up for English and other Latin text. Set `OCR_LANGUAGES` and install the matching
  Tesseract language for others.
- Large files are not held back for small ones: a small file uploaded right after a long scan can
  wait several minutes. More workers shorten this; a separate queue for large files would solve it.
- The invoice list reads more than it needs once there are tens of thousands of invoices. An index
  on the upload time, with a change to the filtered query, is the next step.
- There is one kind of user. Roles and separate companies are not implemented.
