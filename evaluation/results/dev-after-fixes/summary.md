# Evaluation run dev-after-fixes

- Dataset: `evaluation/dataset/synthetic`, split `dev`, 42 documents
- Model: anthropic/claude-haiku-5.5
- Commit: `7c66e4b57f6ba8b66f5abce47b4b866d7dfb5e02`
- Started: 2026-12-31T07:18:26+00:00, concurrency 6
- Machine: Darwin arm64, 8 CPUs, Python 3.12.16

## Headline

| Measure | Result |
|---|---|
| Documents processed | 100.0% (39/39), 95% CI 91.0% to 100.0% |
| Invoices found | 100.0% (111/111), 95% CI 96.7% to 100.0% |
| Invoices with every header field right | 87.4% (97/111), 95% CI 79.9% to 92.3% |
| Printed header values read correctly | 98.3% (863/878), 95% CI 97.2% to 99.0% |
| The same, without spreadsheets | 95.6% (328/343), 95% CI 92.9% to 97.3% |
| Empty fields filled with an invented value | 0.0% (0/232), 95% CI 0.0% to 1.6% |
| The same, without spreadsheets | 0.0% (0/77), 95% CI 0.0% to 4.8% |
| Line items, precision | 99.7% (386/387), 95% CI 98.6% to 100.0% |
| Line items, recall | 99.7% (386/387), 95% CI 98.6% to 100.0% |
| Planted problems detected (recall) | 100.0% (6/6), 95% CI 61.0% to 100.0% |
| Wrong values on invoices flagged for review | n/a (n=0) |
| Invalid files refused | 100.0% (3/3), 95% CI 43.9% to 100.0% |

## Header fields

| Field | Correct | Wrong | Missed | Precision | Invented when absent |
|---|---|---|---|---|---|
| all | 98.3% (863/878) | 0.0% (0/878) | 1.7% (15/878) | 99.9% (863/864) | 0.0% (0/232) |
| invoice number | 100.0% (109/109) | 0.0% (0/109) | 0.0% (0/109) | 100.0% (109/109) | 0.0% (0/2) |
| invoice date | 100.0% (110/110) | 0.0% (0/110) | 0.0% (0/110) | 100.0% (110/110) | 0.0% (0/1) |
| supplier name | 100.0% (111/111) | 0.0% (0/111) | 0.0% (0/111) | 99.1% (111/112) | n/a (n=0) |
| customer name | 98.9% (90/91) | 0.0% (0/91) | 1.1% (1/91) | 100.0% (90/90) | 0.0% (0/20) |
| currency | 88.1% (96/109) | 0.0% (0/109) | 11.9% (13/109) | 100.0% (96/96) | 0.0% (0/2) |
| subtotal | 100.0% (108/108) | 0.0% (0/108) | 0.0% (0/108) | 100.0% (108/108) | 0.0% (0/3) |
| tax | 99.1% (110/111) | 0.0% (0/111) | 0.9% (1/111) | 100.0% (110/110) | n/a (n=0) |
| discount | 100.0% (4/4) | 0.0% (0/4) | 0.0% (0/4) | 100.0% (4/4) | 0.0% (0/107) |
| shipping | 100.0% (15/15) | 0.0% (0/15) | 0.0% (0/15) | 100.0% (15/15) | 0.0% (0/96) |
| total | 100.0% (110/110) | 0.0% (0/110) | 0.0% (0/110) | 100.0% (110/110) | 0.0% (0/1) |

Exact string match, including case and punctuation:

- invoice number: 100.0% (109/109)
- supplier name: 100.0% (111/111)
- customer name: 98.9% (90/91)

## Line items

| Rule | Precision | Recall | F1 |
|---|---|---|---|
| Description and numbers | 99.7% (386/387) | 99.7% (386/387) | 0.997 |
| Numbers only | 100.0% (387/387) | 100.0% (387/387) | 1.000 |

## Problems in the documents

| Problem | Precision | Recall | F1 |
|---|---|---|---|
| All planted problems | 85.7% (6/7) | 100.0% (6/6) | 0.923 |
| `line_amount_mismatch` | 100.0% (1/1) | 100.0% (1/1) | 1.000 |
| `line_sum_mismatch` | 100.0% (1/1) | 100.0% (1/1) | 1.000 |
| `total_mismatch` | 66.7% (2/3) | 100.0% (2/2) | 0.800 |
| `date_ambiguous` | 100.0% (1/1) | 100.0% (1/1) | 1.000 |
| `missing_field` | 76.3% (29/38) | 100.0% (29/29) | 0.866 |
| `duplicate` | 100.0% (1/1) | 100.0% (1/1) | 1.000 |

## Review flag

- Invoices flagged: 27.9% (31/111)
- Wrong or invented values that sit on a flagged invoice: n/a (n=0)
- Missed values that sit on a flagged invoice: 100.0% (15/15)
- Flagged invoices whose header fields were all right: 54.8% (17/31)
- Flagged invoices that were right and had no problem to report: 22.6% (7/31)
- Unflagged invoices with at least one wrong field: 0.0% (0/80)

## Time in seconds

| Measure | Median | p95 | n |
|---|---|---|---|
| Processing, per document | 9.68 | 19.50 | 39 |
| Processing, per page | 7.95 | 17.78 | 39 |
| Waiting in the queue | 0.03 | 1.13 | 39 |
| Processing, csv | 0.46 | 1.73 | 3 |
| Processing, digital_pdf | 9.77 | 14.10 | 10 |
| Processing, jpg | 9.57 | 18.17 | 5 |
| Processing, mixed_pdf | 11.94 | 17.16 | 3 |
| Processing, png | 8.64 | 8.93 | 2 |
| Processing, scanned_pdf | 13.13 | 23.79 | 7 |
| Processing, tiff | 18.85 | 24.67 | 3 |
| Processing, xls | 3.69 | 6.47 | 2 |
| Processing, xlsx | 0.80 | 4.23 | 4 |

AI cost: $0.0622 for 39 documents, $0.00160 each.

## By type

| Group | Invoices | Printed values correct | Line item F1 |
|---|---|---|---|
| csv | 25 | 100.0% (200/200) | 1.000 |
| digital_pdf | 13 | 95.3% (101/106) | 0.990 |
| jpg | 5 | 94.7% (36/38) | 1.000 |
| mixed_pdf | 6 | 95.8% (46/48) | 1.000 |
| png | 2 | 93.8% (15/16) | 1.000 |
| scanned_pdf | 9 | 94.8% (73/77) | 1.000 |
| tiff | 7 | 98.3% (57/58) | 1.000 |
| xls | 12 | 100.0% (96/96) | 1.000 |
| xlsx | 32 | 100.0% (239/239) | 1.000 |

## By layout

| Group | Invoices | Printed values correct | Line item F1 |
|---|---|---|---|
| classic | 11 | 94.5% (86/91) | 0.986 |
| flat | 5 | 100.0% (40/40) | 1.000 |
| form | 2 | 100.0% (16/16) | 1.000 |
| ledger | 6 | 98.1% (51/52) | 1.000 |
| letter | 5 | 88.4% (38/43) | 1.000 |
| minimal | 7 | 96.5% (56/58) | 1.000 |
| modern | 7 | 98.3% (59/60) | 1.000 |
| receipt | 6 | 97.4% (38/39) | 1.000 |
| register | 57 | 100.0% (439/439) | n/a |
| two_sheets | 5 | 100.0% (40/40) | 1.000 |

## By image quality

| Group | Invoices | Printed values correct | Line item F1 |
|---|---|---|---|
| clean | 84 | 98.9% (651/658) | 0.994 |
| severity 1 | 12 | 96.8% (92/95) | 1.000 |
| severity 2 | 9 | 95.8% (69/72) | 1.000 |
| severity 3 | 6 | 96.2% (51/53) | 1.000 |

## Documents that did not finish

None.

Invoices reported that do not exist: 1. Right page range: 97.6% (41/42). Invalid files with the expected error code: 100.0% (3/3).
