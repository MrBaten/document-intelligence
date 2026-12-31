# Walkthrough

About 8 minutes. Before recording: start the system, sign in once, and put these files from
`evaluation/dataset/synthetic` in one folder:

- `test/digital_pdf-test-01.pdf`
- `test/scanned_pdf-test-02.pdf`
- `test/jpg-test-01.jpg`
- `test/xlsx-test-01.xlsx`
- `test/invalid-test-05.*` (wrong file type)

| Time | Show | Say |
|---|---|---|
| 0:00 | Documents page | What the system is for. The main rule: it never invents a value; what it cannot confirm goes to a person. |
| 0:30 | Architecture diagram | Upload, reading, extraction, checks, review. Two kinds of workers, so slow AI calls never hold up OCR. |
| 1:30 | Upload the five files | One is refused with a reason, the others continue. Progress updates by itself. |
| 2:15 | Open the scanned invoice | The page beside the fields. Every value has its source text, page and confidence. |
| 3:00 | An invoice with an issue | Expected against actual. Correct a value and save: the checks run again. Show the history. |
| 4:00 | Accept an issue | Some invoices really are printed wrong. The acceptance is dropped if the numbers change. |
| 4:30 | Search | An exact invoice number, then a description in other words with semantic search, then a filter. |
| 5:15 | Compare | Two documents: matched, different and missing invoices. |
| 6:00 | `docs/test-results.md` | 1000 pages, and what happens when a worker is killed. |
| 6:45 | `docs/evaluation-report.md` | 94.4% on unseen documents, what went wrong, and 98.5% now. Why the cheaper model was chosen. Say that no real documents were tested. |
| 7:30 | README, known limits | What you would do next. |

## Questions to be ready for

- Why Python and not NestJS? (architecture.md, Decisions)
- How do you know that a value was not made up? (evidence check, OCR against image)
- What happens if a worker dies halfway? (stored pages and invoices, stage lock, scheduler)
- Why does `$` go to review?
- Why report 94.4% when you have 98.5%?
- How would you run this for thousands of documents a day? (more workers, shared storage)
- Which part did AI write, and what did you check yourself?
