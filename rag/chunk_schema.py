"""
rag/chunk_schema.py — Pydantic model for clinical guideline chunks.

Each chunk represents a single recommendation from a KDOQI/KDIGO guideline
PDF, with metadata for domain-filtered retrieval and citation verification.
"""

from typing import Optional

from pydantic import BaseModel


class GuidelineChunk(BaseModel):
    """Schema for a single guideline chunk stored in Chroma."""

    id: str                              # "kdigo_anemia_s2_r1"
    domain: str                          # "anemia"|"adequacy"|"mbd"|"access"|"electrolytes"|"nutrition"
    biomarkers: list[str]                # ["hemoglobin", "ferritin", "TSAT"]
    guideline: str                       # "KDIGO 2012"
    guideline_short: str                 # "kdigo_anemia"
    section: str                         # "2.1"
    year: int                            # 2012
    source_pdf: str                      # "kdigo_anemia_2012.pdf"
    recommendation_number: Optional[str] = None
    grade: Optional[str] = None          # "1A"|"1B"|"1C"|"2A"|"2B"|"2C"|"NOT GRADED"
    text: str                            # 150-400 tokens, recommendation + rationale
    threshold_values: Optional[dict] = None   # {"hemoglobin_min": 9.0, "unit": "g/dL"}
    clinical_action: Optional[str] = None     # one-sentence distillation
