# Test results

## Automated tests

The tests run on GitHub for every pull request and every change to `main`, on a clean machine with
real PostgreSQL, Redis and Tesseract:
[latest runs](https://github.com/MrBaten/document-intelligence/actions). The AI model is replaced by
fixed answers, so the tests cost nothing.

| Suite | Tests | What it covers |
|---|---|---|
| Backend, unit | 467 | File checks, PDF text, OCR of skewed, noisy and shadowed pages, spreadsheets, extraction, evidence checks, validation, comparison |
| Backend, integration | 157 | API, login, pipeline, search, duplicates, corrections, dashboard, questions and Excel export on a real database |
| Evaluation | 67 | Scoring rules worked out by hand, labels against documents |
| Frontend | 137 | Amounts, corrections, conflicts, uploads, polling, dashboard, questions |
| Whole system | 2 | Starts everything as the README describes, with Docker on Linux and without it on macOS, uploads a file and checks the invoices |

All 828 tests and both system checks pass there. The backend tests run 95% of the backend code. On a
Mac with Tesseract 5.5.6 from Homebrew one OCR test fails: of a page tilted by 20 degrees, that version
skips some text and the page is not marked as hard to read.

Failure cases include corrupted, encrypted, empty and mislabelled files, zip bombs, a damaged page
inside a good PDF, AI timeouts and invalid answers, lost and repeated queue messages, late messages
from an older run, pages that hang the parser, and two people editing the same invoice.

## A document of 1000 pages

A generated PDF with 814 invoices, 304 of its pages scanned, on an 8-core M2 laptop with 16 GB (six
cores and 8 GB for Docker). The AI service was replaced by a stand-in that answers after 3 seconds, so
this shows throughput and reliability, not accuracy.

| Step | Time |
|---|---|
| Reading 1000 pages | 4 min 9 s |
| Extracting the invoices | 2 min 14 s |

All pages were read, 813 invoices were stored, and 812 of the 814 page ranges were exactly right. Two
invoices were joined into one. The page-reading workers used 916 MB at most.

The time for building the search index is not given: other work was running on the laptop. An earlier
version of the system, measured without it, needed 36 s for that step and 10 min 15 s in total.

### Killing the workers

In a separate run both kinds of workers were killed with `docker kill` while they were busy: the
page readers after about 300 pages, the extraction workers after about 200 invoices.

- The document finished by itself, in 12 min 34 s.
- 813 invoices were stored, none twice and none lost.
- 24 AI calls were repeated: the ones in progress when the worker was killed.

For this test the wait before a silent document is restarted was set to 60 seconds instead of 15
minutes.
