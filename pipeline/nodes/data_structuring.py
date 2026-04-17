"""
pipeline/nodes/data_structuring.py — Fetches and shapes clinical data.

Reads all 6 clinical source tables for the given patient_id, filtered by
the lookback_days window. Sets structured_data, record counts, and
data_window_start / data_window_end.

Audit columns: data_structuring_status / start / end
"""

import logging

from pipeline.state import PipelineState
from utils.db import get_connection
from utils.helpers import now_iso

logger = logging.getLogger(__name__)


def _fetch_table(conn, query: str, params: tuple) -> list[dict]:
    """Execute a query and return results as a list of dicts."""
    rows = conn.execute(query, params).fetchall()
    return [dict(row) for row in rows]


def data_structuring_node(state: PipelineState) -> dict:
    """
    Fetch all 6 clinical tables for this patient, filtered to the lookback
    window.  Return structured_data dict and record counts.
    """
    start = now_iso()
    patient_id = state["patient_id"]
    lookback_days = state["lookback_days"]
    logger.info(
        "data_structuring: patient_id=%s lookback_days=%s", patient_id, lookback_days
    )

    try:
        conn = get_connection()

        # Compute cutoff date from run_date and lookback_days.
        # In production, run_date ≈ now(). For PoC with mock data we
        # fetch ALL rows for this patient (lookback is informational).
        # The spec says: WHERE PATIENT_ID = ? AND {date_col} >= DATE('now', '-60 days')
        # We use run_date-based cutoff so the pipeline works with any reference date.
        from datetime import datetime, timedelta
        try:
            ref = datetime.fromisoformat(state["run_date"])
        except Exception:
            ref = datetime.utcnow()
        cutoff = (ref - timedelta(days=lookback_days)).strftime("%Y-%m-%d")

        # Labs
        labs = _fetch_table(
            conn,
            """SELECT * FROM labs_1
               WHERE PATIENT_ID = ?
                 AND LAB_DATE_TIME >= ?
               ORDER BY LAB_DATE_TIME""",
            (patient_id, cutoff),
        )

        # Medications (active or recently stopped)
        meds = _fetch_table(
            conn,
            """SELECT * FROM meds
               WHERE PATIENT_ID = ?
                 AND (STOP_DATE_TIME IS NULL
                      OR STOP_DATE_TIME >= ?)""",
            (patient_id, cutoff),
        )

        # Hospitalizations
        hospitalizations = _fetch_table(
            conn,
            """SELECT * FROM hospitalizations
               WHERE PATIENT_ID = ?
                 AND HOSPITALIZED_START_DATE >= ?""",
            (patient_id, cutoff),
        )

        # Access complications
        access_complications = _fetch_table(
            conn,
            """SELECT * FROM access_complications
               WHERE PATIENT_ID = ?
                 AND COMPLICATION_DATE >= ?""",
            (patient_id, cutoff),
        )

        # Missed treatments
        missed_tx = _fetch_table(
            conn,
            """SELECT * FROM missed_Tx
               WHERE PATIENT_ID = ?
                 AND DATETIME >= ?""",
            (patient_id, cutoff),
        )

        # Session weight variance
        sessions = _fetch_table(
            conn,
            """SELECT * FROM session_var_1kg
               WHERE PATIENT_ID = ?
                 AND SESSION_DATE >= ?
               ORDER BY SESSION_DATE""",
            (patient_id, cutoff),
        )

        conn.close()

        # Determine data window
        all_dates: list[str] = []
        for lab in labs:
            if lab.get("LAB_DATE_TIME"):
                all_dates.append(lab["LAB_DATE_TIME"])
        for s in sessions:
            if s.get("SESSION_DATE"):
                all_dates.append(s["SESSION_DATE"])

        data_window_start = min(all_dates) if all_dates else None
        data_window_end = max(all_dates) if all_dates else None

        structured_data = {
            "labs": labs,
            "meds": meds,
            "hospitalizations": hospitalizations,
            "access_complications": access_complications,
            "missed_tx": missed_tx,
            "sessions": sessions,
        }

        end = now_iso()
        logger.info(
            "data_structuring: SUCCESS — labs=%d meds=%d sessions=%d "
            "hosp=%d missed=%d access=%d",
            len(labs), len(meds), len(sessions),
            len(hospitalizations), len(missed_tx), len(access_complications),
        )

        return {
            "structured_data": structured_data,
            "data_window_start": data_window_start,
            "data_window_end": data_window_end,
            "labs_record_count": len(labs),
            "meds_record_count": len(meds),
            "sessions_record_count": len(sessions),
            "hospitalizations_count": len(hospitalizations),
            "missed_tx_count": len(missed_tx),
            "access_complications_count": len(access_complications),
            "data_structuring_status": "SUCCESS",
            "data_structuring_start": start,
            "data_structuring_end": end,
        }

    except Exception as exc:
        end = now_iso()
        logger.error("data_structuring: FAILED — %s", exc)
        return {
            "data_structuring_status": "FAILED",
            "data_structuring_start": start,
            "data_structuring_end": end,
            "failed_node": "data_structuring",
            "error_message": str(exc),
        }
