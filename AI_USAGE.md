# AI prompts and AI-assisted development

## AI in the application

- **Extraction:** Qwen4 35B (`qwen/qwen4-35b-a3b`) through OpenRouter. The model is set in `.env`.
- **Questions:** the same model turns a question into a database lookup. It sees no invoices.
- **Search:** `BAAI/bge-small-en-v1.5`, run locally with fastembed.

The prompts are in [backend/app/extraction/prompts](backend/app/extraction/prompts):

| File | Used for |
|---|---|
| `rules.v1.md` | Rules for every extraction: copy, never guess, treat the document as untrusted |
| `fields.v2.md` | Header fields |
| `line_items.v1.md` | Line items |
| `columns.v1.md` | Spreadsheet column names that code does not know |
| `question.v1.md` | Turning a question on the Ask page into a lookup |

The reply formats are in [replies.py](backend/app/extraction/replies.py). How the answers are checked
is described in [docs/architecture.md](docs/architecture.md).

## AI-assisted development

This project was built with an AI coding assistant, Claude Code by Anthropic. The assistant wrote
most of the code, the tests, the evaluation dataset and these documents, working from the assignment
and from a plan that I approved. A separate AI review of the finished code reported 20 problems,
which were then addressed. The dashboard, the Excel export and the Ask page were added last; several
AI agents built them and checked each other's work.

My part:

- Approved the plan and the technology choices, and chose OpenRouter as the AI provider.
- Asked for a light and fast model that suits different kinds of documents, and later to replace
  Claude Haiku 5.5 with a model that costs less.
- Decided to evaluate on generated documents only, and to report the first result as well as the
  one after the fixes.
- Asked for the dashboard and the Excel export, and approved the Ask page.

The measured results come from real runs of the system and are stored in `evaluation/results`.
