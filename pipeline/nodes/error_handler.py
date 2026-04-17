"""
pipeline/nodes/error_handler.py — Retry logic for failed nodes.

Captures the failed_node name and error_message.
If retry_count < retry_threshold, increments retry_count and re-routes
to the failed node.  If retries are exhausted, sets error_queued=True
and routes to finalize to write the error audit row.
"""

import logging

from pipeline.state import PipelineState
from utils.helpers import now_iso

logger = logging.getLogger(__name__)


def error_handler_node(state: PipelineState) -> dict:
    """
    Check retry budget and either increment for re-route or flag for error queue.
    """
    failed_node = state.get("failed_node", "unknown")
    retry_count = state.get("retry_count", 0)
    retry_threshold = state.get("retry_threshold", 3)
    error_message = state.get("error_message", "")

    logger.warning(
        "error_handler: node=%s retry_count=%d/%d error=%s",
        failed_node,
        retry_count,
        retry_threshold,
        error_message,
    )

    if retry_count < retry_threshold:
        new_count = retry_count + 1
        logger.info(
            "error_handler: retrying %s (attempt %d/%d)",
            failed_node,
            new_count,
            retry_threshold,
        )
        return {
            "retry_count": new_count,
            "retry_status": True,
        }
    else:
        logger.error(
            "error_handler: retries exhausted for %s — queuing error",
            failed_node,
        )
        return {
            "error_queued": True,
            "error_queued_at": now_iso(),
        }
