# Prompts

All templates live in `prompts/prompts.py`.  
They are called inside the `llm_summarization` LangGraph node.  
The LLM used (Groq dev / Azure OpenAI GPT-4.1 prod) is resolved by `utils/llm_client.py`  
— the prompts themselves are identical in both environments.

---

## LangGraph Node: `llm_summarization`

This single node runs up to three sequential LLM calls:

| Call | Function | Condition | Temperature | Max Tokens |
|------|---------|-----------|-------------|------------|
| #1 | `build_summarization_prompt` | Always | 0.1 | 4096 |
| #2 | `build_short_summary_prompt` | `USE_SHORT_SUMMARY=true` | 0.2 | 512 |
| #3 | `build_evaluation_prompt` | `USE_EVALUATION=true` | 0.0 | 2048 |

Node sets `llm_summarization_status = SUCCESS | FAILED`.  
On `FAILED`, LangGraph `error_handler` node takes over (retry logic).

---

## RAG Effect on Prompts

When `use_rag=True` (from `patient_pipeline_config` or global flag), the `rag_retrieval`
node runs before `llm_summarization` and populates `state["guideline_context"]`.

The `prompt_builder` injects this as a block between `=== CLINICAL DATA ===`
and `=== REQUIRED OUTPUT SCHEMA ===`:

```
=== RELEVANT GUIDELINES ===
The following KDOQI/KDIGO excerpts are relevant to this patient's abnormal values.
You MUST reference the guideline ID and evidence grade in recommendations
for each domain listed. Do not cite guidelines for unlisted domains.

[KDIGO 2012 Anemia | Section 2.1.1 | Grade 2C]
We suggest ESA therapy when Hgb falls between 9.0–10.0 g/dL...
Clinical action: Initiate ESA when Hgb is 9.0–10.0 g/dL

[KDOQI 2019 Vascular Access | CPR 2.3 | Grade 1A]
Arteriovenous fistula remains the preferred access...
Clinical action: Evaluate fistula candidacy; document rationale if CVC maintained
```

When `use_rag=False`: `guideline_context = ""` and this block is omitted entirely.

---

## Prompt 1 — Detailed Clinical Summarization

**Builder:** `build_summarization_prompt(state: PipelineState) -> dict`  
**Output stored in:** `state["summary_json"]` → `patient_summaries.summary_json`

### System Prompt

```
You are a clinical data summarization specialist for a nephrology (dialysis) unit.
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
   in recommendations for the corresponding domain.
```

### User Message Structure

```
=== PATIENT IDENTIFIER ===
Patient ID: {patient_id}
Pre-Computed Risk Level: {risk_level} (Score: {risk_score}/100)
Critical Flags: [...]
Rule-Based Risk Factors: [...]

=== CLINICAL DATA ===
{ ...structured_data as JSON... }

=== LAB ANALYSIS ===
{ ...lab_analysis... }

=== ABNORMAL LABS ===
[...]

=== RELEVANT GUIDELINES ===          ← injected when use_rag=True
[...]

=== REQUIRED OUTPUT SCHEMA ===
{ ...JSON schema... }
```

### Output Schema (key fields)

```json
{
  "patient_id": "int",
  "summary_generated_at": "ISO timestamp",
  "risk_level": "CRITICAL|HIGH|MEDIUM|LOW",
  "risk_score": "int 0–100",
  "rag_used": "bool",
  "guidelines_cited": ["KDIGO 2012 Section 2.1.1", "..."],
  "dialysis_adequacy": { "status": "...", "adequacy_narrative": "...", "adequacy_recommendation": "..." },
  "fluid_status": { "..." : "..." },
  "anemia_management": { "...": "..." },
  "mineral_bone_disease": { "...": "..." },
  "electrolytes": { "...": "..." },
  "vascular_access": { "...": "..." },
  "hospitalization_burden": { "...": "..." },
  "medications": { "active_medications": [...], "medication_concerns": [...] },
  "key_clinical_actions": [{ "priority": "URGENT|HIGH|ROUTINE", "action": "...", "rationale": "..." }],
  "clinical_summary_narrative": "5-8 sentence integrated dictation-style summary"
}
```

---

## Prompt 2 — Short Mobile-Friendly Summary

**Builder:** `build_short_summary_prompt(state: PipelineState) -> dict`  
**Only runs when:** `USE_SHORT_SUMMARY=true`  
**Output stored in:** `state["short_summary"]` → `patient_summaries.short_summary`  
**Input:** `state["summary_json"]` — not raw data (summarizing a summary = lower hallucination risk)

### System Prompt

```
You are a clinical communication specialist for a nephrology dialysis unit.
Write a concise, mobile-friendly patient summary for immediate point-of-care use.

RULES:
1. Plain clinical English. No bullets, headers, or markdown.
2. Target: 120–180 words.
3. Lead with the single most critical concern.
4. Include specific lab values and dates.
5. End with top 1–2 recommended actions.
6. If RAG was used, reference the most relevant guideline briefly
   (e.g. "per KDIGO 2012 Grade 1B").
7. No patient name, PII, or hospital identifiers.
```

---

## Prompt 3 — Evaluation / QA Review

**Builder:** `build_evaluation_prompt(state: PipelineState, rule_flags: list) -> dict`  
**Only runs when:** `USE_EVALUATION=true`  
**Output stored in:** `state["evaluation"]` → `patient_summaries.evaluation_json`  
                   + `patient_summary_evaluation.overall_grade`, `.hallucination_detected`  
**Temperature:** 0.0 — fully deterministic, scores must be reproducible

### System Prompt

```
You are a clinical AI quality assurance reviewer for a nephrology system.
Evaluate the generated summary for quality, accuracy, completeness, and safety.
You are an independent reviewer — NOT the system that generated the summary.

EVALUATION DIMENSIONS (score each 1–5):
- completeness: All clinical domains addressed?
- accuracy: All cited values match source data? Any fabricated values?
- clinical_relevance: Correct issues, correctly prioritized?
- actionability: Recommendations specific, evidence-based, usable?
- guideline_citation_accuracy: Citations accurate? (null when rag_used=false)
```

### Inputs

- `structured_data` — raw source (ground truth for fact-checking)
- `critical_flags` — what the rule engine flagged
- `summary_json` — the summary to evaluate
- `short_summary` — the narrative to evaluate
- `guideline_chunks` — raw retrieved chunks (when `rag_used=True`), for citation verification

### Output Schema

```json
{
  "scores": {
    "completeness": "1-5",
    "accuracy": "1-5",
    "clinical_relevance": "1-5",
    "actionability": "1-5",
    "guideline_citation_accuracy": "1-5 | null"
  },
  "overall_score": "float",
  "issues_found": [{ "severity": "CRITICAL|HIGH|MEDIUM|LOW", "domain": "...", "issue": "...", "expected": "...", "actual": "..." }],
  "missing_critical_flags": ["..."],
  "hallucinations_detected": ["..."],
  "guideline_citation_errors": ["..."],
  "overall_quality": "PASS|WARN|FAIL",
  "reviewer_feedback": "2-3 sentence assessment"
}
```

### Quality Thresholds → `patient_summary_evaluation.overall_grade`

| Verdict | Criteria | `hallucination_detected` |
|---------|----------|--------------------------|
| `PASS` | `overall_score ≥ 4.0` AND zero CRITICAL issues | `0` |
| `WARN` | `overall_score ≥ 3.0` OR HIGH issues, no CRITICAL | `0` |
| `FAIL` | `overall_score < 3.0` OR any CRITICAL OR any hallucination | `1` if hallucination |
