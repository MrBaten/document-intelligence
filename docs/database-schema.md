# Database schema

PostgreSQL 17 with pgvector. Migrations are in `backend/alembic/versions`, models in
`backend/app/db/models.py`.

```mermaid
erDiagram
    users ||--o{ documents : uploads
    documents ||--o{ pages : has
    documents ||--o{ invoices : contains
    documents ||--o{ processing_events : logs
    documents ||--o{ chunks : "is searched by"
    invoices ||--o{ line_items : has
    invoices ||--o{ validation_issues : has
    invoices ||--o{ corrections : records
    invoices |o--o{ chunks : describes
    documents ||--o{ reconciliations : "is compared in"
    reconciliations ||--o{ reconciliation_items : has

    users {
        uuid id PK
        text email UK
        text password_hash
        int session_version
    }
    documents {
        uuid id PK
        text filename
        text stored_name UK
        text file_type
        text sha256
        text status
        text stage
        int pages_total
        int pages_done
        int segments_total
        int attempt
        int restarts
        text error_code
        numeric llm_cost_usd
        uuid uploaded_by FK
    }
    pages {
        uuid id PK
        uuid document_id FK
        int page_number
        text sheet_name
        text method
        text text
        float confidence
        text error
    }
    invoices {
        uuid id PK
        uuid document_id FK
        int position
        int page_start
        int page_end
        text invoice_number
        date invoice_date
        text supplier_name
        text customer_name
        text currency
        numeric subtotal
        numeric tax
        numeric discount
        numeric shipping
        numeric total
        text supplier_key
        text number_key
        bool needs_review
        jsonb extraction
        jsonb corrected_fields
        jsonb accepted_issues
        int version
    }
    line_items {
        uuid id PK
        uuid invoice_id FK
        int position
        text description
        numeric quantity
        numeric unit_price
        numeric amount
    }
    validation_issues {
        uuid id PK
        uuid invoice_id FK
        text code
        text severity
        text field
        text expected
        text actual
        bool accepted
    }
    corrections {
        uuid id PK
        uuid invoice_id FK
        uuid user_id FK
        text field
        text old_value
        text new_value
        timestamp created_at
    }
    processing_events {
        uuid id PK
        uuid document_id FK
        int attempt
        text stage
        text status
        text message
        int duration_ms
    }
    chunks {
        uuid id PK
        uuid document_id FK
        uuid invoice_id FK
        int page_number
        bool is_summary
        text text
        tsvector tsv
        vector embedding
    }
    reconciliations {
        uuid id PK
        uuid left_document_id FK
        uuid right_document_id FK
    }
    reconciliation_items {
        uuid id PK
        uuid reconciliation_id FK
        text result
        text matched_by
        jsonb left_values
        jsonb right_values
        jsonb differences
    }
```

- **One document, many invoices.** `position` is unique within a document, so an invoice cannot be
  stored twice.
- **`extraction`** is the model's result with evidence, page and confidence for every field. It
  never changes. The columns hold the current values.
- **`version`** makes the second of two simultaneous edits fail instead of overwriting the first.
- **`supplier_key` and `number_key`** are normalised forms for finding duplicates and matches.
- **Amounts** are `numeric(18, 4)`, never floating point.
- **Indexes:** GIN on `chunks.tsv` for keywords, HNSW on `chunks.embedding` for meaning, and
  ordinary indexes on supplier and number, date, total and status.
