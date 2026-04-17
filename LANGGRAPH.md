# LangGraph Pipeline

The summarization pipeline is implemented as a **LangGraph `StateGraph`**.
Each pipeline stage is a named node. The graph compiles to a runnable that
accepts a `patient_id` and returns the completed `PipelineState`.

---

## Why LangGraph?

- Every node has an explicit name — maps 1:1 to the audit table columns
  (`data_structuring_status`, `run_lab_analysis_status`, etc.)
- Node start/end timestamps are captured automatically by the graph runner
  and written to `patient_summary_audit`
- Retry logic (`retry_count`, `retry_threshold`) is handled at the graph level
  via conditional edges — no manual try/except pyramids
- The RAG node is conditionally included at graph compile time based on `USE_RAG`
- Adding a new pipeline step = adding one node + one edge, nothing else changes

---

## State Schema (`pipeline/state.py`)

```python
from typing import TypedDict, Optional, Any
from datetime import datetime

class PipelineState(TypedDict):
    # ── Input ─────────────────────────────────────────────────────────────────
    patient_id:          int
    run_date:            str            # ISO timestamp, set at graph entry
    lookback_days:       int            # from config default or patient_pipeline_config
    env:                 str            # "dev" | "prod"

    # ── Patient config (from patient_pipeline_config table) ───────────────────
    use_rag:             bool           # per-patient override or global default
    retry_threshold:     int            # max retries before error queue

    # ── Audit tracking (mirrors patient_summary_audit columns) ────────────────
    data_structuring_status:   Optional[str]      # SUCCESS | FAILED
    data_structuring_start:    Optional[str]
    data_structuring_end:      Optional[str]

    run_lab_analysis_status:   Optional[str]
    run_lab_analysis_start:    Optional[str]
    run_lab_analysis_end:      Optional[str]

    llm_summarization_status:  Optional[str]
    llm_summarization_start:   Optional[str]
    llm_summarization_end:     Optional[str]

    finalize_status:           Optional[str]
    finalize_start:            Optional[str]
    finalize_end:              Optional[str]

    failed_node:         Optional[str]  # name of the node that failed
    error_message:       Optional[str]
    retry_count:         int            # current retry count
    retry_status:        bool           # True if this run is a retry

    # ── Data layer ────────────────────────────────────────────────────────────
    structured_data:     Optional[dict]  # all 6 clinical tables, filtered + shaped
    data_window_start:   Optional[str]   # actual earliest date found in data
    data_window_end:     Optional[str]   # actual latest date found in data

    # Record counts (written to patient_summary_evaluation)
    labs_record_count:            int
    meds_record_count:            int
    sessions_record_count:        int
    hospitalizations_count:       int
    missed_tx_count:              int
    access_complications_count:   int

    # ── Risk engine ───────────────────────────────────────────────────────────
    risk_level:          Optional[str]   # LOW | MEDIUM | HIGH | CRITICAL
    risk_score:          int
    risk_factors:        list[str]
    critical_flags:      list[str]
    abnormal_labs:       list[dict]
    lab_analysis:        Optional[dict]

    # ── RAG (populated only when use_rag=True) ────────────────────────────────
    guideline_context:   str            # formatted prompt block, "" if RAG off
    guideline_chunks:    list[dict]     # raw chunks for evaluator citation check

    # ── LLM outputs ───────────────────────────────────────────────────────────
    summary_json:        Optional[dict]
    short_summary:       Optional[str]
    evaluation:          Optional[dict]

    # ── Finalize ──────────────────────────────────────────────────────────────
    audit_id:            Optional[str]  # UNIQUEIDENTIFIER written to audit table
    db_summary_row_id:   Optional[int]  # row id in patient_summaries
    total_duration_seconds: Optional[int]
```

---

## Node Map

```
graph.py — StateGraph node definitions

START
  │
  ▼
┌──────────────────────────────────────────────────────┐
│  load_patient_config                                 │
│  reads patient_pipeline_config for this patient_id  │
│  sets: use_rag, retry_threshold, lookback_days       │
└────────────────────────┬─────────────────────────────┘
                         │
                         ▼
┌──────────────────────────────────────────────────────┐
│  data_structuring                                    │
│  audit col: data_structuring_status / start / end   │
│  reads: labs_1, meds, hospitalizations,              │
│          access_complications, missed_Tx,            │
│          session_var_1kg                             │
│  sets: structured_data, record counts,               │
│        data_window_start, data_window_end            │
└────────────────────────┬─────────────────────────────┘
                         │ SUCCESS
                         ▼ FAILED → error_handler
┌──────────────────────────────────────────────────────┐
│  run_lab_analysis                                    │
│  audit col: run_lab_analysis_status / start / end   │
│  pure Python, no LLM                                │
│  sets: risk_level, risk_score, risk_factors,         │
│        critical_flags, abnormal_labs, lab_analysis  │
└────────────────────────┬─────────────────────────────┘
                         │ SUCCESS
                         ▼ FAILED → error_handler
                         │
              ┌──────────┴──────────┐
              │  use_rag=True       │  use_rag=False
              ▼                    ▼
┌─────────────────────┐    sets guideline_context=""
│  rag_retrieval      │    guideline_chunks=[]
│  Chroma query       │    → skip to llm_summarization
│  per abnormal domain│
│  sets: guideline_   │
│  context, chunks    │
└──────────┬──────────┘
           │
           ▼
┌──────────────────────────────────────────────────────┐
│  llm_summarization                                   │
│  audit col: llm_summarization_status / start / end  │
│  LLM call #1 — summarizer                           │
│  LLM call #2 — short_summary (if USE_SHORT_SUMMARY) │
│  LLM call #3 — evaluation   (if USE_EVALUATION)     │
│  sets: summary_json, short_summary, evaluation       │
└────────────────────────┬─────────────────────────────┘
                         │ SUCCESS
                         ▼ FAILED → error_handler (with retry logic)
┌──────────────────────────────────────────────────────┐
│  finalize                                            │
│  audit col: finalize_status / start / end            │
│  writes patient_summary_audit                        │
│  writes patient_summary_evaluation                  │
│  writes patient_summaries                           │
│  sets: audit_id, db_summary_row_id,                  │
│        total_duration_seconds                        │
└────────────────────────┬─────────────────────────────┘
                         │
                         ▼
                        END

         ┌──────────────────────────────┐
         │  error_handler               │
         │  captures failed_node,       │
         │  error_message               │
         │  checks retry_count vs       │
         │  retry_threshold             │
         │  if retry_count < threshold  │
         │    → increments retry_count  │
         │    → re-routes to failed     │
         │      node                    │
         │  if retry_count >= threshold │
         │    → sets error_queued=True  │
         │    → writes audit row        │
         │    → END                     │
         └──────────────────────────────┘
```

---

## Graph Definition (`pipeline/graph.py`)

```python
from langgraph.graph import StateGraph, END
from pipeline.state import PipelineState
from pipeline.nodes.data_structuring import data_structuring_node
from pipeline.nodes.lab_analysis import lab_analysis_node
from pipeline.nodes.rag_retrieval import rag_retrieval_node
from pipeline.nodes.llm_summarization import llm_summarization_node
from pipeline.nodes.evaluation import evaluation_node
from pipeline.nodes.finalize import finalize_node
from pipeline.nodes.error_handler import error_handler_node
from config import get_settings

settings = get_settings()


def should_run_rag(state: PipelineState) -> str:
    return "rag_retrieval" if state["use_rag"] else "llm_summarization"


def check_node_success(node_name: str):
    """Returns a conditional edge function that routes to error_handler on failure."""
    status_key = f"{node_name}_status"
    def _check(state: PipelineState) -> str:
        if state.get(status_key) == "FAILED":
            return "error_handler"
        return "next"
    return _check


def should_retry_or_queue(state: PipelineState) -> str:
    if state["retry_count"] < state["retry_threshold"]:
        return state["failed_node"]   # re-route to the failed node
    return "finalize"                 # write error state and end


def build_graph() -> StateGraph:
    graph = StateGraph(PipelineState)

    # Register nodes
    graph.add_node("load_patient_config",  load_patient_config_node)
    graph.add_node("data_structuring",     data_structuring_node)
    graph.add_node("run_lab_analysis",     lab_analysis_node)
    graph.add_node("rag_retrieval",        rag_retrieval_node)
    graph.add_node("llm_summarization",    llm_summarization_node)
    graph.add_node("finalize",             finalize_node)
    graph.add_node("error_handler",        error_handler_node)

    # Entry
    graph.set_entry_point("load_patient_config")

    # Edges
    graph.add_edge("load_patient_config", "data_structuring")

    graph.add_conditional_edges(
        "data_structuring",
        check_node_success("data_structuring"),
        {"next": "run_lab_analysis", "error_handler": "error_handler"},
    )

    graph.add_conditional_edges(
        "run_lab_analysis",
        check_node_success("run_lab_analysis"),
        {"next": "rag_or_llm", "error_handler": "error_handler"},
    )

    # RAG branch
    graph.add_conditional_edges(
        "rag_or_llm",
        should_run_rag,
        {"rag_retrieval": "rag_retrieval", "llm_summarization": "llm_summarization"},
    )

    graph.add_edge("rag_retrieval", "llm_summarization")

    graph.add_conditional_edges(
        "llm_summarization",
        check_node_success("llm_summarization"),
        {"next": "finalize", "error_handler": "error_handler"},
    )

    # Retry or queue
    graph.add_conditional_edges(
        "error_handler",
        should_retry_or_queue,
        {
            "data_structuring":  "data_structuring",
            "run_lab_analysis":  "run_lab_analysis",
            "llm_summarization": "llm_summarization",
            "finalize":          "finalize",
        },
    )

    graph.add_edge("finalize", END)

    return graph.compile()
```

---

## Node → Audit Column Mapping

Each node writes its own status/start/end to `PipelineState`.
The `finalize` node flushes the full state to `patient_summary_audit`.

| Node | `_status` col | `_start` col | `_end` col |
|------|--------------|-------------|-----------|
| `data_structuring` | `data_structuring_status` | `data_structuring_start` | `data_structuring_end` |
| `run_lab_analysis` | `run_lab_analysis_status` | `run_lab_analysis_start` | `run_lab_analysis_end` |
| `llm_summarization` | `llm_summarization_status` | `llm_summarization_start` | `llm_summarization_end` |
| `finalize` | `finalize_status` | `finalize_start` | `finalize_end` |

The `rag_retrieval` node has no dedicated audit columns (it is part of the
`llm_summarization` phase from the audit table's perspective). Its timing is
captured inside `llm_summarization_start`.

---

## Entry Point (`pipeline/main.py`)

```python
import argparse
from datetime import datetime, timezone
from pipeline.graph import build_graph
from config import get_settings

def run(patient_id: int):
    settings = get_settings()
    graph = build_graph()

    initial_state = {
        "patient_id":        patient_id,
        "run_date":          datetime.now(timezone.utc).isoformat(),
        "lookback_days":     settings.lookback_days,
        "env":               settings.env,
        "use_rag":           settings.use_rag,          # overridden by load_patient_config node
        "retry_threshold":   settings.default_retry_threshold,
        "retry_count":       0,
        "retry_status":      False,
        "risk_score":        0,
        "risk_factors":      [],
        "critical_flags":    [],
        "abnormal_labs":     [],
        "guideline_context": "",
        "guideline_chunks":  [],
        "labs_record_count":           0,
        "meds_record_count":           0,
        "sessions_record_count":       0,
        "hospitalizations_count":      0,
        "missed_tx_count":             0,
        "access_complications_count":  0,
    }

    result = graph.invoke(initial_state)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--patient_id", type=int, required=True)
    args = parser.parse_args()
    run(args.patient_id)
```

---

## Retry Flow Example

Patient 1001, `retry_threshold=3`, LLM call fails on first attempt:

```
run #1:  llm_summarization → FAILED → error_handler
         retry_count=0 < 3 → increment to 1
         re-route → llm_summarization (retry)

run #1:  llm_summarization → FAILED → error_handler
         retry_count=1 < 3 → increment to 2
         re-route → llm_summarization (retry)

run #1:  llm_summarization → SUCCESS
         → finalize → writes audit row with retry_count=2, retry_status=True

If all retries exhausted (retry_count=3):
         → finalize writes error state
         → error_queued=True, error_queued_at=now()
         → audit row shows failed_node="llm_summarization", error_message="..."
```

The nightly job sees `error_queued=True` for this patient and can alert
or schedule a manual review without re-running the full pipeline.
