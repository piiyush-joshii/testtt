# Evaluation Layer

The evaluation layer runs as part of the `llm_summarization` LangGraph node
(call #3). Its output is written to both `patient_summary_evaluation`
(grade + hallucination flag) and `patient_summaries.evaluation_json` (full JSON).

---

## What Gets Written Where

| Data | Table | Column |
|------|-------|--------|
| `PASS` / `WARN` / `FAIL` | `patient_summary_evaluation` | `overall_grade` |
| Hallucination detected (bool) | `patient_summary_evaluation` | `hallucination_detected` |
| Hallucination detail (text) | `patient_summary_evaluation` | `hallucination_detail` |
| Full evaluation JSON | `patient_summaries` | `evaluation_json` |
| Eval timing | `patient_summary_evaluation` | `evaluation_start`, `evaluation_end` |
| Eval status | `patient_summary_evaluation` | `evaluation_status` (`SUCCESS`/`SKIPPED`/`FAILED`) |

---

## Evaluation Dimensions

### 1. Completeness (1–5)
All required clinical domains present: adequacy · anemia · MBD · electrolytes ·
access · hospitalization · medications · key clinical actions.

### 2. Accuracy (1–5)
Every number in `summary_json` cross-referenced against `structured_data`.
Value not in source data → **hallucination** → `hallucination_detected=1`.

### 3. Clinical Relevance (1–5)
Highest-risk condition prominently addressed. Risk level consistent with pre-computed
`risk_score`. Lower-priority issues not over-emphasized.

### 4. Actionability (1–5)
Failing: "Monitor potassium" → vague.
Passing: "Increase dialysate K bath from 2.0 to 3.0 mEq/L given K⁺ rising 5.8→6.3 over 4 weeks."

### 5. Guideline Citation Accuracy (1–5, null when `rag_used=False`)
Evaluator receives raw `guideline_chunks` and verifies:
- Every entry in `guidelines_cited` matches a real chunk ID
- Evidence grade cited correctly (e.g. "1B" not "1A")
- Recommendation text faithful to chunk content

---

## Scoring → `overall_grade`

```
overall_score = mean of all non-null dimension scores
```

| `overall_grade` | Criteria |
|----------------|----------|
| `PASS` | `overall_score ≥ 4.0` AND zero CRITICAL issues AND zero hallucinations |
| `WARN` | `overall_score ≥ 3.0` OR has HIGH issues but no CRITICAL/hallucinations |
| `FAIL` | `overall_score < 3.0` OR any CRITICAL issue OR any hallucination |

---

## Evaluation Status in Audit Table

`patient_summary_evaluation.evaluation_status`:

| Value | Meaning |
|-------|---------|
| `SUCCESS` | Evaluation ran and returned a valid grade |
| `SKIPPED` | `USE_EVALUATION=false` — node was not run |
| `FAILED` | Evaluation LLM call failed (after retries) — grade = NULL |

---

## Failure Handling

| Grade | Pipeline action | API response |
|-------|----------------|-------------|
| `PASS` | Write normally | `evaluation.overall_quality = "PASS"` |
| `WARN` | Write normally | `evaluation.overall_quality = "WARN"` + issues |
| `FAIL` | Write with FAIL — consumer decides | `evaluation.overall_quality = "FAIL"` |

The API never blocks on evaluation grade. Downstream systems (frontend, clinical portal)
decide how to surface `WARN` and `FAIL` to end users.
