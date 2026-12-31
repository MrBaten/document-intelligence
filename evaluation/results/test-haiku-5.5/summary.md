# Evaluation run test-haiku-5.5

- Dataset: `evaluation/dataset/synthetic`, split `test`, 84 documents
- Model: anthropic/claude-haiku-5.5
- Commit: `0ca2283722c3ec29494054952acf011385b7a872` with uncommitted changes
- Started: 2026-12-31T07:01:34+00:00, concurrency 6
- Machine: Darwin arm64, 8 CPUs, Python 3.12.16

## Headline

| Measure | Result |
|---|---|
| Documents processed | 100.0% (78/78), 95% CI 95.3% to 100.0% |
| Invoices found | 99.1% (223/225), 95% CI 96.8% to 99.8% |
| Invoices with every header field right | 64.0% (144/225), 95% CI 57.5% to 70.0% |
| Printed header values read correctly | 94.4% (1684/1784), 95% CI 93.2% to 95.4% |
| The same, without spreadsheets | 93.5% (680/727), 95% CI 91.5% to 95.1% |
| Empty fields filled with an invented value | 0.2% (1/459), 95% CI 0.0% to 1.2% |
| The same, without spreadsheets | 0.7% (1/136), 95% CI 0.1% to 4.0% |
| Line items, precision | 98.9% (782/791), 95% CI 97.9% to 99.4% |
| Line items, recall | 98.0% (782/798), 95% CI 96.8% to 98.8% |
| Planted problems detected (recall) | 88.9% (16/18), 95% CI 67.2% to 96.9% |
| Wrong values on invoices flagged for review | 80.0% (4/5), 95% CI 37.5% to 96.4% |
| Invalid files refused | 100.0% (6/6), 95% CI 61.0% to 100.0% |

## Header fields

| Field | Correct | Wrong | Missed | Precision | Invented when absent |
|---|---|---|---|---|---|
| all | 94.4% (1684/1784) | 0.2% (4/1784) | 5.4% (96/1784) | 99.1% (1684/1699) | 0.2% (1/459) |
| invoice number | 92.8% (206/222) | 0.4% (1/222) | 6.8% (15/222) | 98.6% (206/209) | 0.0% (0/3) |
| invoice date | 98.6% (218/221) | 0.0% (0/221) | 1.4% (3/221) | 99.5% (218/219) | 25.0% (1/4) |
| supplier name | 99.0% (205/207) | 0.0% (0/207) | 1.0% (2/207) | 100.0% (205/205) | 0.0% (0/18) |
| customer name | 93.8% (181/193) | 1.6% (3/193) | 4.7% (9/193) | 98.4% (181/184) | 0.0% (0/30) |
| currency | 93.7% (208/222) | 0.0% (0/222) | 6.3% (14/222) | 99.1% (208/210) | 0.0% (0/3) |
| subtotal | 94.0% (203/216) | 0.0% (0/216) | 6.0% (13/216) | 99.0% (203/205) | 0.0% (0/8) |
| tax | 98.7% (221/224) | 0.0% (0/224) | 1.3% (3/224) | 99.1% (221/223) | 0.0% (0/1) |
| discount | 100.0% (29/29) | 0.0% (0/29) | 0.0% (0/29) | 100.0% (29/29) | 0.0% (0/194) |
| shipping | 100.0% (28/28) | 0.0% (0/28) | 0.0% (0/28) | 100.0% (28/28) | 0.0% (0/195) |
| total | 83.3% (185/222) | 0.0% (0/222) | 16.7% (37/222) | 98.9% (185/187) | 0.0% (0/3) |

Exact string match, including case and punctuation:

- invoice number: 92.8% (206/222)
- supplier name: 99.0% (205/207)
- customer name: 93.8% (181/193)

## Line items

| Rule | Precision | Recall | F1 |
|---|---|---|---|
| Description and numbers | 98.9% (782/791) | 98.0% (782/798) | 0.984 |
| Numbers only | 99.2% (785/791) | 98.4% (785/798) | 0.988 |

## Problems in the documents

| Problem | Precision | Recall | F1 |
|---|---|---|---|
| All planted problems | 88.9% (16/18) | 88.9% (16/18) | 0.889 |
| `line_amount_mismatch` | 75.0% (3/4) | 100.0% (3/3) | 0.857 |
| `line_sum_mismatch` | 50.0% (1/2) | 100.0% (1/1) | 0.667 |
| `total_mismatch` | 100.0% (5/5) | 71.4% (5/7) | 0.833 |
| `date_ambiguous` | 100.0% (3/3) | 100.0% (3/3) | 1.000 |
| `missing_field` | 40.6% (69/170) | 94.5% (69/73) | 0.568 |
| `duplicate` | 100.0% (4/4) | 100.0% (4/4) | 1.000 |

## Review flag

- Invoices flagged: 54.7% (122/223)
- Wrong or invented values that sit on a flagged invoice: 80.0% (4/5)
- Missed values that sit on a flagged invoice: 80.7% (67/83)
- Flagged invoices whose header fields were all right: 48.4% (59/122)
- Flagged invoices that were right and had no problem to report: 15.6% (19/122)
- Unflagged invoices with at least one wrong field: 15.8% (16/101)

## Time in seconds

| Measure | Median | p95 | n |
|---|---|---|---|
| Processing, per document | 8.43 | 25.50 | 78 |
| Processing, per page | 6.57 | 19.16 | 78 |
| Waiting in the queue | 0.01 | 0.26 | 78 |
| Processing, csv | 2.91 | 3.16 | 6 |
| Processing, digital_pdf | 7.51 | 15.52 | 20 |
| Processing, jpg | 15.94 | 25.60 | 10 |
| Processing, mixed_pdf | 15.69 | 25.47 | 6 |
| Processing, png | 10.38 | 22.77 | 4 |
| Processing, scanned_pdf | 11.61 | 31.30 | 14 |
| Processing, tiff | 12.61 | 23.57 | 6 |
| Processing, xls | 2.00 | 3.21 | 4 |
| Processing, xlsx | 2.75 | 4.88 | 8 |

AI cost: $0.1324 for 78 documents, $0.00170 each.

## By type

| Group | Invoices | Printed values correct | Line item F1 |
|---|---|---|---|
| csv | 56 | 92.7% (404/436) | 1.000 |
| digital_pdf | 32 | 95.3% (266/279) | 0.987 |
| jpg | 10 | 96.1% (74/77) | 1.000 |
| mixed_pdf | 11 | 96.8% (91/94) | 1.000 |
| png | 4 | 93.1% (27/29) | 0.957 |
| scanned_pdf | 20 | 86.2% (138/160) | 0.948 |
| tiff | 10 | 95.5% (84/88) | 1.000 |
| xls | 23 | 97.7% (171/175) | 1.000 |
| xlsx | 59 | 96.2% (429/446) | 0.976 |

## By layout

| Group | Invoices | Printed values correct | Line item F1 |
|---|---|---|---|
| classic | 10 | 100.0% (83/83) | 1.000 |
| commercial | 15 | 90.1% (119/132) | 0.971 |
| flat | 16 | 100.0% (128/128) | 1.000 |
| form | 4 | 75.0% (24/32) | 0.930 |
| gst | 14 | 92.7% (114/123) | 1.000 |
| ledger | 5 | 100.0% (45/45) | 1.000 |
| letter | 8 | 95.5% (63/66) | 1.000 |
| minimal | 6 | 92.2% (47/51) | 1.000 |
| modern | 9 | 100.0% (75/75) | 0.979 |
| receipt | 9 | 73.7% (42/57) | 0.875 |
| register | 107 | 94.4% (764/809) | n/a |
| sidebar | 11 | 96.8% (92/95) | 0.983 |
| two_sheets | 11 | 100.0% (88/88) | 1.000 |

## By image quality

| Group | Invoices | Printed values correct | Line item F1 |
|---|---|---|---|
| clean | 174 | 95.1% (1304/1371) | 0.988 |
| severity 1 | 20 | 86.4% (133/154) | 0.951 |
| severity 2 | 17 | 97.8% (135/138) | 1.000 |
| severity 3 | 14 | 92.6% (112/121) | 0.987 |

## By layout seen in dev

| Group | Invoices | Printed values correct | Line item F1 |
|---|---|---|---|
| new | 40 | 92.9% (325/350) | 0.987 |
| seen | 185 | 94.8% (1359/1434) | 0.982 |

## Documents that did not finish

None.

Invoices reported that do not exist: 5. Right page range: 95.4% (83/87). Invalid files with the expected error code: 100.0% (6/6).
