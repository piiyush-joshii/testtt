"""
pipeline/nodes/llm_summarization.py — Runs up to 3 sequential LLM calls.

Call #1: build_summarization_prompt → summary_json      (always)
Call #2: build_short_summary_prompt → short_summary     (if USE_SHORT_SUMMARY)
Call #3: build_evaluation_prompt    → evaluation         (if USE_EVALUATION)

Audit columns: llm_summarization_status / start / end
"""

import logging

from pipeline.state import PipelineState
from config import get_settings
from prompts.prompts import (
    build_summarization_prompt,
    build_short_summary_prompt,
    build_evaluation_prompt,
)
from utils.llm_client import llm_call
from utils.helpers import now_iso, safe_json_loads

logger = logging.getLogger(__name__)


def _determine_overall_grade(evaluation: dict) -> tuple[str, bool, str]:
    """
    Derive overall_grade, hallucination_detected, hallucination_detail
    from the raw evaluation dict.

    Returns (overall_grade, hallucination_detected, hallucination_detail).
    """
    scores = evaluation.get("scores", {})
    non_null_scores = [
        v for v in scores.values() if v is not None and isinstance(v, (int, float))
    ]
    overall_score = (sum(non_null_scores) / len(non_null_scores)) if non_null_scores else 0.0

    hallucinations = evaluation.get("hallucinations_detected", [])
    has_hallucination = bool(hallucinations)
    hallucination_detail = ", ".join(hallucinations) if hallucinations else ""

    issues = evaluation.get("issues_found", [])
    has_critical = any(
        issue.get("severity") == "CRITICAL" for issue in issues
    )

    if has_hallucination or has_critical or overall_score < 3.0:
        grade = "FAIL"
    elif overall_score >= 4.0 and not has_critical:
        grade = "PASS"
    else:
        grade = "WARN"

    return grade, has_hallucination, hallucination_detail


def llm_summarization_node(state: PipelineState) -> dict:
    """
    Run up to 3 LLM calls: summariser, short-summary, and evaluator.
    """
    start = now_iso()
    settings = get_settings()
    logger.info("llm_summarization: patient_id=%s", state["patient_id"])

    result: dict = {
        "llm_summarization_start": start,
    }

    try:
        # ── Call #1: Detailed summarisation (always) ─────────────────────
        messages = build_summarization_prompt(state)
        raw_summary = llm_call(
            messages=messages,
            max_tokens=settings.llm_max_tokens_summary,
            temperature=settings.llm_temp_summarizer,
        )
        summary_json = safe_json_loads(raw_summary)
        result["summary_json"] = summary_json
        logger.info("llm_summarization: call #1 (summary) complete")

        # ── Call #2: Short summary (conditional) ─────────────────────────
        short_summary = None
        if settings.use_short_summary:
            # Need summary_json in state for the prompt builder
            state_with_summary = {**state, "summary_json": summary_json}
            messages = build_short_summary_prompt(state_with_summary)
            short_summary = llm_call(
                messages=messages,
                max_tokens=settings.llm_max_tokens_short,
                temperature=settings.llm_temp_short_summary,
            )
            logger.info("llm_summarization: call #2 (short_summary) complete")
        result["short_summary"] = short_summary

        # ── Call #3: Evaluation (conditional) ────────────────────────────
        evaluation = None
        if settings.use_evaluation:
            state_with_outputs = {
                **state,
                "summary_json": summary_json,
                "short_summary": short_summary,
            }
            messages = build_evaluation_prompt(state_with_outputs)
            raw_eval = llm_call(
                messages=messages,
                max_tokens=settings.llm_max_tokens_eval,
                temperature=settings.llm_temp_evaluator,
            )
            evaluation = safe_json_loads(raw_eval)
            # Derive overall_grade
            grade, hall_detected, hall_detail = _determine_overall_grade(evaluation)
            evaluation["overall_quality"] = grade
            evaluation["_hallucination_detected"] = hall_detected
            evaluation["_hallucination_detail"] = hall_detail
            logger.info(
                "llm_summarization: call #3 (evaluation) complete — grade=%s", grade
            )
        result["evaluation"] = evaluation

        end = now_iso()
        result["llm_summarization_status"] = "SUCCESS"
        result["llm_summarization_end"] = end
        return result

    except Exception as exc:
        end = now_iso()
        logger.error("llm_summarization: FAILED — %s", exc)
        result["llm_summarization_status"] = "FAILED"
        result["llm_summarization_end"] = end
        result["failed_node"] = "llm_summarization"
        result["error_message"] = str(exc)
        return result
