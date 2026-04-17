"""
pipeline/main.py — Entry point for the LangGraph pipeline.

Compiles the graph and runs it for a single patient_id.

Usage:
    python pipeline/main.py --patient_id 1001
"""

import argparse
import logging
from datetime import datetime, timezone

from pipeline.graph import build_graph
from config import get_settings


def run(patient_id: int) -> dict:
    """
    Build the graph, set up initial state, and invoke the pipeline for
    one patient.  Returns the completed PipelineState.
    """
    settings = get_settings()
    logging.basicConfig(level=settings.log_level)
    logger = logging.getLogger(__name__)

    logger.info(
        "pipeline.main: starting patient_id=%s env=%s", patient_id, settings.env
    )

    graph = build_graph()

    initial_state = {
        "patient_id": patient_id,
        "run_date": datetime.now(timezone.utc).isoformat(),
        "lookback_days": settings.lookback_days,
        "env": settings.env,
        "use_rag": settings.use_rag,
        "retry_threshold": settings.default_retry_threshold,
        "retry_count": 0,
        "retry_status": False,
        "risk_score": 0,
        "risk_factors": [],
        "critical_flags": [],
        "abnormal_labs": [],
        "guideline_context": "",
        "guideline_chunks": [],
        "labs_record_count": 0,
        "meds_record_count": 0,
        "sessions_record_count": 0,
        "hospitalizations_count": 0,
        "missed_tx_count": 0,
        "access_complications_count": 0,
    }

    result = graph.invoke(initial_state)

    logger.info(
        "pipeline.main: completed patient_id=%s risk=%s duration=%ss",
        patient_id,
        result.get("risk_level"),
        result.get("total_duration_seconds"),
    )

    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Run the dialysis clinical summarisation pipeline for one patient."
    )
    parser.add_argument("--patient_id", type=int, required=True)
    args = parser.parse_args()
    run(args.patient_id)
