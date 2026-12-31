# Evaluation run test-qwen4-35b

- Dataset: `evaluation/dataset/synthetic`, split `test`, 84 documents
- Model: qwen/qwen4-35b-a3b
- Commit: `6372fee1f14a4b45a34adcc83c2ffe6ff1c2e219` with uncommitted changes
- Started: 2026-12-31T09:37:31+00:00, concurrency 6
- Machine: Darwin arm64, 8 CPUs, Python 3.12.16

## Headline

| Measure | Result |
|---|---|
| Documents processed | 100.0% (78/78), 95% CI 95.3% to 100.0% |
| Invoices found | 99.6% (224/225), 95% CI 97.5% to 99.9% |
| Invoices with every header field right | 90.7% (204/225), 95% CI 86.2% to 93.8% |
| Printed header values read correctly | 98.5% (1758/1784), 95% CI 97.9% to 99.0% |
| The same, without spreadsheets | 96.4% (701/727), 95% CI 94.8% to 97.5% |
| Empty fields filled with an invented value | 0.2% (1/462), 95% CI 0.0% to 1.2% |
| The same, without spreadsheets | 0.7% (1/139), 95% CI 0.1% to 4.0% |
| Line items, precision | 98.4% (782/795), 95% CI 97.2% to 99.0% |
| Line items, recall | 98.0% (782/798), 95% CI 96.8% to 98.8% |
| Planted problems detected (recall) | 100.0% (18/18), 95% CI 82.4% to 100.0% |
| Wrong values on invoices flagged for review | 100.0% (8/8), 95% CI 67.6% to 100.0% |
| Invalid files refused | 100.0% (6/6), 95% CI 61.0% to 100.0% |

## Header fields

| Field | Correct | Wrong | Missed | Precision | Invented when absent |
|---|---|---|---|---|---|
| all | 98.5% (1758/1784) | 0.4% (7/1784) | 1.1% (19/1784) | 99.4% (1758/1769) | 0.2% (1/462) |
| invoice number | 99.6% (221/222) | 0.0% (0/222) | 0.4% (1/222) | 100.0% (221/221) | 0.0% (0/3) |
| invoice date | 99.6% (220/221) | 0.0% (0/221) | 0.4% (1/221) | 99.6% (220/221) | 25.0% (1/4) |
| supplier name | 99.0% (205/207) | 0.5% (1/207) | 0.5% (1/207) | 98.6% (205/208) | 0.0% (0/18) |
| customer name | 96.9% (187/193) | 3.1% (6/193) | 0.0% (0/193) | 96.4% (187/194) | 0.0% (0/31) |
| currency | 93.7% (208/222) | 0.0% (0/222) | 6.3% (14/222) | 100.0% (208/208) | 0.0% (0/3) |
| subtotal | 100.0% (216/216) | 0.0% (0/216) | 0.0% (0/216) | 100.0% (216/216) | 0.0% (0/8) |
| tax | 99.6% (223/224) | 0.0% (0/224) | 0.4% (1/224) | 100.0% (223/223) | 0.0% (0/1) |
| discount | 100.0% (29/29) | 0.0% (0/29) | 0.0% (0/29) | 100.0% (29/29) | 0.0% (0/195) |
| shipping | 100.0% (28/28) | 0.0% (0/28) | 0.0% (0/28) | 100.0% (28/28) | 0.0% (0/196) |
| total | 99.6% (221/222) | 0.0% (0/222) | 0.4% (1/222) | 100.0% (221/221) | 0.0% (0/3) |

Exact string match, including case and punctuation:

- invoice number: 99.6% (221/222)
- supplier name: 99.0% (205/207)
- customer name: 96.9% (187/193)

## Line items

| Rule | Precision | Recall | F1 |
|---|---|---|---|
| Description and numbers | 98.4% (782/795) | 98.0% (782/798) | 0.982 |
| Numbers only | 99.9% (794/795) | 99.5% (794/798) | 0.997 |

## Problems in the documents

| Problem | Precision | Recall | F1 |
|---|---|---|---|
| All planted problems | 94.7% (18/19) | 100.0% (18/18) | 0.973 |
| `line_amount_mismatch` | 75.0% (3/4) | 100.0% (3/3) | 0.857 |
| `line_sum_mismatch` | 100.0% (1/1) | 100.0% (1/1) | 1.000 |
| `total_mismatch` | 100.0% (7/7) | 100.0% (7/7) | 1.000 |
| `date_ambiguous` | 100.0% (3/3) | 100.0% (3/3) | 1.000 |
| `missing_field` | 84.3% (70/83) | 95.9% (70/73) | 0.897 |
| `duplicate` | 100.0% (4/4) | 100.0% (4/4) | 1.000 |

## Review flag

- Invoices flagged: 36.6% (82/224)
- Wrong or invented values that sit on a flagged invoice: 100.0% (8/8)
- Missed values that sit on a flagged invoice: 100.0% (13/13)
- Flagged invoices whose header fields were all right: 75.6% (62/82)
- Flagged invoices that were right and had no problem to report: 21.9% (18/82)
- Unflagged invoices with at least one wrong field: 0.0% (0/142)

## Time in seconds

| Measure | Median | p95 | n |
|---|---|---|---|
| Processing, per document | 15.97 | 49.39 | 78 |
| Processing, per page | 12.20 | 42.16 | 78 |
| Waiting in the queue | 0.07 | 3.28 | 78 |
| Processing, csv | 2.64 | 2.83 | 6 |
| Processing, digital_pdf | 14.92 | 22.02 | 20 |
| Processing, jpg | 22.07 | 42.35 | 10 |
| Processing, mixed_pdf | 27.05 | 40.78 | 6 |
| Processing, png | 23.44 | 31.83 | 4 |
| Processing, scanned_pdf | 39.38 | 101.82 | 14 |
| Processing, tiff | 19.53 | 30.30 | 6 |
| Processing, xls | 2.68 | 3.04 | 4 |
| Processing, xlsx | 3.02 | 4.19 | 8 |

AI cost: $0.0514 for 78 documents, $0.00066 each.

## By type

| Group | Invoices | Printed values correct | Line item F1 |
|---|---|---|---|
| csv | 56 | 100.0% (436/436) | 1.000 |
| digital_pdf | 32 | 98.2% (274/279) | 0.948 |
| jpg | 10 | 96.1% (74/77) | 1.000 |
| mixed_pdf | 11 | 97.9% (92/94) | 1.000 |
| png | 4 | 93.1% (27/29) | 1.000 |
| scanned_pdf | 20 | 92.5% (148/160) | 0.982 |
| tiff | 10 | 97.7% (86/88) | 1.000 |
| xls | 23 | 100.0% (175/175) | 1.000 |
| xlsx | 59 | 100.0% (446/446) | 1.000 |

## By layout

| Group | Invoices | Printed values correct | Line item F1 |
|---|---|---|---|
| classic | 10 | 98.8% (82/83) | 0.886 |
| commercial | 15 | 96.2% (127/132) | 1.000 |
| flat | 16 | 100.0% (128/128) | 1.000 |
| form | 4 | 100.0% (32/32) | 1.000 |
| gst | 14 | 97.6% (120/123) | 1.000 |
| ledger | 5 | 97.8% (44/45) | 1.000 |
| letter | 8 | 95.5% (63/66) | 1.000 |
| minimal | 6 | 96.1% (49/51) | 1.000 |
| modern | 9 | 98.7% (74/75) | 0.957 |
| receipt | 9 | 84.2% (48/57) | 0.966 |
| register | 107 | 100.0% (809/809) | n/a |
| sidebar | 11 | 99.0% (94/95) | 0.975 |
| two_sheets | 11 | 100.0% (88/88) | 1.000 |

## By image quality

| Group | Invoices | Printed values correct | Line item F1 |
|---|---|---|---|
| clean | 174 | 99.6% (1365/1371) | 0.968 |
| severity 1 | 20 | 92.9% (143/154) | 0.990 |
| severity 2 | 17 | 99.3% (137/138) | 1.000 |
| severity 3 | 14 | 93.4% (113/121) | 0.987 |

## By layout seen in dev

| Group | Invoices | Printed values correct | Line item F1 |
|---|---|---|---|
| new | 40 | 97.4% (341/350) | 0.992 |
| seen | 185 | 98.8% (1417/1434) | 0.973 |

## Documents that did not finish

None.

Invoices reported that do not exist: 2. Right page range: 96.5% (84/87). Invalid files with the expected error code: 100.0% (6/6).
