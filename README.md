# Dialysis Clinical Summarization PoC

AI-powered clinical summarization pipeline for nephrology / dialysis units.  
Built with **LangGraph** — each pipeline stage is a named graph node.  
Uses **Groq (dev)** or **Azure OpenAI GPT-4.1 (prod)** based on `ENV` in config.  
Reads existing patient data from SQLite, writes results to three audit tables,  
and exposes a single read-only FastAPI endpoint.

---

## Core Design

```
Pipeline (LangGraph graph, runs offline / nightly)
    reads  → clinical SQLite tables (existing, not modified)
    reads  → patient_pipeline_config  (per-patient USE_RAG + retry settings)
    writes → patient_summary_audit    (node-level timing + error tracking)
    writes → patient_summary_evaluation (record counts + QA grades)
    writes → patient_summaries        (final JSON + short summary)

API (FastAPI, read-only)
    GET /summary/{patient_id}
    reads  → patient_summaries (most recent row)
    makes  → zero LLM calls
```

---

## Project Structure

```
dialysis-summarizer/
│
├── README.md
├── ARCHITECTURE.md
├── DATA_DICTIONARY.md
├── PROMPTS.md
├── EVALUATION.md
├── RAG_PIPELINE.md
├── LANGGRAPH.md                         ← LangGraph node map + state schema
│
├── config.py                            ← all settings, ENV flag, LLM client factory
├── .env.example
│
├── pipeline/
│   ├── graph.py                         ← LangGraph StateGraph definition
│   ├── state.py                         ← PipelineState TypedDict
│   ├── nodes/
│   │   ├── data_structuring.py          ← node: fetch + structure all 6 tables
│   │   ├── lab_analysis.py              ← node: risk engine + abnormal lab flags
│   │   ├── rag_retrieval.py             ← node: Chroma query (skipped if USE_RAG=false)
│   │   ├── llm_summarization.py         ← node: Groq/AzureOAI → summary_json
│   │   ├── short_summary.py             ← node: Groq/AzureOAI → short_summary text
│   │   ├── evaluation.py                ← node: Groq/AzureOAI → evaluation_json
│   │   └── finalize.py                  ← node: write all 3 audit tables to SQLite
│   └── main.py                          ← entry point: compile graph + run for patient_id
│
├── rag/
│   ├── ingest.py
│   ├── retriever.py
│   ├── query_builder.py
│   └── chunk_schema.py
│
├── prompts/
│   └── prompts.py
│
├── api/
│   ├── main.py                          ← FastAPI app
│   └── schemas.py                       ← Pydantic response models
│
├── utils/
│   ├── llm_client.py                    ← LLM client factory (Groq or Azure OpenAI)
│   ├── db.py                            ← SQLite connection helpers
│   ├── helpers.py
│   └── exceptions.py
│
└── guidelines/                          ← KDOQI/KDIGO PDFs (gitignored)
    └── chroma_db/                       ← Chroma vector store (gitignored)
```

---

## Quickstart

```bash
# 1. Install core
pip install langgraph groq openai fastapi uvicorn pydantic-settings python-dotenv

# 2. Install RAG (only if USE_RAG=true)
pip install chromadb sentence-transformers pdfplumber

# 3. Configure
cp .env.example .env
# Set GROQ_API_KEY (dev) or AZURE_OPENAI_* vars (prod)
# Set ENV=dev or ENV=prod

# 4. Create audit tables (clinical tables already exist in your DB)
python utils/db.py --init-audit-tables

# 5. (Optional) Ingest guidelines
python rag/ingest.py

# 6. Run pipeline for a patient
python pipeline/main.py --patient_id 1001

# 7. Start API
uvicorn api.main:app --reload --port 8000

# 8. Get summary
curl http://localhost:8000/summary/1001
```

---

## LLM Routing by Environment

| ENV | LLM | Model | Use Case |
|-----|-----|-------|----------|
| `dev` | Groq | `llama-3.3-70b-versatile` | Local development, fast iteration |
| `prod` | Azure OpenAI | `gpt-4.1` (2025-04-14) | Production, enterprise, audit trail |

Switching is a single env var change: `ENV=prod`. The LLM client factory in
`utils/llm_client.py` handles the rest — same interface for all pipeline nodes.

---

## Audit Tables (new — you own the schema)

| Table | Written by | Purpose |
|-------|-----------|---------|
| `patient_pipeline_config` | Manual / admin | Per-patient USE_RAG + retry settings |
| `patient_summary_audit` | `finalize.py` node | Node-level timing, error tracking, retry state |
| `patient_summary_evaluation` | `finalize.py` node | Record counts, QA grade, hallucination flag |

The `patient_summaries` table holds the actual output (summary JSON + short summary).

---

## Feature Flags

Flags are resolved in this priority order:
1. `patient_pipeline_config.use_rag` for this `patient_id` (per-patient override)
2. `USE_RAG` in `.env` (global default)

| Flag | false | true |
|------|-------|------|
| `USE_RAG` | System prompt thresholds only | Chroma retrieval + guideline citation |
| `USE_EVALUATION` | Skip eval node | LLM QA review stored in audit table |
| `USE_SHORT_SUMMARY` | JSON only | + 120–180 word narrative |
