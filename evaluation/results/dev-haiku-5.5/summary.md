# Evaluation run dev-haiku-5.5

- Dataset: `evaluation/dataset/synthetic`, split `dev`, 42 documents
- Model: anthropic/claude-haiku-5.5
- Commit: `0ca2283722c3ec29494054952acf011385b7a872`
- Started: 2026-12-31T07:00:09+00:00, concurrency 6
- Machine: Darwin arm64, 8 CPUs, Python 3.12.16

## Headline

| Measure | Result |
|---|---|
| Documents processed | 100.0% (39/39), 95% CI 91.0% to 100.0% |
| Invoices found | 100.0% (111/111), 95% CI 96.7% to 100.0% |
| Invoices with every header field right | 88.3% (98/111), 95% CI 81.0% to 93.0% |
| Printed header values read correctly | 98.5% (865/878), 95% CI 97.5% to 99.1% |
| The same, without spreadsheets | 96.2% (330/343), 95% CI 93.6% to 97.8% |
| Empty fields filled with an invented value | 0.0% (0/232), 95% CI 0.0% to 1.6% |
| The same, without spreadsheets | 0.0% (0/77), 95% CI 0.0% to 4.8% |
| Line items, precision | 100.0% (387/387), 95% CI 99.0% to 100.0% |
| Line items, recall | 100.0% (387/387), 95% CI 99.0% to 100.0% |
| Planted problems detected (recall) | 100.0% (6/6), 95% CI 61.0% to 100.0% |
| Wrong values on invoices flagged for review | n/a (n=0) |
| Invalid files refused | 100.0% (3/3), 95% CI 43.9% to 100.0% |

## Header fields

| Field | Correct | Wrong | Missed | Precision | Invented when absent |
|---|---|---|---|---|---|
| all | 98.5% (865/878) | 0.0% (0/878) | 1.5% (13/878) | 100.0% (865/865) | 0.0% (0/232) |
| invoice number | 100.0% (109/109) | 0.0% (0/109) | 0.0% (0/109) | 100.0% (109/109) | 0.0% (0/2) |
| invoice date | 100.0% (110/110) | 0.0% (0/110) | 0.0% (0/110) | 100.0% (110/110) | 0.0% (0/1) |
| supplier name | 100.0% (111/111) | 0.0% (0/111) | 0.0% (0/111) | 100.0% (111/111) | n/a (n=0) |
| customer name | 100.0% (91/91) | 0.0% (0/91) | 0.0% (0/91) | 100.0% (91/91) | 0.0% (0/20) |
| currency | 88.1% (96/109) | 0.0% (0/109) | 11.9% (13/109) | 100.0% (96/96) | 0.0% (0/2) |
| subtotal | 100.0% (108/108) | 0.0% (0/108) | 0.0% (0/108) | 100.0% (108/108) | 0.0% (0/3) |
| tax | 100.0% (111/111) | 0.0% (0/111) | 0.0% (0/111) | 100.0% (111/111) | n/a (n=0) |
| discount | 100.0% (4/4) | 0.0% (0/4) | 0.0% (0/4) | 100.0% (4/4) | 0.0% (0/107) |
| shipping | 100.0% (15/15) | 0.0% (0/15) | 0.0% (0/15) | 100.0% (15/15) | 0.0% (0/96) |
| total | 100.0% (110/110) | 0.0% (0/110) | 0.0% (0/110) | 100.0% (110/110) | 0.0% (0/1) |

Exact string match, including case and punctuation:

- invoice number: 100.0% (109/109)
- supplier name: 100.0% (111/111)
- customer name: 100.0% (91/91)

## Line items

| Rule | Precision | Recall | F1 |
|---|---|---|---|
| Description and numbers | 100.0% (387/387) | 100.0% (387/387) | 1.000 |
| Numbers only | 100.0% (387/387) | 100.0% (387/387) | 1.000 |

## Problems in the documents

| Problem | Precision | Recall | F1 |
|---|---|---|---|
| All planted problems | 100.0% (6/6) | 100.0% (6/6) | 1.000 |
| `line_amount_mismatch` | 100.0% (1/1) | 100.0% (1/1) | 1.000 |
| `line_sum_mismatch` | 100.0% (1/1) | 100.0% (1/1) | 1.000 |
| `total_mismatch` | 100.0% (2/2) | 100.0% (2/2) | 1.000 |
| `date_ambiguous` | 100.0% (1/1) | 100.0% (1/1) | 1.000 |
| `missing_field` | 78.4% (29/37) | 100.0% (29/29) | 0.879 |
| `duplicate` | 100.0% (1/1) | 100.0% (1/1) | 1.000 |

## Review flag

- Invoices flagged: 30.6% (34/111)
- Wrong or invented values that sit on a flagged invoice: n/a (n=0)
- Missed values that sit on a flagged invoice: 100.0% (13/13)
- Flagged invoices whose header fields were all right: 61.8% (21/34)
- Flagged invoices that were right and had no problem to report: 32.4% (11/34)
- Unflagged invoices with at least one wrong field: 0.0% (0/77)

## Time in seconds

| Measure | Median | p95 | n |
|---|---|---|---|
| Processing, per document | 7.48 | 21.28 | 39 |
| Processing, per page | 6.88 | 17.67 | 39 |
| Waiting in the queue | 0.03 | 0.75 | 39 |
| Processing, csv | 0.49 | 2.44 | 3 |
| Processing, digital_pdf | 7.68 | 13.42 | 10 |
| Processing, jpg | 7.41 | 18.45 | 5 |
| Processing, mixed_pdf | 10.98 | 16.39 | 3 |
| Processing, png | 10.53 | 11.65 | 2 |
| Processing, scanned_pdf | 11.47 | 22.17 | 7 |
| Processing, tiff | 20.87 | 26.21 | 3 |
| Processing, xls | 0.67 | 0.80 | 2 |
| Processing, xlsx | 0.74 | 0.96 | 4 |

AI cost: $0.0601 for 39 documents, $0.00154 each.

## By type

| Group | Invoices | Printed values correct | Line item F1 |
|---|---|---|---|
| csv | 25 | 100.0% (200/200) | 1.000 |
| digital_pdf | 13 | 95.3% (101/106) | 1.000 |
| jpg | 5 | 94.7% (36/38) | 1.000 |
| mixed_pdf | 6 | 97.9% (47/48) | 1.000 |
| png | 2 | 93.8% (15/16) | 1.000 |
| scanned_pdf | 9 | 96.1% (74/77) | 1.000 |
| tiff | 7 | 98.3% (57/58) | 1.000 |
| xls | 12 | 100.0% (96/96) | 1.000 |
| xlsx | 32 | 100.0% (239/239) | 1.000 |

## By layout

| Group | Invoices | Printed values correct | Line item F1 |
|---|---|---|---|
| classic | 11 | 94.5% (86/91) | 1.000 |
| flat | 5 | 100.0% (40/40) | 1.000 |
| form | 2 | 100.0% (16/16) | 1.000 |
| ledger | 6 | 98.1% (51/52) | 1.000 |
| letter | 5 | 90.7% (39/43) | 1.000 |
| minimal | 7 | 96.5% (56/58) | 1.000 |
| modern | 7 | 100.0% (60/60) | 1.000 |
| receipt | 6 | 97.4% (38/39) | 1.000 |
| register | 57 | 100.0% (439/439) | n/a |
| two_sheets | 5 | 100.0% (40/40) | 1.000 |

## By image quality

| Group | Invoices | Printed values correct | Line item F1 |
|---|---|---|---|
| clean | 84 | 99.1% (652/658) | 1.000 |
| severity 1 | 12 | 96.8% (92/95) | 1.000 |
| severity 2 | 9 | 95.8% (69/72) | 1.000 |
| severity 3 | 6 | 98.1% (52/53) | 1.000 |

## Documents that did not finish

None.

Invoices reported that do not exist: 1. Right page range: 97.6% (41/42). Invalid files with the expected error code: 100.0% (3/3).
