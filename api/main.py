"""
api/main.py — FastAPI read-only endpoint.

Single route: GET /summary/{patient_id}

Reads the most recently stored summary from patient_summaries table.
Makes zero LLM calls. The pipeline (pipeline/main.py via LangGraph) is the writer.

Start: uvicorn api.main:app --reload --port 8000
Docs:  http://localhost:8000/docs
"""

import json
import sqlite3
import logging
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Optional

from fastapi import FastAPI, Depends, HTTPException, Path

from config import Settings, get_settings
from api.schemas import SummaryResponse, EvaluationResponse, EvaluationScores

logger = logging.getLogger(__name__)


# ── DB helpers ────────────────────────────────────────────────────────────────

def get_conn(settings: Settings) -> sqlite3.Connection:
    """Return a sqlite3 Connection with row_factory set."""
    conn = sqlite3.connect(settings.db_path)
    conn.row_factory = sqlite3.Row
    return conn


def fetch_latest_summary(
    patient_id: int, settings: Settings
) -> Optional[sqlite3.Row]:
    """Fetch the most recent patient_summaries row for this patient_id."""
    conn = get_conn(settings)
    try:
        return conn.execute(
            """
            SELECT *
            FROM   patient_summaries
            WHERE  patient_id = ?
            ORDER  BY generated_at DESC
            LIMIT  1
            """,
            (patient_id,),
        ).fetchone()
    finally:
        conn.close()


# ── Lifespan ──────────────────────────────────────────────────────────────────

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Log startup info and graceful shutdown."""
    settings = get_settings()
    logging.basicConfig(level=settings.log_level)
    logger.info("%s v%s starting", settings.app_name, settings.app_version)
    logger.info("ENV=%s | DB=%s | RAG=%s", settings.env, settings.db_path, settings.use_rag)
    yield
    logger.info("Shutting down")


# ── App ───────────────────────────────────────────────────────────────────────

app = FastAPI(
    title="Dialysis Clinical Summarization API",
    description=(
        "Read-only API. Returns pre-computed dialysis patient summaries stored "
        "in SQLite. The LangGraph pipeline (pipeline/main.py) is the writer. "
        "This endpoint makes zero LLM calls.\n\n"
        "Run pipeline first: `python pipeline/main.py --patient_id {id}`"
    ),
    version="0.1.0",
    lifespan=lifespan,
)


# ── Route ─────────────────────────────────────────────────────────────────────

@app.get(
    "/summary/{patient_id}",
    response_model=SummaryResponse,
    responses={
        200: {"description": "Most recent summary for this patient"},
        404: {"description": "No summary found — run pipeline/main.py first"},
        500: {"description": "Database read error"},
    },
    summary="Get patient clinical summary",
    tags=["Summary"],
)
async def get_patient_summary(
    patient_id: int = Path(..., gt=0, description="Patient ID — positive integer"),
    settings: Settings = Depends(get_settings),
) -> SummaryResponse:
    """
    Returns the most recently generated clinical summary for the given
    patient_id.

    Fields:
    - **summary**: full structured clinical JSON
    - **short_summary**: 120–180 word mobile-friendly narrative (null if
      pipeline ran with USE_SHORT_SUMMARY=false)
    - **evaluation**: LLM quality review with scores and issues (null if
      USE_EVALUATION=false)
    - **rag_used**: whether KDOQI/KDIGO guideline retrieval was active
    """
    # Read from DB
    try:
        row = fetch_latest_summary(patient_id, settings)
    except Exception as exc:
        logger.error("DB read error patient_id=%s: %s", patient_id, exc)
        raise HTTPException(
            status_code=500,
            detail="Database read error. Check server logs.",
        )

    if row is None:
        raise HTTPException(
            status_code=404,
            detail=(
                f"No summary found for patient_id {patient_id}. "
                f"Run the pipeline first: python pipeline/main.py "
                f"--patient_id {patient_id}"
            ),
        )

    # Parse summary_json
    try:
        summary_dict = json.loads(row["summary_json"])
    except (json.JSONDecodeError, TypeError) as exc:
        logger.error(
            "Malformed summary_json for patient_id=%s: %s", patient_id, exc
        )
        raise HTTPException(
            status_code=500,
            detail="Stored summary is malformed. Re-run the pipeline.",
        )

    # Parse evaluation_json (optional)
    evaluation: Optional[EvaluationResponse] = None
    if row["evaluation_json"]:
        try:
            ev = json.loads(row["evaluation_json"])
            scores_raw = ev.get("scores", {})
            evaluation = EvaluationResponse(
                scores=EvaluationScores(**scores_raw) if scores_raw else None,
                overall_score=ev.get("overall_score"),
                overall_quality=ev.get("overall_quality"),
                issues_found=ev.get("issues_found"),
                missing_critical_flags=ev.get("missing_critical_flags"),
                hallucinations_detected=ev.get("hallucinations_detected"),
                guideline_citation_errors=ev.get("guideline_citation_errors"),
                reviewer_feedback=ev.get("reviewer_feedback"),
            )
        except Exception as exc:
            logger.warning(
                "Could not parse evaluation_json patient_id=%s: %s",
                patient_id,
                exc,
            )
            # Don't fail the whole request — return without evaluation

    return SummaryResponse(
        patient_id=row["patient_id"],
        generated_at=row["generated_at"],
        risk_level=row["risk_level"],
        risk_score=row["risk_score"],
        rag_used=bool(row["rag_used"]),
        pipeline_version=row["pipeline_version"],
        lookback_days=row["lookback_days"],
        summary=summary_dict,
        short_summary=row["short_summary"],
        evaluation=evaluation,
    )


# ── Health check ──────────────────────────────────────────────────────────────

@app.get("/health", tags=["System"], include_in_schema=False)
async def health(settings: Settings = Depends(get_settings)):
    """Lightweight health check — verifies DB connectivity."""
    try:
        conn = get_conn(settings)
        conn.execute("SELECT 1")
        conn.close()
        db_ok = True
    except Exception:
        db_ok = False

    return {
        "status": "ok" if db_ok else "degraded",
        "env": settings.env,
        "db": "reachable" if db_ok else "unreachable",
        "rag_enabled": settings.use_rag,
        "version": settings.app_version,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
