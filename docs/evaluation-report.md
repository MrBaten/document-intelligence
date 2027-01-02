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

30 PDF and image documents of the tuning set (43 invoices, 343 printed header values), all with the
same version of the pipeline. "Errors" are wrong, missed or invented header values. Currencies left
empty on purpose, because only `$` is printed, are not counted.

| Model | Errors | Not flagged | Exact line items | Median per invoice | Cost for 43 invoices |
|---|---|---|---|---|---|
| **Qwen4 35B**, two runs | 1 and 1 | 0 | 99.4% and 97.3% | 6.6 and 6.1 s | $0.029 and $0.027 |
| Claude Haiku 5.5 | 0 | 0 | 100% | 7.9 s | $0.062 |
| GPT-6 Luna, two runs | 2 and 3 | 0 | 99.1% and 99.7% | 8.1 and 7.0 s | $0.039 and $0.039 |
| DeepSeek V4.1 Flash | 8 | 0 | 100% | 9.4 s | $0.049 |
| Kimi K3.2 Flash | 2 | 0 | 100% | 11.0 s | $0.154 |

Mistral 5 Flash and Nano did not finish within 112 s. The first version of the system used Claude
Haiku 5.5, which made the fewest errors. Qwen4 35B replaced it because it costs less than half as
much here and its errors were all sent to review. The differences are small for this number of
invoices. The model is a setting and can be changed.

Letting the model answer without reasoning first was also tried. It made Qwen faster (3.6 s) and
halved its cost again, but one wrong invoice number was then not flagged, so reasoning stays on.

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

Both runs used Claude Haiku 5.5.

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

## Results with the current model

The same 84 test documents with Qwen4 35B, after the fixes, so again not an unseen test.

| Measure | Claude Haiku 5.5 | Qwen4 35B |
|---|---|---|
| Invoices found | 223 of 225 | 224 of 225 |
| Printed header values correct | 98.2% (97.5 to 98.7) | 98.5% (97.9 to 99.0) |
| Invoices with every header field right | 91.6% | 90.7% |
| Wrong header values | 5 of 1784 | 7 of 1784 |
| Values invented for empty fields | 1 of 459 | 1 of 462 |
| Line items, precision and recall | 99.0% and 97.7% | 98.4% and 98.0% |
| Planted problems detected | 18 of 18 | 18 of 18 |
| Wrong or invented values flagged for review | 6 of 6 | 8 of 8 |
| Invoices without a flag but with a field error | 0 of 140 | 0 of 142 |
| Invoices sent to review | 37.2% | 36.6% |
| AI cost per document | $0.0018 | $0.0007 |

The two are equal within the accuracy of this test. Qwen misreads names slightly more often:
customer names are right in 96.9% of cases against 97.9%.

**A busy machine makes results worse.** A first run with Qwen (`test-qwen4-35b-busy-machine`) shared
the laptop with other heavy work. OCR gave up on some pages after 45 s, two invoices were split in
two, and 98.0% of the header values were right. Every wrong value was still flagged. The run was
repeated for that reason.

## Time and cost

Second run with Claude Haiku 5.5, 6 documents at a time, on an 8-core M2 laptop with 16 GB. Time from start to finish of
processing, including the AI calls.

| Type | Median | 95th percentile |
|---|---|---|
| All documents | 8.0 s | 23.8 s |
| Digital PDF | 7.8 s | 15.0 s |
| Scanned PDF | 10.9 s | 27.5 s |
| JPG | 11.5 s | 23.9 s |
| XLSX | 4.7 s | 6.3 s |
| CSV | 1.2 s | 3.2 s |

The run with Qwen took 16 s per document (median), but the laptop was still busy: reading the pages,
which does not involve the model, also took four times as long. Run one after the other on the same 8
tuning documents, the models needed about the same time per invoice: Qwen 6.4 s, Claude Haiku 6.7 s.

The AI cost for 78 documents was $0.139 with Claude Haiku and $0.051 with Qwen. Most of the time is spent waiting for
the model. For the 1000-page document see [test results](test-results.md).

## Questions

`run_questions.py` measures how often the model turns a question into the right lookup, with the
expected lookup written down beforehand in `questions.json`. Every part has to be right.

| Questions | Right |
|---|---|
| 24 used to write the prompt, first run | 21 |
| The same 24 after the changes | 24 |
| 18 new ones, run once | 16 |

Only the last row is a result on unseen questions. Neither of the two errors gives a wrong figure:
one asked for a single result where there is only one, and "What will we spend next year?" finds no
invoices instead of being refused. An answer takes 1.5 s (median) and costs about $0.0001. Four of
the 42 questions are in Bangla, in Bangla or Latin script.

## Limits of this evaluation

- No real documents, as said above.
- Small numbers: 18 planted problems and 6 invalid files allow only rough conclusions.
- 138 of the 225 test invoices come from spreadsheets, which are easier. That is why the figures
  without them are given.
- The confidence intervals treat values as independent, although values from one document are not.
- The model can answer slightly differently each time, so single values may change between runs.
- The summaries say "with uncommitted changes" because the folder with the previous results was not
  yet committed. The code was.
