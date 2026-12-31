# Evaluation report

All figures come from runs saved in `evaluation/results`. They can be recalculated without AI calls:

```bash
cd backend && uv run python ../evaluation/run_eval.py --rescore test-haiku-5.5
```

**Accuracy was measured on generated documents only, not on real ones.** Real invoices are more
varied, and results on them should be expected to be lower.

## Dataset

126 generated documents with 336 invoices and exact labels, in `evaluation/dataset/synthetic`:
digital, scanned and mixed PDFs, photos, TIFF, Excel and CSV files. They include skewed, blurred and
noisy scans, missing fields, wrong sums, duplicates, ambiguous dates, and files that must fail.

- **Tuning set:** 42 documents, 111 invoices. Used for prompts, rules and the choice of model.
- **Test set:** 84 documents, 225 invoices. No company name appears in both sets, and three of the
  nine page designs appear only here.

They are easier than real documents: clean fonts, English labels, no handwriting, folds or stains,
and one author for both the generator and the labels.

## Choice of model

30 PDF and image documents of the tuning set (43 invoices, 343 printed header values), run on the
final design for scans.

| Model | Wrong values | Wrong and not flagged | Median per invoice | Cost for 43 invoices |
|---|---|---|---|---|
| **Claude Haiku 5.5** | 0 | 0 | 6.3 s | $0.059 |
| GPT-6 Luna | 1 | 0 | 7.6 s | $0.040 |
| Mistral 5 Flash | 2 | 0 | 13.2 s | $0.043 |

Qwen4 35B and DeepSeek V4.1 Flash were tried on earlier versions of the pipeline. Qwen had the most
errors in its last run, and single invoices took DeepSeek up to 167 s. Gemini 3.8 Flash did not
finish within the 280 s limit. The differences between the three models in the table are small for
this number of invoices. The model is a setting and can be changed.

## Results on the test set

The first run is the honest result for unseen documents. It showed several general weaknesses, which
were then fixed. The second run uses the same documents, so it is **no longer an unseen test**: it
shows that the fixes work, not how new documents would do.

| Measure | First run | After the fixes |
|---|---|---|
| Documents processed (valid files) | 78 of 78 | 78 of 78 |
| Invoices found | 223 of 225 | 223 of 225 |
| Printed header values correct | **94.4%** (95% CI 93.2 to 95.4) | 98.2% (97.5 to 98.7) |
| The same without spreadsheets | 93.5% (91.5 to 95.1) | 95.6% (93.8 to 96.9) |
| Invoices with every header field right | 64.0% (57.5 to 70.0) | 91.6% (87.2 to 94.5) |
| Wrong header values | 4 of 1784 | 5 of 1784 |
| Values invented for empty fields | 1 of 459 | 1 of 459 |
| Line items, precision and recall | 98.9% and 98.0% | 99.0% and 97.7% |
| Planted problems detected | 16 of 18 | 18 of 18 |
| Wrong or invented values flagged for review | 4 of 5 | 6 of 6 |
| Invoices without a flag but with a field error | 16 of 101 | 0 of 140 |
| Invoices sent to review | 54.7% | 37.2% |
| Invalid files refused with the right reason | 6 of 6 | 6 of 6 |

**Success and failure rate.** All 78 valid documents were processed (failure rate 0%), and all 6
invalid files were refused.

### By field, first run and after the fixes

| Field | First run | After the fixes |
|---|---|---|
| Invoice number | 92.8% | 98.7% |
| Invoice date | 98.6% | 99.1% |
| Supplier name | 99.0% | 99.0% |
| Customer name | 93.8% | 97.9% |
| Currency | 93.7% | 93.7% |
| Subtotal | 94.0% | 99.5% |
| Tax | 98.7% | 98.2% |
| Discount | 100% | 100% |
| Shipping | 100% | 100% |
| Total | 83.3% | 99.1% |

### What the first run showed

| Problem | Fix |
|---|---|
| Total and subtotal columns with names such as "Payable" or "Net amt" were not recognised, and stayed empty | Amount columns are also found by arithmetic: subtotal + tax = total |
| "Our reference" was not accepted as the invoice number when there was no other | Prompt |
| Customers under "Consignee" or "Account of" were missed | Prompt |
| Excel forms with unusual labels were read badly | They are now read like a printed page |
| A payment date was taken for a missing invoice date, without a flag | Code looks at the labels around a date. The value is still returned, but goes to review |
| "Total (8 documents)" was read as an invoice | Such rows are recognised as totals |

### Remaining errors

32 header values are still missed or wrong, all on invoices that go to review:

- 13 come from one scan with two receipts on a single page, which is read as one invoice.
- 12 are currencies left empty on purpose: 8 invoices show only `$` and 4 only `Rs.`.
- 5 are names or numbers with a letter or digit wrong or missing, on scans and photos.
- 2 are missed tax amounts.

## Time and cost

Second run, 6 documents at a time, on an 8-core M2 laptop with 16 GB. Time from start to finish of
processing, including the AI calls.

| Type | Median | 95th percentile |
|---|---|---|
| All documents | 8.0 s | 23.8 s |
| Digital PDF | 7.8 s | 15.0 s |
| Scanned PDF | 10.9 s | 27.5 s |
| JPG | 11.5 s | 23.9 s |
| XLSX | 4.7 s | 6.3 s |
| CSV | 1.2 s | 3.2 s |

The AI cost was $0.139 for 78 documents, about $0.0018 each. Most of the time is spent waiting for
the model. For the 1000-page document see [test results](test-results.md).

## Limits of this evaluation

- No real documents, as said above.
- Small numbers: 18 planted problems and 6 invalid files allow only rough conclusions.
- 138 of the 225 test invoices come from spreadsheets, which are easier. That is why the figures
  without them are given.
- The confidence intervals treat values as independent, although values from one document are not.
- The model can answer slightly differently each time, so single values may change between runs.
- The summaries say "with uncommitted changes" because the folder with the previous results was not
  yet committed. The code was.
