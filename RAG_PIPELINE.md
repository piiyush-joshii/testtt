# RAG Pipeline — Clinical Guidelines Retrieval

Opt-in via `USE_RAG=true` in `.env` (global default) or `patient_pipeline_config.use_rag=1`
(per-patient override). When disabled, the `rag_retrieval` LangGraph node is bypassed
via a conditional edge — no Chroma imports, no sentence-transformers needed.

---

## LangGraph Integration

```
run_lab_analysis node
        │ sets abnormal_labs (query seeds per domain)
        │
        ▼  conditional edge: use_rag?
        │
        ├── True  → rag_retrieval node
        │              Chroma query per abnormal domain
        │              sets state["guideline_context"]
        │              sets state["guideline_chunks"]
        │              → llm_summarization node
        │
        └── False → llm_summarization node
                       guideline_context = ""
                       guideline_chunks = []
```

The `rag_retrieval` node has no dedicated audit columns.
Its timing is absorbed into `llm_summarization_start` from the audit table's perspective.

---

## Per-Patient RAG Override

`patient_pipeline_config.use_rag` takes priority over the global `.env` flag.

```python
# pipeline/nodes/load_patient_config.py (runs first in graph)

row = db.query(
    "SELECT use_rag, retry_threshold FROM patient_pipeline_config WHERE patient_id = ?",
    patient_id
)
if row:
    state["use_rag"] = bool(row["use_rag"])
    state["retry_threshold"] = row["retry_threshold"]
else:
    # Fall back to global settings
    state["use_rag"] = settings.use_rag
    state["retry_threshold"] = settings.default_retry_threshold
```

This means you can enable RAG for specific high-complexity patients while keeping
it disabled globally for speed.

---

## Chunk Document Schema (`rag/chunk_schema.py`)

```python
from pydantic import BaseModel
from typing import Optional

class GuidelineChunk(BaseModel):
    id: str                     # "kdigo_anemia_s2_r1"
    domain: str                 # "anemia"|"adequacy"|"mbd"|"access"|"electrolytes"|"nutrition"
    biomarkers: list[str]       # ["hemoglobin", "ferritin", "TSAT"]
    guideline: str              # "KDIGO 2012"
    guideline_short: str        # "kdigo_anemia"
    section: str                # "2.1"
    year: int                   # 2012
    source_pdf: str             # "kdigo_anemia_2012.pdf"
    recommendation_number: Optional[str]
    grade: Optional[str]        # "1A"|"1B"|"1C"|"2A"|"2B"|"2C"|"NOT GRADED"
    text: str                   # 150-400 tokens, recommendation + rationale together
    threshold_values: Optional[dict]   # {"hemoglobin_min": 9.0, "unit": "g/dL"}
    clinical_action: Optional[str]     # one-sentence distillation
```

---

## Chroma Collections (one per domain)

| Collection | Guidelines | Biomarkers |
|------------|-----------|-----------|
| `kdoqi_anemia` | KDOQI 2006, KDIGO 2012 | Hgb, Ferritin, TSAT, ESA, IV iron |
| `kdoqi_adequacy` | KDOQI 2015 | Kt/V, URR, session length |
| `kdigo_mbd` | KDIGO 2017 | PTH, Phosphorus, Calcium, Vitamin D, Cinacalcet |
| `kdoqi_access` | KDOQI 2019 | AV fistula, AV graft, CVC, thrombosis |
| `kdigo_electrolytes` | KDIGO CKD 2012 | Potassium, Bicarbonate, Sodium |
| `kdigo_nutrition` | KDOQI Nutrition 2020 | Albumin, BMI, protein |

---

## Ingestion (`rag/ingest.py`) — run once

```
guidelines/ PDFs
    → pdfplumber text extraction
    → section/recommendation detection (regex)
    → chunk per recommendation (never split from rationale)
    → metadata tagging (grade, biomarkers, domain, thresholds)
    → embed: all-MiniLM-L6-v2 (dev) / text-embedding-3-small (prod)
    → Chroma upsert → guidelines/chroma_db/
```

**Chunking rules:**
- Never split a recommendation from its rationale
- Min 80 tokens, max 450 tokens
- Tables → separate chunks with `grade="TABLE"`

---

## Runtime Query Construction

Built from `state["abnormal_labs"]` by `rag/query_builder.py`:

| Abnormal Flag | Domain | Query |
|---------------|--------|-------|
| Hgb = 7.8 g/dL | `anemia` | "Hemoglobin 7.8 below 10 ESA initiation threshold anemia" |
| PTH = 850 pg/mL | `mbd` | "PTH 850 elevated secondary hyperparathyroidism 150-600 calcimimetic" |
| K⁺ = 6.4 mEq/L | `electrolytes` | "Potassium 6.4 hyperkalemia dangerous dialysis management" |
| Kt/V = 0.9 | `adequacy` | "Kt/V 0.9 inadequate below 1.2 KDOQI session prescription" |
| CVC thrombosis | `access` | "tunneled CVC thrombosis fistula first intervention recommendation" |

Retrieval: semantic search + `WHERE domain = "{domain}"` metadata filter → top_k=3.

---

## Prompt Injection

```
=== RELEVANT GUIDELINES ===
Reference guideline ID and grade in recommendations for domains listed below.

[KDIGO 2012 Anemia | Section 2.1.1 | Grade 2C]
We suggest ESA therapy when Hgb falls between 9.0–10.0 g/dL...
Clinical action: Initiate ESA when Hgb falls between 9.0–10.0 g/dL
```

---

## Install (RAG only)

```bash
pip install chromadb sentence-transformers pdfplumber
```

All RAG imports are guarded in `rag_retrieval` node:
```python
if settings.use_rag:
    from rag.retriever import retrieve_guidelines
```

---

## Re-ingestion Policy

| Trigger | Command |
|---------|---------|
| New PDF | `python rag/ingest.py --collection kdoqi_anemia` |
| Updated guideline | `python rag/ingest.py --reset --collection kdigo_mbd` |
| Embedding model change | `python rag/ingest.py --reset-all` |
