# Evaluation run test-after-fixes

- Dataset: `evaluation/dataset/synthetic`, split `test`, 84 documents
- Model: anthropic/claude-haiku-5.5
- Commit: `7c66e4b57f6ba8b66f5abce47b4b866d7dfb5e02` with uncommitted changes
- Started: 2026-12-31T07:19:52+00:00, concurrency 6
- Machine: Darwin arm64, 8 CPUs, Python 3.12.16

## Headline

| Measure | Result |
|---|---|
| Documents processed | 100.0% (78/78), 95% CI 95.3% to 100.0% |
| Invoices found | 99.1% (223/225), 95% CI 96.8% to 99.8% |
| Invoices with every header field right | 91.6% (206/225), 95% CI 87.2% to 94.5% |
| Printed header values read correctly | 98.2% (1752/1784), 95% CI 97.5% to 98.7% |
| The same, without spreadsheets | 95.6% (695/727), 95% CI 93.8% to 96.9% |
| Empty fields filled with an invented value | 0.2% (1/459), 95% CI 0.0% to 1.2% |
| The same, without spreadsheets | 0.7% (1/136), 95% CI 0.1% to 4.0% |
| Line items, precision | 99.0% (780/788), 95% CI 98.0% to 99.5% |
| Line items, recall | 97.7% (780/798), 95% CI 96.5% to 98.6% |
| Planted problems detected (recall) | 100.0% (18/18), 95% CI 82.4% to 100.0% |
| Wrong values on invoices flagged for review | 100.0% (6/6), 95% CI 61.0% to 100.0% |
| Invalid files refused | 100.0% (6/6), 95% CI 61.0% to 100.0% |

## Header fields

| Field | Correct | Wrong | Missed | Precision | Invented when absent |
|---|---|---|---|---|---|
| all | 98.2% (1752/1784) | 0.3% (5/1784) | 1.5% (27/1784) | 99.7% (1752/1758) | 0.2% (1/459) |
| invoice number | 98.7% (219/222) | 0.4% (1/222) | 0.9% (2/222) | 99.6% (219/220) | 0.0% (0/3) |
| invoice date | 99.1% (219/221) | 0.0% (0/221) | 0.9% (2/221) | 99.6% (219/220) | 25.0% (1/4) |
| supplier name | 99.0% (205/207) | 0.0% (0/207) | 1.0% (2/207) | 100.0% (205/205) | 0.0% (0/18) |
| customer name | 97.9% (189/193) | 2.1% (4/193) | 0.0% (0/193) | 97.9% (189/193) | 0.0% (0/30) |
| currency | 93.7% (208/222) | 0.0% (0/222) | 6.3% (14/222) | 100.0% (208/208) | 0.0% (0/3) |
| subtotal | 99.5% (215/216) | 0.0% (0/216) | 0.5% (1/216) | 100.0% (215/215) | 0.0% (0/8) |
| tax | 98.2% (220/224) | 0.0% (0/224) | 1.8% (4/224) | 100.0% (220/220) | 0.0% (0/1) |
| discount | 100.0% (29/29) | 0.0% (0/29) | 0.0% (0/29) | 100.0% (29/29) | 0.0% (0/194) |
| shipping | 100.0% (28/28) | 0.0% (0/28) | 0.0% (0/28) | 100.0% (28/28) | 0.0% (0/195) |
| total | 99.1% (220/222) | 0.0% (0/222) | 0.9% (2/222) | 100.0% (220/220) | 0.0% (0/3) |

Exact string match, including case and punctuation:

- invoice number: 98.7% (219/222)
- supplier name: 99.0% (205/207)
- customer name: 97.9% (189/193)

## Line items

| Rule | Precision | Recall | F1 |
|---|---|---|---|
| Description and numbers | 99.0% (780/788) | 97.7% (780/798) | 0.984 |
| Numbers only | 99.9% (787/788) | 98.6% (787/798) | 0.992 |

## Problems in the documents

| Problem | Precision | Recall | F1 |
|---|---|---|---|
| All planted problems | 85.7% (18/21) | 100.0% (18/18) | 0.923 |
| `line_amount_mismatch` | 100.0% (3/3) | 100.0% (3/3) | 1.000 |
| `line_sum_mismatch` | 50.0% (1/2) | 100.0% (1/1) | 0.667 |
| `total_mismatch` | 77.8% (7/9) | 100.0% (7/7) | 0.875 |
| `date_ambiguous` | 100.0% (3/3) | 100.0% (3/3) | 1.000 |
| `missing_field` | 72.6% (69/95) | 94.5% (69/73) | 0.821 |
| `duplicate` | 100.0% (4/4) | 100.0% (4/4) | 1.000 |

## Review flag

- Invoices flagged: 37.2% (83/223)
- Wrong or invented values that sit on a flagged invoice: 100.0% (6/6)
- Missed values that sit on a flagged invoice: 100.0% (14/14)
- Flagged invoices whose header fields were all right: 79.5% (66/83)
- Flagged invoices that were right and had no problem to report: 25.3% (21/83)
- Unflagged invoices with at least one wrong field: 0.0% (0/140)

## Time in seconds

| Measure | Median | p95 | n |
|---|---|---|---|
| Processing, per document | 8.01 | 23.81 | 78 |
| Processing, per page | 7.13 | 16.02 | 78 |
| Waiting in the queue | 0.02 | 0.06 | 78 |
| Processing, csv | 1.17 | 3.21 | 6 |
| Processing, digital_pdf | 7.84 | 15.02 | 20 |
| Processing, jpg | 11.45 | 23.94 | 10 |
| Processing, mixed_pdf | 13.86 | 21.41 | 6 |
| Processing, png | 12.60 | 24.27 | 4 |
| Processing, scanned_pdf | 10.91 | 27.49 | 14 |
| Processing, tiff | 14.19 | 25.12 | 6 |
| Processing, xls | 5.46 | 7.48 | 4 |
| Processing, xlsx | 4.66 | 6.32 | 8 |

AI cost: $0.1390 for 78 documents, $0.00178 each.

## By type

| Group | Invoices | Printed values correct | Line item F1 |
|---|---|---|---|
| csv | 56 | 100.0% (436/436) | 1.000 |
| digital_pdf | 32 | 97.9% (273/279) | 0.987 |
| jpg | 10 | 98.7% (76/77) | 1.000 |
| mixed_pdf | 11 | 97.9% (92/94) | 1.000 |
| png | 4 | 93.1% (27/29) | 1.000 |
| scanned_pdf | 20 | 87.5% (140/160) | 0.925 |
| tiff | 10 | 98.9% (87/88) | 1.000 |
| xls | 23 | 100.0% (175/175) | 1.000 |
| xlsx | 59 | 100.0% (446/446) | 1.000 |

## By layout

| Group | Invoices | Printed values correct | Line item F1 |
|---|---|---|---|
| classic | 10 | 100.0% (83/83) | 1.000 |
| commercial | 15 | 94.7% (125/132) | 0.962 |
| flat | 16 | 100.0% (128/128) | 1.000 |
| form | 4 | 100.0% (32/32) | 1.000 |
| gst | 14 | 95.9% (118/123) | 1.000 |
| ledger | 5 | 100.0% (45/45) | 1.000 |
| letter | 8 | 95.5% (63/66) | 0.954 |
| minimal | 6 | 96.1% (49/51) | 1.000 |
| modern | 9 | 100.0% (75/75) | 1.000 |
| receipt | 9 | 73.7% (42/57) | 0.875 |
| register | 107 | 100.0% (809/809) | n/a |
| sidebar | 11 | 100.0% (95/95) | 0.983 |
| two_sheets | 11 | 100.0% (88/88) | 1.000 |

## By image quality

| Group | Invoices | Printed values correct | Line item F1 |
|---|---|---|---|
| clean | 174 | 99.5% (1364/1371) | 0.992 |
| severity 1 | 20 | 88.3% (136/154) | 0.937 |
| severity 2 | 17 | 99.3% (137/138) | 1.000 |
| severity 3 | 14 | 95.0% (115/121) | 0.987 |

## By layout seen in dev

| Group | Invoices | Printed values correct | Line item F1 |
|---|---|---|---|
| new | 40 | 96.6% (338/350) | 0.984 |
| seen | 185 | 98.6% (1414/1434) | 0.984 |

## Documents that did not finish

None.

Invoices reported that do not exist: 3. Right page range: 95.4% (83/87). Invalid files with the expected error code: 100.0% (6/6).
