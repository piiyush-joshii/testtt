"""
pipeline/state.py — PipelineState TypedDict.

This is the schema for the LangGraph state that flows through every node.
Fields mirror the audit table columns so the finalize node can flush state
directly to patient_summary_audit / patient_summary_evaluation / patient_summaries.
"""

from typing import TypedDict, Optional


class PipelineState(TypedDict):
    # ── Input ────────────────────────────────────────────────────────────────
    patient_id: int
    run_date: str                      # ISO timestamp, set at graph entry
    lookback_days: int                 # from config or patient_pipeline_config
    env: str                           # "dev" | "prod"

    # ── Patient config (from patient_pipeline_config table) ──────────────────
    use_rag: bool                      # per-patient override or global default
    retry_threshold: int               # max retries before error queue

    # ── Audit tracking (mirrors patient_summary_audit columns) ───────────────
    data_structuring_status: Optional[str]        # SUCCESS | FAILED
    data_structuring_start: Optional[str]
    data_structuring_end: Optional[str]

    run_lab_analysis_status: Optional[str]
    run_lab_analysis_start: Optional[str]
    run_lab_analysis_end: Optional[str]

    llm_summarization_status: Optional[str]
    llm_summarization_start: Optional[str]
    llm_summarization_end: Optional[str]

    finalize_status: Optional[str]
    finalize_start: Optional[str]
    finalize_end: Optional[str]

    failed_node: Optional[str]         # name of the node that failed
    error_message: Optional[str]
    retry_count: int                   # current retry count
    retry_status: bool                 # True if this run is a retry

    # ── Data layer ───────────────────────────────────────────────────────────
    structured_data: Optional[dict]    # all 6 clinical tables, filtered + shaped
    data_window_start: Optional[str]   # actual earliest date found in data
    data_window_end: Optional[str]     # actual latest date found in data

    # Record counts (written to patient_summary_evaluation)
    labs_record_count: int
    meds_record_count: int
    sessions_record_count: int
    hospitalizations_count: int
    missed_tx_count: int
    access_complications_count: int

    # ── Risk engine ──────────────────────────────────────────────────────────
    risk_level: Optional[str]          # LOW | MEDIUM | HIGH | CRITICAL
    risk_score: int
    risk_factors: list[str]
    critical_flags: list[str]
    abnormal_labs: list[dict]
    lab_analysis: Optional[dict]

    # ── RAG (populated only when use_rag=True) ───────────────────────────────
    guideline_context: str             # formatted prompt block, "" if RAG off
    guideline_chunks: list[dict]       # raw chunks for evaluator citation check

    # ── LLM outputs ──────────────────────────────────────────────────────────
    summary_json: Optional[dict]
    short_summary: Optional[str]
    evaluation: Optional[dict]

    # ── Finalize ─────────────────────────────────────────────────────────────
    audit_id: Optional[str]            # UUID written to audit table
    db_summary_row_id: Optional[int]   # row id in patient_summaries
    total_duration_seconds: Optional[int]
