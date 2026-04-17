"""
pipeline/nodes/load_patient_config.py — First node in the graph.

Reads patient_pipeline_config for the current patient_id and overrides
the global use_rag / retry_threshold defaults when a per-patient row exists.
"""

import logging

from pipeline.state import PipelineState
from utils.db import get_connection

logger = logging.getLogger(__name__)


def load_patient_config_node(state: PipelineState) -> dict:
    """
    Load per-patient config overrides from patient_pipeline_config.
    Falls back to the values already in state (set from global settings).
    """
    patient_id = state["patient_id"]
    logger.info("load_patient_config: patient_id=%s", patient_id)

    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT use_rag, retry_threshold "
            "FROM patient_pipeline_config WHERE patient_id = ?",
            (patient_id,),
        ).fetchone()
    finally:
        conn.close()

    if row:
        logger.info(
            "load_patient_config: found per-patient config — "
            "use_rag=%s, retry_threshold=%s",
            row["use_rag"],
            row["retry_threshold"],
        )
        return {
            "use_rag": bool(row["use_rag"]),
            "retry_threshold": row["retry_threshold"],
        }

    logger.info("load_patient_config: no per-patient config, using global defaults")
    return {}
