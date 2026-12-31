# Evaluation run test-qwen4-35b

- Dataset: `evaluation/dataset/synthetic`, split `test`, 84 documents
- Model: qwen/qwen4-35b-a3b
- Commit: `6372fee1f14a4b45a34adcc83c2ffe6ff1c2e219`
- Started: 2026-12-31T08:49:15+00:00, concurrency 6
- Machine: Darwin arm64, 8 CPUs, Python 3.12.16

## Headline

| Measure | Result |
|---|---|
| Documents processed | 100.0% (78/78), 95% CI 95.3% to 100.0% |
| Invoices found | 99.6% (224/225), 95% CI 97.5% to 99.9% |
| Invoices with every header field right | 90.7% (204/225), 95% CI 86.2% to 93.8% |
| Printed header values read correctly | 98.0% (1749/1784), 95% CI 97.3% to 98.6% |
| The same, without spreadsheets | 95.2% (692/727), 95% CI 93.4% to 96.5% |
| Empty fields filled with an invented value | 0.0% (0/462), 95% CI 0.0% to 0.8% |
| The same, without spreadsheets | 0.0% (0/139), 95% CI 0.0% to 2.7% |
| Line items, precision | 97.2% (773/795), 95% CI 95.9% to 98.2% |
| Line items, recall | 96.9% (773/798), 95% CI 95.4% to 97.9% |
| Planted problems detected (recall) | 94.4% (17/18), 95% CI 74.2% to 99.0% |
| Wrong values on invoices flagged for review | 100.0% (6/6), 95% CI 61.0% to 100.0% |
| Invalid files refused | 100.0% (6/6), 95% CI 61.0% to 100.0% |

## Header fields

| Field | Correct | Wrong | Missed | Precision | Invented when absent |
|---|---|---|---|---|---|
| all | 98.0% (1749/1784) | 0.3% (6/1784) | 1.6% (29/1784) | 99.1% (1749/1765) | 0.0% (0/462) |
| invoice number | 99.1% (220/222) | 0.4% (1/222) | 0.4% (1/222) | 99.6% (220/221) | 0.0% (0/3) |
| invoice date | 99.6% (220/221) | 0.0% (0/221) | 0.4% (1/221) | 100.0% (220/220) | 0.0% (0/4) |
| supplier name | 99.0% (205/207) | 0.5% (1/207) | 0.5% (1/207) | 98.6% (205/208) | 0.0% (0/18) |
| customer name | 97.4% (188/193) | 2.1% (4/193) | 0.5% (1/193) | 97.9% (188/192) | 0.0% (0/31) |
| currency | 92.8% (206/222) | 0.0% (0/222) | 7.2% (16/222) | 99.0% (206/208) | 0.0% (0/3) |
| subtotal | 99.1% (214/216) | 0.0% (0/216) | 0.9% (2/216) | 99.1% (214/216) | 0.0% (0/8) |
| tax | 98.7% (221/224) | 0.0% (0/224) | 1.3% (3/224) | 99.1% (221/223) | 0.0% (0/1) |
| discount | 96.5% (28/29) | 0.0% (0/29) | 3.5% (1/29) | 100.0% (28/28) | 0.0% (0/195) |
| shipping | 100.0% (28/28) | 0.0% (0/28) | 0.0% (0/28) | 100.0% (28/28) | 0.0% (0/196) |
| total | 98.7% (219/222) | 0.0% (0/222) | 1.4% (3/222) | 99.1% (219/221) | 0.0% (0/3) |

Exact string match, including case and punctuation:

- invoice number: 99.1% (220/222)
- supplier name: 99.0% (205/207)
- customer name: 97.4% (188/193)

## Line items

| Rule | Precision | Recall | F1 |
|---|---|---|---|
| Description and numbers | 97.2% (773/795) | 96.9% (773/798) | 0.971 |
| Numbers only | 98.4% (782/795) | 98.0% (782/798) | 0.982 |

## Problems in the documents

| Problem | Precision | Recall | F1 |
|---|---|---|---|
| All planted problems | 85.0% (17/20) | 94.4% (17/18) | 0.895 |
| `line_amount_mismatch` | 100.0% (3/3) | 100.0% (3/3) | 1.000 |
| `line_sum_mismatch` | 50.0% (1/2) | 100.0% (1/1) | 0.667 |
| `total_mismatch` | 75.0% (6/8) | 85.7% (6/7) | 0.800 |
| `date_ambiguous` | 100.0% (3/3) | 100.0% (3/3) | 1.000 |
| `missing_field` | 69.6% (71/102) | 97.3% (71/73) | 0.811 |
| `duplicate` | 100.0% (4/4) | 100.0% (4/4) | 1.000 |

## Review flag

- Invoices flagged: 37.0% (83/224)
- Wrong or invented values that sit on a flagged invoice: 100.0% (6/6)
- Missed values that sit on a flagged invoice: 100.0% (23/23)
- Flagged invoices whose header fields were all right: 75.9% (63/83)
- Flagged invoices that were right and had no problem to report: 22.9% (19/83)
- Unflagged invoices with at least one wrong field: 0.0% (0/141)

## Time in seconds

| Measure | Median | p95 | n |
|---|---|---|---|
| Processing, per document | 51.20 | 196.82 | 78 |
| Processing, per page | 38.84 | 168.93 | 78 |
| Waiting in the queue | 0.95 | 17.98 | 78 |
| Processing, csv | 4.81 | 6.00 | 6 |
| Processing, digital_pdf | 32.17 | 66.24 | 20 |
| Processing, jpg | 130.35 | 190.15 | 10 |
| Processing, mixed_pdf | 64.25 | 217.30 | 6 |
| Processing, png | 73.56 | 204.69 | 4 |
| Processing, scanned_pdf | 90.17 | 315.93 | 14 |
| Processing, tiff | 155.61 | 250.18 | 6 |
| Processing, xls | 11.32 | 16.18 | 4 |
| Processing, xlsx | 10.68 | 17.75 | 8 |

AI cost: $0.0576 for 78 documents, $0.00074 each.

## By type

| Group | Invoices | Printed values correct | Line item F1 |
|---|---|---|---|
| csv | 56 | 100.0% (436/436) | 1.000 |
| digital_pdf | 32 | 98.2% (274/279) | 0.987 |
| jpg | 10 | 93.5% (72/77) | 0.964 |
| mixed_pdf | 11 | 93.6% (88/94) | 0.954 |
| png | 4 | 93.1% (27/29) | 1.000 |
| scanned_pdf | 20 | 92.5% (148/160) | 0.953 |
| tiff | 10 | 94.3% (83/88) | 1.000 |
| xls | 23 | 100.0% (175/175) | 1.000 |
| xlsx | 59 | 100.0% (446/446) | 1.000 |

## By layout

| Group | Invoices | Printed values correct | Line item F1 |
|---|---|---|---|
| classic | 10 | 98.8% (82/83) | 1.000 |
| commercial | 15 | 95.5% (126/132) | 0.981 |
| flat | 16 | 100.0% (128/128) | 1.000 |
| form | 4 | 100.0% (32/32) | 1.000 |
| gst | 14 | 94.3% (116/123) | 0.979 |
| ledger | 5 | 97.8% (44/45) | 0.958 |
| letter | 8 | 95.5% (63/66) | 1.000 |
| minimal | 6 | 96.1% (49/51) | 1.000 |
| modern | 9 | 100.0% (75/75) | 1.000 |
| receipt | 9 | 84.2% (48/57) | 0.966 |
| register | 107 | 100.0% (809/809) | n/a |
| sidebar | 11 | 93.7% (89/95) | 0.912 |
| two_sheets | 11 | 100.0% (88/88) | 1.000 |

## By image quality

| Group | Invoices | Printed values correct | Line item F1 |
|---|---|---|---|
| clean | 174 | 99.6% (1365/1371) | 0.992 |
| severity 1 | 20 | 90.9% (140/154) | 0.976 |
| severity 2 | 17 | 94.9% (131/138) | 0.965 |
| severity 3 | 14 | 93.4% (113/121) | 0.946 |

## By layout seen in dev

| Group | Invoices | Printed values correct | Line item F1 |
|---|---|---|---|
| new | 40 | 94.6% (331/350) | 0.959 |
| seen | 185 | 98.9% (1418/1434) | 0.994 |

## Documents that did not finish

None.

Invoices reported that do not exist: 4. Right page range: 94.2% (82/87). Invalid files with the expected error code: 100.0% (6/6).
