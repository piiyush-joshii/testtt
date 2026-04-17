# Data Dictionary

---

## Table Categories

| Category | Tables | Owner |
|----------|--------|-------|
| Clinical source | `labs_1` `meds` `hospitalizations` `access_complications` `missed_Tx` `session_var_1kg` | Existing — read only |
| Audit — config | `patient_pipeline_config` | Created by `utils/db.py --init-audit-tables` |
| Audit — run | `patient_summary_audit` | Written by `finalize` node |
| Audit — quality | `patient_summary_evaluation` | Written by `finalize` node |
| Output | `patient_summaries` | Written by `finalize` node, read by API |

---

## Audit Table: `patient_pipeline_config`

Per-patient configuration. Overrides global `.env` flags for individual patients.

```sql
-- SQLite version (PoC)
CREATE TABLE patient_pipeline_config (
    patient_id        INTEGER NOT NULL,
    retry_threshold   INTEGER DEFAULT 3,
    use_rag           INTEGER DEFAULT 1,     -- 1=TRUE, 0=FALSE
    created_at        TEXT    DEFAULT (datetime('now')),
    created_by        TEXT
);
```

| Column | Description |
|--------|-------------|
| `patient_id` | Patient identifier — must exist in clinical tables |
| `retry_threshold` | Max LLM retry attempts before error queue (default 3) |
| `use_rag` | Per-patient RAG override — takes priority over global `USE_RAG` in `.env` |
| `created_at` | When this config row was inserted |
| `created_by` | Who inserted it (admin username or service name) |

**Resolution order for `use_rag`:**
1. Row exists in `patient_pipeline_config` for this `patient_id` → use that value
2. No row → fall back to `USE_RAG` in `.env`

---

## Audit Table: `patient_summary_audit`

One row per patient per pipeline run. Written by the `finalize` LangGraph node.
Captures node-level timing, error details, and retry state.

```sql
-- SQLite version (PoC)
CREATE TABLE patient_summary_audit (
    audit_id                    TEXT    PRIMARY KEY DEFAULT (lower(hex(randomblob(16)))),
    patient_id                  INTEGER NOT NULL,
    run_date                    TEXT    NOT NULL,
    data_window_start           TEXT,
    data_window_end             TEXT,
    -- Node tracking
    data_structuring_status     TEXT,           -- SUCCESS | FAILED
    data_structuring_start      TEXT,
    data_structuring_end        TEXT,
    run_lab_analysis_status     TEXT,
    run_lab_analysis_start      TEXT,
    run_lab_analysis_end        TEXT,
    llm_summarization_status    TEXT,
    llm_summarization_start     TEXT,
    llm_summarization_end       TEXT,
    finalize_status             TEXT,
    finalize_start              TEXT,
    finalize_end                TEXT,
    -- Error tracking
    failed_node                 TEXT,
    error_message               TEXT,
    -- Retry tracking
    retry_count                 INTEGER DEFAULT 0,
    retry_status                INTEGER DEFAULT 0,  -- 1=was a retry run
    -- Error queue
    error_queued                INTEGER DEFAULT 0,
    error_queued_at             TEXT,
    total_duration_seconds      INTEGER
);

CREATE INDEX idx_audit_patient_id ON patient_summary_audit(patient_id);
CREATE INDEX idx_audit_run_date   ON patient_summary_audit(run_date);
```

| Column | Description |
|--------|-------------|
| `audit_id` | Primary key — UUID equivalent in SQLite |
| `patient_id` | FK to clinical tables |
| `run_date` | ISO timestamp when the graph was invoked |
| `data_window_start / end` | Actual earliest/latest dates found in the fetched data |
| `{node}_status` | `SUCCESS` or `FAILED` per LangGraph node |
| `{node}_start / end` | ISO timestamps captured at node entry/exit |
| `failed_node` | Name of the node that caused a FAILED run |
| `error_message` | Exception message or LLM error detail |
| `retry_count` | How many retries occurred before this row was written |
| `retry_status` | `1` if this is a retry run (not a first-attempt run) |
| `error_queued` | `1` if retries exhausted and run was sent to error queue |
| `error_queued_at` | Timestamp when error queue flag was set |
| `total_duration_seconds` | Wall-clock time from graph entry to `finalize` end |

---

## Audit Table: `patient_summary_evaluation`

One row per pipeline run. Written by the `finalize` node.
Captures record counts and LLM evaluation quality output.

```sql
-- SQLite version (PoC)
CREATE TABLE patient_summary_evaluation (
    evaluation_id               TEXT    PRIMARY KEY DEFAULT (lower(hex(randomblob(16)))),
    patient_id                  INTEGER NOT NULL,
    audit_id                    TEXT    NOT NULL,   -- FK to patient_summary_audit
    -- Evaluation timing
    evaluation_status           TEXT,               -- SUCCESS | SKIPPED | FAILED
    evaluation_start            TEXT,
    evaluation_end              TEXT,
    -- Record counts (from data_structuring node)
    labs_record_count           INTEGER,
    meds_record_count           INTEGER,
    sessions_record_count       INTEGER,
    hospitalizations_count      INTEGER,
    missed_tx_count             INTEGER,
    access_complications_count  INTEGER,
    -- Quality output (from evaluation node)
    overall_grade               TEXT,               -- PASS | WARN | FAIL
    hallucination_detected      INTEGER,            -- 1=TRUE, 0=FALSE
    hallucination_detail        TEXT,
    -- Cosmos DB output ID (production, NULL in PoC)
    cosmos_document_id          TEXT
);

CREATE INDEX idx_eval_patient_id ON patient_summary_evaluation(patient_id);
CREATE INDEX idx_eval_audit_id   ON patient_summary_evaluation(audit_id);
```

| Column | Description |
|--------|-------------|
| `evaluation_id` | Primary key |
| `audit_id` | FK to `patient_summary_audit.audit_id` — links quality to run |
| `evaluation_status` | `SUCCESS` / `SKIPPED` (if `USE_EVALUATION=false`) / `FAILED` |
| `evaluation_start / end` | Timestamps for the evaluation LLM call |
| `*_record_count` | How many rows were fetched per clinical table for this run |
| `overall_grade` | `PASS` / `WARN` / `FAIL` from the LLM evaluator |
| `hallucination_detected` | `1` if evaluator found values not in source data |
| `hallucination_detail` | JSON string listing the hallucinated values |
| `cosmos_document_id` | For future Cosmos DB integration — NULL in PoC |

---

## Output Table: `patient_summaries`

The table the FastAPI endpoint reads from.

```sql
CREATE TABLE patient_summaries (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    patient_id       INTEGER NOT NULL,
    generated_at     TEXT    NOT NULL,
    risk_level       TEXT    NOT NULL,
    risk_score       INTEGER NOT NULL,
    rag_used         INTEGER NOT NULL DEFAULT 0,
    summary_json     TEXT    NOT NULL,
    short_summary    TEXT,
    evaluation_json  TEXT,
    pipeline_version TEXT    NOT NULL DEFAULT '0.1.0',
    lookback_days    INTEGER NOT NULL DEFAULT 60
);

CREATE INDEX idx_summaries_patient_id   ON patient_summaries(patient_id);
CREATE INDEX idx_summaries_generated_at ON patient_summaries(generated_at);
```

### API Read Query

```sql
SELECT * FROM patient_summaries
WHERE  patient_id = :patient_id
ORDER  BY generated_at DESC
LIMIT  1;
```

---

## Clinical Source Tables (existing, read-only)

All queries: `WHERE PATIENT_ID = ? AND {date_col} >= DATE('now', '-60 days')`

### `labs_1`
| Column | Type | Description |
|--------|------|-------------|
| `PATIENT_ID` | INT | FK |
| `SHORT_DESC` | TEXT | Lab name (e.g. "Hemoglobin", "Potassium") |
| `LAB_DATE_TIME` | DATETIME | Draw timestamp |
| `LAB_TEST_RESULT` | FLOAT | Result value |
| `TEST_RESULT_UNITS` | TEXT | Unit (e.g. "g/dL") |
| `REFERENCE_RANGE` | TEXT | Normal range string |

| Biomarker | Normal | Critical | RAG Domain |
|-----------|--------|----------|------------|
| Hemoglobin | 10–12 g/dL | < 8 | `anemia` |
| Ferritin | 200–800 ng/mL | < 100 or > 1200 | `anemia` |
| TSAT | 20–50% | < 15% | `anemia` |
| Potassium | 3.5–5.5 mEq/L | > 6.5 | `electrolytes` |
| Phosphorus | 3.5–5.5 mg/dL | > 7.0 | `mbd` |
| Calcium (corrected) | 8.4–9.5 mg/dL | > 10.5 or < 7.5 | `mbd` |
| PTH | 150–600 pg/mL | > 1000 | `mbd` |
| Albumin | 3.5–5.0 g/dL | < 3.0 | `nutrition` |
| Bicarbonate | 22–29 mEq/L | < 18 | `electrolytes` |
| Kt/V | ≥ 1.2 | < 1.0 | `adequacy` |
| URR | ≥ 65% | < 55% | `adequacy` |

### `meds`
| Column | Description |
|--------|-------------|
| `PATIENT_ID` | FK |
| `BRAND_NAME` | Trade name |
| `LABEL_NAME` | Generic name |
| `FIRST_DOSE_DATE_TIME` | Start date |
| `STOP_DATE_TIME` | Stop date — NULL = currently active |
| `DOSE` / `DOSE_UNIT_DESC` | Dose amount + unit |
| `FREQUENCY_CODE` | e.g. "TIW", "QD" |
| `ROUTE_DESC` | e.g. "IV", "ORAL" |

### `hospitalizations`
| Column | Description |
|--------|-------------|
| `PATIENT_ID` | FK |
| `NO_SHOW_TYPE` | Admission category |
| `HOSPITAL_NAME` | Admitting hospital |
| `HOSPITALIZED_START_DATE` | Admission date |
| `HOSPITALIZED_END_DATE` | Discharge date (NULL = still admitted) |

### `access_complications`
| Column | Description |
|--------|-------------|
| `PATIENT_ID` | FK |
| `TYPE_DESCRIPTION` | Access type (AV Fistula / AV Graft / Tunneled CVC) |
| `ACCESS_COMPLICATION` | Thrombosis / Infection / Stenosis etc. |
| `COMPLICATION_DATE` | Date identified |
| `ACCESS_INTERVENTION` | What was done |
| `COMMENTS` | Free-text notes |

### `missed_Tx`
| Column | Description |
|--------|-------------|
| `PATIENT_ID` | FK |
| `DATETIME` | Date/time of missed session |
| `SESSION_NOTES` | Documented reason |

### `session_var_1kg`
| Column | Description |
|--------|-------------|
| `PATIENT_ID` | FK |
| `SESSION_DATE` | Dialysis session date |
| `POST_WEIGHT_AFTER_DIALYSIS_SESSION` | Actual post-dialysis weight (kg) |
| `PRESCRIBED_TARGET_DRY_WEIGHT` | Prescribed dry weight goal (kg) |

Derived: `variance_kg = POST_WEIGHT - PRESCRIBED_TARGET_DRY_WEIGHT`
