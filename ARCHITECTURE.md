# Architecture

---

## System Split

```
┌────────────────────────────────────────────────────────────┐
│  LangGraph Pipeline  (writer, runs offline / nightly 2am) │
│                                                            │
│  reads  → clinical SQLite tables (existing, untouched)    │
│  reads  → patient_pipeline_config                         │
│  writes → patient_summary_audit                           │
│  writes → patient_summary_evaluation                      │
│  writes → patient_summaries                               │
└────────────────────────────────────────────────────────────┘
                           │
                     dialysis.db
                           │
┌────────────────────────────────────────────────────────────┐
│  FastAPI  (reader, always on)                             │
│  GET /summary/{patient_id}                                │
│  reads → patient_summaries (most recent row)              │
│  makes → ZERO LLM calls                                   │
└────────────────────────────────────────────────────────────┘
```

---

## LLM Routing by Environment

The `ENV` config value controls which LLM client the pipeline nodes use.
All nodes call `get_llm_client()` from `utils/llm_client.py` — same interface,
different backend.

| ENV | Provider | Model | Notes |
|-----|----------|-------|-------|
| `dev` | Groq | `llama-3.3-70b-versatile` | Fast, free tier, no Azure needed |
| `prod` | Azure OpenAI | `gpt-4.1` (2025-04-14) | 1M context, GA, enterprise SLA |

```python
# utils/llm_client.py

from openai import AzureOpenAI, OpenAI
from config import get_settings

def get_llm_client():
    settings = get_settings()
    if settings.env == "prod":
        return AzureOpenAI(
            api_key=settings.azure_openai_api_key,
            api_version=settings.azure_openai_api_version,   # "2025-04-01-preview"
            azure_endpoint=settings.azure_openai_endpoint,
        ), settings.azure_openai_deployment   # "gpt-4.1"
    else:
        # Groq uses the OpenAI-compatible endpoint
        return OpenAI(
            api_key=settings.groq_api_key,
            base_url="https://api.groq.com/openai/v1",
        ), settings.groq_model              # "llama-3.3-70b-versatile"


def llm_call(messages: list[dict], max_tokens: int, temperature: float) -> str:
    client, model = get_llm_client()
    response = client.chat.completions.create(
        model=model,
        messages=messages,
        max_tokens=max_tokens,
        temperature=temperature,
    )
    return response.choices[0].message.content
```

---

## SQLite Database Layout

```
dialysis.db
│
├── Clinical source tables (existing — read only, never modified by pipeline)
│   ├── labs_1
│   ├── meds
│   ├── hospitalizations
│   ├── access_complications
│   ├── missed_Tx
│   └── session_var_1kg
│
├── Audit tables (created by pipeline init, written per run)
│   ├── patient_pipeline_config      ← per-patient settings (USE_RAG, retry_threshold)
│   ├── patient_summary_audit        ← one row per patient per run — timing + errors
│   └── patient_summary_evaluation   ← one row per run — record counts + QA grade
│
└── Output table
    └── patient_summaries            ← final JSON + short summary (read by API)
```

### SQLite Compatibility Notes

Your audit table DDL uses SQL Server syntax (`UNIQUEIDENTIFIER`, `NEWID()`, `BIT`,
`GETDATE()`, `NVARCHAR`). For SQLite PoC, these are mapped as follows:

| SQL Server type | SQLite equivalent |
|----------------|------------------|
| `UNIQUEIDENTIFIER DEFAULT NEWID()` | `TEXT DEFAULT (lower(hex(randomblob(16))))` |
| `BIT DEFAULT 1` | `INTEGER DEFAULT 1` |
| `DATETIME DEFAULT GETDATE()` | `TEXT DEFAULT (datetime('now'))` |
| `NVARCHAR(MAX)` | `TEXT` |
| `INT` | `INTEGER` |
| `VARCHAR(n)` | `TEXT` |

The DDL in `utils/db.py` uses SQLite syntax. The Azure SQL DDL you designed
is used unchanged in production.

---

## LangGraph Node → Audit Table Column Mapping

Every node sets its own `{node}_status`, `{node}_start`, `{node}_end` in
`PipelineState`. The `finalize` node flushes all of these to `patient_summary_audit`
in a single INSERT.

| Node | status col | start col | end col |
|------|-----------|-----------|---------|
| `data_structuring` | `data_structuring_status` | `data_structuring_start` | `data_structuring_end` |
| `run_lab_analysis` | `run_lab_analysis_status` | `run_lab_analysis_start` | `run_lab_analysis_end` |
| `llm_summarization` | `llm_summarization_status` | `llm_summarization_start` | `llm_summarization_end` |
| `finalize` | `finalize_status` | `finalize_start` | `finalize_end` |

---

## Audit Table Write (finalize node)

```python
# pipeline/nodes/finalize.py — what gets written where

# 1. patient_summary_audit
INSERT INTO patient_summary_audit (
    patient_id, run_date, data_window_start, data_window_end,
    data_structuring_status, data_structuring_start, data_structuring_end,
    run_lab_analysis_status, run_lab_analysis_start, run_lab_analysis_end,
    llm_summarization_status, llm_summarization_start, llm_summarization_end,
    finalize_status, finalize_start, finalize_end,
    failed_node, error_message,
    retry_count, retry_status,
    error_queued, error_queued_at,
    total_duration_seconds
) VALUES (...)
→ returns audit_id

# 2. patient_summary_evaluation
INSERT INTO patient_summary_evaluation (
    patient_id, audit_id,
    evaluation_status, evaluation_start, evaluation_end,
    labs_record_count, meds_record_count, sessions_record_count,
    hospitalizations_count, missed_tx_count, access_complications_count,
    overall_grade, hallucination_detected, hallucination_detail,
    cosmos_document_id       ← NULL in PoC (Cosmos DB not wired up yet)
) VALUES (...)

# 3. patient_summaries
INSERT INTO patient_summaries (
    patient_id, generated_at, risk_level, risk_score,
    rag_used, summary_json, short_summary, evaluation_json,
    pipeline_version, lookback_days
) VALUES (...)
```

---

## RAG Integration Points

RAG touches exactly two nodes:

```
run_lab_analysis → sets abnormal_labs (query seeds)
        │
        ▼ (if use_rag=True)
rag_retrieval → Chroma query per domain → guideline_context string
        │
        ▼
llm_summarization → prompt_builder injects guideline_context
```

When `use_rag=False`: `rag_retrieval` node is bypassed via conditional edge.
`guideline_context = ""`, `guideline_chunks = []`.

---

## Risk Engine (run_lab_analysis node)

Pre-computed before any LLM call. The LLM cannot override the `risk_level`.

| Condition | Points |
|-----------|--------|
| K⁺ > 6.5 mEq/L | +25 |
| K⁺ 6.0–6.5 mEq/L | +15 |
| Hgb < 8 g/dL | +20 |
| Post-weight variance > 3 kg | +20 |
| Missed sessions ≥ 3 in 60 days | +15 |
| Hospitalization in last 30 days | +15 |
| Access complication in last 30 days | +10 |
| Phosphorus > 7 mg/dL | +10 |
| Albumin < 3.0 g/dL | +10 |

| Score | Risk Level |
|-------|-----------|
| 0–20 | LOW |
| 21–40 | MEDIUM |
| 41–65 | HIGH |
| 66–100 | CRITICAL |

---

## Error Handling

| Failure point | Behavior |
|--------------|----------|
| `data_structuring` fails | → `error_handler` → retry up to `retry_threshold` → write audit with `error_queued=True` |
| `run_lab_analysis` fails | → same as above |
| `llm_summarization` fails | → retry (exponential backoff) → on exhaustion, write FAILED audit row |
| Groq rate limit (429) | `llm_client.py` catches and retries with backoff before surfacing to graph |
| Azure OpenAI timeout | Same retry logic, same interface |
| `finalize` fails | Cannot retry safely — log error, do not write partial rows |
| API: no summary in DB | 404 with message to run pipeline |
| API: DB read error | 500, error logged server-side |
