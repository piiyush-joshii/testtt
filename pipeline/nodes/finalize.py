"""
pipeline/nodes/finalize.py — Terminal node that writes all output tables.

Writes to:
    1. patient_summary_audit   — one row per run (node timing + error state)
    2. patient_summary_evaluation — one row per run (record counts + QA grade)
    3. patient_summaries       — final JSON + short summary (read by API)

Also optionally writes output files to disk when WRITE_OUTPUT_FILES=true.

Audit columns: finalize_status / start / end
"""

import json
import logging
import os
from datetime import datetime, timezone

from pipeline.state import PipelineState
from config import get_settings
from utils.db import get_connection
from utils.helpers import now_iso

logger = logging.getLogger(__name__)


def _compute_total_duration(state: PipelineState) -> int:
    """Calculate wall-clock seconds from run_date to now."""
    try:
        run_start = datetime.fromisoformat(state["run_date"])
        return int((datetime.now(timezone.utc) - run_start).total_seconds())
    except Exception:
        return 0


def finalize_node(state: PipelineState) -> dict:
    """
    Flush pipeline state to all three database tables.
    """
    start = now_iso()
    settings = get_settings()
    logger.info("finalize: patient_id=%s", state["patient_id"])

    total_duration = _compute_total_duration(state)

    try:
        conn = get_connection()

        # ── 1. patient_summary_audit ─────────────────────────────────────
        cursor = conn.execute(
            """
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
            ) VALUES (
                ?, ?, ?, ?,
                ?, ?, ?,
                ?, ?, ?,
                ?, ?, ?,
                ?, ?, ?,
                ?, ?,
                ?, ?,
                ?, ?,
                ?
            )
            """,
            (
                state["patient_id"],
                state["run_date"],
                state.get("data_window_start"),
                state.get("data_window_end"),
                state.get("data_structuring_status"),
                state.get("data_structuring_start"),
                state.get("data_structuring_end"),
                state.get("run_lab_analysis_status"),
                state.get("run_lab_analysis_start"),
                state.get("run_lab_analysis_end"),
                state.get("llm_summarization_status"),
                state.get("llm_summarization_start"),
                state.get("llm_summarization_end"),
                "SUCCESS",  # finalize_status (set here)
                start,      # finalize_start
                None,       # finalize_end (set after commit)
                state.get("failed_node"),
                state.get("error_message"),
                state.get("retry_count", 0),
                1 if state.get("retry_status") else 0,
                1 if state.get("error_queued") else 0,
                state.get("error_queued_at"),
                total_duration,
            ),
        )
        # Retrieve the generated audit_id
        audit_id_row = conn.execute(
            "SELECT audit_id FROM patient_summary_audit WHERE rowid = ?",
            (cursor.lastrowid,),
        ).fetchone()
        audit_id = audit_id_row["audit_id"] if audit_id_row else None

        # ── 2. patient_summary_evaluation ────────────────────────────────
        evaluation = state.get("evaluation")
        eval_status = "SKIPPED"
        overall_grade = None
        hallucination_detected = 0
        hallucination_detail = None

        if evaluation:
            eval_status = "SUCCESS"
            overall_grade = evaluation.get("overall_quality")
            hallucination_detected = 1 if evaluation.get("_hallucination_detected") else 0
            hallucination_detail = evaluation.get("_hallucination_detail") or None
        elif not settings.use_evaluation:
            eval_status = "SKIPPED"

        conn.execute(
            """
            INSERT INTO patient_summary_evaluation (
                patient_id, audit_id,
                evaluation_status, evaluation_start, evaluation_end,
                labs_record_count, meds_record_count, sessions_record_count,
                hospitalizations_count, missed_tx_count, access_complications_count,
                overall_grade, hallucination_detected, hallucination_detail,
                cosmos_document_id
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                state["patient_id"],
                audit_id,
                eval_status,
                None,  # evaluation_start (captured inside llm_summarization)
                None,  # evaluation_end
                state.get("labs_record_count", 0),
                state.get("meds_record_count", 0),
                state.get("sessions_record_count", 0),
                state.get("hospitalizations_count", 0),
                state.get("missed_tx_count", 0),
                state.get("access_complications_count", 0),
                overall_grade,
                hallucination_detected,
                hallucination_detail,
                None,  # cosmos_document_id — NULL in PoC
            ),
        )

        # ── 3. patient_summaries ─────────────────────────────────────────
        summary_json = state.get("summary_json")
        summary_json_str = json.dumps(summary_json, default=str) if summary_json else "{}"
        evaluation_json_str = (
            json.dumps(evaluation, default=str) if evaluation else None
        )

        cursor = conn.execute(
            """
            INSERT INTO patient_summaries (
                patient_id, generated_at, risk_level, risk_score,
                rag_used, summary_json, short_summary, evaluation_json,
                pipeline_version, lookback_days
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                state["patient_id"],
                state["run_date"],
                state.get("risk_level", "LOW"),
                state.get("risk_score", 0),
                1 if state.get("use_rag") else 0,
                summary_json_str,
                state.get("short_summary"),
                evaluation_json_str,
                settings.pipeline_version,
                state.get("lookback_days", settings.lookback_days),
            ),
        )
        db_summary_row_id = cursor.lastrowid

        # Update finalize_end in the audit row
        end = now_iso()
        conn.execute(
            "UPDATE patient_summary_audit SET finalize_end = ? WHERE audit_id = ?",
            (end, audit_id),
        )

        conn.commit()
        conn.close()

        logger.info(
            "finalize: SUCCESS — audit_id=%s summary_row_id=%s duration=%ds",
            audit_id,
            db_summary_row_id,
            total_duration,
        )

        # ── Optional: write output files ─────────────────────────────────
        if settings.write_output_files and summary_json:
            _write_output_files(state, summary_json_str, evaluation_json_str, settings)

        return {
            "finalize_status": "SUCCESS",
            "finalize_start": start,
            "finalize_end": end,
            "audit_id": audit_id,
            "db_summary_row_id": db_summary_row_id,
            "total_duration_seconds": total_duration,
        }

    except Exception as exc:
        end = now_iso()
        logger.error("finalize: FAILED — %s", exc)
        # Cannot retry safely — log error, do not write partial rows
        return {
            "finalize_status": "FAILED",
            "finalize_start": start,
            "finalize_end": end,
            "error_message": str(exc),
        }


def _write_output_files(
    state: PipelineState,
    summary_json_str: str,
    evaluation_json_str: str | None,
    settings,
) -> None:
    """Write summary, short_summary, and evaluation to output/ files."""
    pid = state["patient_id"]
    out_dir = settings.output_dir
    os.makedirs(out_dir, exist_ok=True)

    # Summary JSON
    with open(os.path.join(out_dir, f"{pid}_summary.json"), "w") as f:
        f.write(summary_json_str)

    # Short summary text
    short = state.get("short_summary")
    if short:
        with open(os.path.join(out_dir, f"{pid}_short.txt"), "w") as f:
            f.write(short)

    # Evaluation JSON
    if evaluation_json_str:
        with open(os.path.join(out_dir, f"{pid}_eval.json"), "w") as f:
            f.write(evaluation_json_str)

    logger.info("finalize: output files written to %s", out_dir)
