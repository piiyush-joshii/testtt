"""
prompts/prompts.py — All prompt templates for the LLM summarisation pipeline.

Templates are called inside the llm_summarization LangGraph node.
The LLM backend (Groq dev / Azure OpenAI prod) is resolved by utils/llm_client.py
— the prompts are identical in both environments.
"""

import json
from pipeline.state import PipelineState


# ── Prompt 1 — Detailed Clinical Summarisation ───────────────────────────────

SUMMARISER_SYSTEM = """You are a clinical data summarization specialist for a nephrology (dialysis) unit.
Analyze structured patient data and generate a comprehensive, evidence-based
clinical summary for immediate point-of-care use.

CLINICAL STANDARDS:
- Dialysis Adequacy: Kt/V ≥ 1.2 (KDOQI), URR ≥ 65%
- Anemia: Hgb target 10–12 g/dL (KDIGO); Ferritin 200–800 ng/mL; TSAT 20–50%
- Mineral Metabolism: Phosphorus 3.5–5.5 mg/dL; Calcium 8.4–9.5 mg/dL; PTH 150–600 pg/mL
- Hyperkalemia: K⁺ > 5.5 = elevated; > 6.0 = danger; > 6.5 = life-threatening
- Fluid Status: Weight variance > 1 kg = flag; > 3 kg = critical
- Nutrition: Albumin < 3.5 = hypoalbuminemia; Bicarbonate < 22 = metabolic acidosis
- Vascular Access: Flag recurrent complications, bacteremia, thrombosis

BEHAVIORAL RULES:
1. Output ONLY valid JSON. No preamble, no markdown, no explanation outside JSON.
2. Reference specific values — never generalize without citing a number.
3. Comment on lab trend direction (rising/falling/stable) and clinical implication.
4. Missing data → set null and note "Data not available".
5. Do not override the pre-computed risk_level.
6. All recommendations must be specific and clinician-appropriate.
7. Do NOT hallucinate values not present in the input.
8. When RELEVANT GUIDELINES are provided, cite the guideline ID and grade
   in recommendations for the corresponding domain."""


OUTPUT_SCHEMA = {
    "patient_id": "int",
    "summary_generated_at": "ISO timestamp",
    "risk_level": "CRITICAL|HIGH|MEDIUM|LOW",
    "risk_score": "int 0-100",
    "rag_used": "bool",
    "guidelines_cited": ["guideline ID strings"],
    "dialysis_adequacy": {
        "status": "string",
        "adequacy_narrative": "string",
        "adequacy_recommendation": "string",
    },
    "fluid_status": {
        "status": "string",
        "max_variance_kg": "float",
        "fluid_narrative": "string",
        "fluid_recommendation": "string",
    },
    "anemia_management": {
        "status": "string",
        "hemoglobin": "float or null",
        "anemia_narrative": "string",
        "anemia_recommendation": "string",
    },
    "mineral_bone_disease": {
        "status": "string",
        "phosphorus": "float or null",
        "calcium": "float or null",
        "pth": "float or null",
        "mbd_narrative": "string",
        "mbd_recommendation": "string",
    },
    "electrolytes": {
        "status": "string",
        "potassium": "float or null",
        "electrolyte_narrative": "string",
        "electrolyte_recommendation": "string",
    },
    "vascular_access": {
        "status": "string",
        "access_narrative": "string",
        "access_recommendation": "string",
    },
    "hospitalization_burden": {
        "count": "int",
        "hospitalization_narrative": "string",
        "hospitalization_recommendation": "string",
    },
    "medications": {
        "active_medications": ["list of medication dicts"],
        "medication_concerns": ["list of concern strings"],
    },
    "key_clinical_actions": [
        {
            "priority": "URGENT|HIGH|ROUTINE",
            "action": "string",
            "rationale": "string",
        }
    ],
    "clinical_summary_narrative": "5-8 sentence integrated dictation-style summary",
}


def build_summarization_prompt(state: PipelineState) -> list[dict]:
    """
    Build the messages list for LLM call #1 — Detailed Clinical Summarisation.
    """
    guideline_block = ""
    if state.get("guideline_context"):
        guideline_block = (
            "\n\n=== RELEVANT GUIDELINES ===\n"
            "Reference guideline ID and grade in recommendations for domains listed below.\n\n"
            + state["guideline_context"]
        )

    user_content = (
        f"=== PATIENT IDENTIFIER ===\n"
        f"Patient ID: {state['patient_id']}\n"
        f"Pre-Computed Risk Level: {state.get('risk_level', 'N/A')} "
        f"(Score: {state.get('risk_score', 0)}/100)\n"
        f"Critical Flags: {json.dumps(state.get('critical_flags', []))}\n"
        f"Rule-Based Risk Factors: {json.dumps(state.get('risk_factors', []))}\n\n"
        f"=== CLINICAL DATA ===\n"
        f"{json.dumps(state.get('structured_data', {}), indent=2, default=str)}\n\n"
        f"=== LAB ANALYSIS ===\n"
        f"{json.dumps(state.get('lab_analysis', {}), indent=2, default=str)}\n\n"
        f"=== ABNORMAL LABS ===\n"
        f"{json.dumps(state.get('abnormal_labs', []), indent=2, default=str)}"
        f"{guideline_block}\n\n"
        f"=== REQUIRED OUTPUT SCHEMA ===\n"
        f"{json.dumps(OUTPUT_SCHEMA, indent=2)}"
    )

    return [
        {"role": "system", "content": SUMMARISER_SYSTEM},
        {"role": "user", "content": user_content},
    ]


# ── Prompt 2 — Short Mobile-Friendly Summary ─────────────────────────────────

SHORT_SUMMARY_SYSTEM = """You are a clinical communication specialist for a nephrology dialysis unit.
Write a concise, mobile-friendly patient summary for immediate point-of-care use.

RULES:
1. Plain clinical English. No bullets, headers, or markdown.
2. Target: 120–180 words.
3. Lead with the single most critical concern.
4. Include specific lab values and dates.
5. End with top 1–2 recommended actions.
6. If RAG was used, reference the most relevant guideline briefly
   (e.g. "per KDIGO 2012 Grade 1B").
7. No patient name, PII, or hospital identifiers."""


def build_short_summary_prompt(state: PipelineState) -> list[dict]:
    """
    Build messages for LLM call #2 — Short Summary.
    Input is summary_json (summarising a summary = lower hallucination risk).
    """
    user_content = (
        f"Summarize the following clinical summary JSON into a concise "
        f"120–180 word narrative for mobile display.\n\n"
        f"Patient ID: {state['patient_id']}\n"
        f"Risk Level: {state.get('risk_level', 'N/A')}\n\n"
        f"{json.dumps(state.get('summary_json', {}), indent=2, default=str)}"
    )

    return [
        {"role": "system", "content": SHORT_SUMMARY_SYSTEM},
        {"role": "user", "content": user_content},
    ]


# ── Prompt 3 — Evaluation / QA Review ────────────────────────────────────────

EVALUATION_SYSTEM = """You are a clinical AI quality assurance reviewer for a nephrology system.
Evaluate the generated summary for quality, accuracy, completeness, and safety.
You are an independent reviewer — NOT the system that generated the summary.

EVALUATION DIMENSIONS (score each 1–5):
- completeness: All clinical domains addressed?
- accuracy: All cited values match source data? Any fabricated values?
- clinical_relevance: Correct issues, correctly prioritized?
- actionability: Recommendations specific, evidence-based, usable?
- guideline_citation_accuracy: Citations accurate? (null when rag_used=false)

OUTPUT RULES:
1. Output ONLY valid JSON. No preamble, no markdown.
2. Score each dimension 1–5.
3. overall_score = mean of all non-null dimension scores.
4. Flag any hallucinated values (values in summary not present in source data).
5. Check that risk_level matches the pre-computed value.
6. When guideline_chunks are provided, verify every citation in the summary."""


EVALUATION_OUTPUT_SCHEMA = {
    "scores": {
        "completeness": "1-5",
        "accuracy": "1-5",
        "clinical_relevance": "1-5",
        "actionability": "1-5",
        "guideline_citation_accuracy": "1-5 | null",
    },
    "overall_score": "float",
    "issues_found": [
        {
            "severity": "CRITICAL|HIGH|MEDIUM|LOW",
            "domain": "string",
            "issue": "string",
            "expected": "string",
            "actual": "string",
        }
    ],
    "missing_critical_flags": ["string"],
    "hallucinations_detected": ["string"],
    "guideline_citation_errors": ["string"],
    "overall_quality": "PASS|WARN|FAIL",
    "reviewer_feedback": "2-3 sentence assessment",
}


def build_evaluation_prompt(state: PipelineState) -> list[dict]:
    """
    Build messages for LLM call #3 — Evaluation / QA Review.
    """
    guideline_block = ""
    if state.get("guideline_chunks"):
        guideline_block = (
            "\n\n=== GUIDELINE CHUNKS (for citation verification) ===\n"
            + json.dumps(state["guideline_chunks"], indent=2, default=str)
        )

    user_content = (
        f"=== SOURCE DATA (ground truth) ===\n"
        f"{json.dumps(state.get('structured_data', {}), indent=2, default=str)}\n\n"
        f"=== CRITICAL FLAGS (from rule engine) ===\n"
        f"{json.dumps(state.get('critical_flags', []))}\n\n"
        f"=== PRE-COMPUTED RISK ===\n"
        f"Risk Level: {state.get('risk_level', 'N/A')} "
        f"(Score: {state.get('risk_score', 0)}/100)\n\n"
        f"=== SUMMARY JSON (to evaluate) ===\n"
        f"{json.dumps(state.get('summary_json', {}), indent=2, default=str)}\n\n"
        f"=== SHORT SUMMARY (to evaluate) ===\n"
        f"{state.get('short_summary', 'N/A')}"
        f"{guideline_block}\n\n"
        f"=== REQUIRED OUTPUT SCHEMA ===\n"
        f"{json.dumps(EVALUATION_OUTPUT_SCHEMA, indent=2)}"
    )

    return [
        {"role": "system", "content": EVALUATION_SYSTEM},
        {"role": "user", "content": user_content},
    ]
