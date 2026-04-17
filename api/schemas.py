"""
api/schemas.py — Pydantic response models for the FastAPI endpoint.

Separated from api/main.py for cleaner imports and testability.
"""

from typing import Optional, Any

from pydantic import BaseModel


class EvaluationScores(BaseModel):
    """Scores for each evaluation dimension (1–5)."""

    completeness: Optional[int] = None
    accuracy: Optional[int] = None
    clinical_relevance: Optional[int] = None
    actionability: Optional[int] = None
    guideline_citation_accuracy: Optional[int] = None


class EvaluationResponse(BaseModel):
    """Full evaluation output from the QA reviewer LLM."""

    scores: Optional[EvaluationScores] = None
    overall_score: Optional[float] = None
    overall_quality: Optional[str] = None    # PASS | WARN | FAIL
    issues_found: Optional[list[dict]] = None
    missing_critical_flags: Optional[list[str]] = None
    hallucinations_detected: Optional[list[str]] = None
    guideline_citation_errors: Optional[list[str]] = None
    reviewer_feedback: Optional[str] = None


class SummaryResponse(BaseModel):
    """
    Response for GET /summary/{patient_id}.

    Returns the most recently generated summary for this patient.
    All fields are read from the patient_summaries table.
    The pipeline must have run at least once before this returns data.
    """

    patient_id: int
    generated_at: str                  # ISO timestamp of pipeline run
    risk_level: str                    # LOW | MEDIUM | HIGH | CRITICAL
    risk_score: int                    # 0–100
    rag_used: bool                     # whether Chroma retrieval was active
    pipeline_version: str
    lookback_days: int
    summary: dict[str, Any]            # full clinical JSON from summariser
    short_summary: Optional[str] = None
    evaluation: Optional[EvaluationResponse] = None
