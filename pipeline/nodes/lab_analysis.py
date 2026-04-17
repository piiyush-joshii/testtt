"""
pipeline/nodes/lab_analysis.py — Risk engine and abnormal-lab flagging.

Pure Python — no LLM call.  Pre-computes risk_level, risk_score, risk_factors,
critical_flags, abnormal_labs, and lab_analysis before any LLM summarisation.
The LLM cannot override the risk_level.

Audit columns: run_lab_analysis_status / start / end
"""

import logging
from datetime import datetime, timedelta

from pipeline.state import PipelineState
from utils.helpers import now_iso, safe_float

logger = logging.getLogger(__name__)

# ── Risk scoring rules from ARCHITECTURE.md ──────────────────────────────────

RISK_THRESHOLDS = [
    # (condition_name, check_fn, points)
]


def _latest_lab(labs: list[dict], name: str) -> dict | None:
    """Return the most recent lab row matching SHORT_DESC == name (case-insensitive)."""
    matches = [
        lab for lab in labs
        if (lab.get("SHORT_DESC") or "").lower() == name.lower()
    ]
    if not matches:
        return None
    # Sort by date descending, take latest
    matches.sort(key=lambda x: x.get("LAB_DATE_TIME", ""), reverse=True)
    return matches[0]


def _latest_lab_value(labs: list[dict], name: str) -> float | None:
    """Return the numeric value of the most recent lab with the given name."""
    row = _latest_lab(labs, name)
    if row is None:
        return None
    val = safe_float(row.get("LAB_TEST_RESULT"), default=None)
    return val


def lab_analysis_node(state: PipelineState) -> dict:
    """
    Run the rule-based risk engine on structured_data.
    Returns risk_level, risk_score, risk_factors, critical_flags,
    abnormal_labs, and lab_analysis.
    """
    start = now_iso()
    logger.info("run_lab_analysis: patient_id=%s", state["patient_id"])

    try:
        data = state.get("structured_data") or {}
        labs = data.get("labs", [])
        sessions = data.get("sessions", [])
        missed_tx = data.get("missed_tx", [])
        hospitalizations = data.get("hospitalizations", [])
        access_complications = data.get("access_complications", [])

        score = 0
        risk_factors: list[str] = []
        critical_flags: list[str] = []
        abnormal_labs: list[dict] = []
        lab_analysis_details: dict = {}

        # ── Potassium ────────────────────────────────────────────────────
        k_val = _latest_lab_value(labs, "Potassium")
        if k_val is not None:
            lab_analysis_details["potassium"] = {"value": k_val, "unit": "mEq/L"}
            if k_val > 6.5:
                score += 25
                risk_factors.append(f"K⁺ {k_val} mEq/L > 6.5 (life-threatening)")
                critical_flags.append(f"CRITICAL: K⁺ = {k_val} mEq/L")
                abnormal_labs.append({
                    "name": "Potassium", "value": k_val, "unit": "mEq/L",
                    "domain": "electrolytes", "severity": "critical",
                })
            elif k_val >= 6.0:
                score += 15
                risk_factors.append(f"K⁺ {k_val} mEq/L in 6.0–6.5 range (danger)")
                abnormal_labs.append({
                    "name": "Potassium", "value": k_val, "unit": "mEq/L",
                    "domain": "electrolytes", "severity": "high",
                })

        # ── Hemoglobin ───────────────────────────────────────────────────
        hgb_val = _latest_lab_value(labs, "Hemoglobin")
        if hgb_val is not None:
            lab_analysis_details["hemoglobin"] = {"value": hgb_val, "unit": "g/dL"}
            if hgb_val < 8.0:
                score += 20
                risk_factors.append(f"Hgb {hgb_val} g/dL < 8 (severe anemia)")
                critical_flags.append(f"CRITICAL: Hgb = {hgb_val} g/dL")
                abnormal_labs.append({
                    "name": "Hemoglobin", "value": hgb_val, "unit": "g/dL",
                    "domain": "anemia", "severity": "critical",
                })
            elif hgb_val < 10.0:
                abnormal_labs.append({
                    "name": "Hemoglobin", "value": hgb_val, "unit": "g/dL",
                    "domain": "anemia", "severity": "moderate",
                })

        # ── Post-weight variance ─────────────────────────────────────────
        max_variance = 0.0
        for session in sessions:
            post_wt = safe_float(session.get("POST_WEIGHT_AFTER_DIALYSIS_SESSION"))
            dry_wt = safe_float(session.get("PRESCRIBED_TARGET_DRY_WEIGHT"))
            if post_wt and dry_wt:
                var = abs(post_wt - dry_wt)
                if var > max_variance:
                    max_variance = var
        if max_variance > 3.0:
            score += 20
            risk_factors.append(f"Post-weight variance {max_variance:.1f} kg > 3 kg (critical)")
            critical_flags.append(f"CRITICAL: Weight variance = {max_variance:.1f} kg")

        # ── Missed sessions ──────────────────────────────────────────────
        # Count missed sessions in last 60 days
        missed_count = len(missed_tx)
        if missed_count >= 3:
            score += 15
            risk_factors.append(f"Missed {missed_count} sessions in lookback window")

        # ── Hospitalization in last 30 days ──────────────────────────────
        recent_hosp = [
            h for h in hospitalizations
            if h.get("HOSPITALIZED_START_DATE")
        ]
        # Approximate: any hospitalization counts (lookback already filtered)
        if recent_hosp:
            score += 15
            risk_factors.append(
                f"{len(recent_hosp)} hospitalization(s) in lookback window"
            )

        # ── Access complication in last 30 days ──────────────────────────
        if access_complications:
            score += 10
            risk_factors.append(
                f"{len(access_complications)} access complication(s) in lookback window"
            )

        # ── Phosphorus ───────────────────────────────────────────────────
        phos_val = _latest_lab_value(labs, "Phosphorus")
        if phos_val is not None:
            lab_analysis_details["phosphorus"] = {"value": phos_val, "unit": "mg/dL"}
            if phos_val > 7.0:
                score += 10
                risk_factors.append(f"Phosphorus {phos_val} mg/dL > 7.0")
                abnormal_labs.append({
                    "name": "Phosphorus", "value": phos_val, "unit": "mg/dL",
                    "domain": "mbd", "severity": "high",
                })

        # ── Albumin ──────────────────────────────────────────────────────
        alb_val = _latest_lab_value(labs, "Albumin")
        if alb_val is not None:
            lab_analysis_details["albumin"] = {"value": alb_val, "unit": "g/dL"}
            if alb_val < 3.0:
                score += 10
                risk_factors.append(f"Albumin {alb_val} g/dL < 3.0")
                abnormal_labs.append({
                    "name": "Albumin", "value": alb_val, "unit": "g/dL",
                    "domain": "nutrition", "severity": "high",
                })

        # ── Additional abnormal lab checks (no score, but flagged) ───────
        # PTH
        pth_val = _latest_lab_value(labs, "PTH")
        if pth_val is not None:
            lab_analysis_details["pth"] = {"value": pth_val, "unit": "pg/mL"}
            if pth_val > 600 or pth_val < 150:
                abnormal_labs.append({
                    "name": "PTH", "value": pth_val, "unit": "pg/mL",
                    "domain": "mbd", "severity": "high" if pth_val > 1000 else "moderate",
                })

        # Kt/V
        ktv_val = _latest_lab_value(labs, "Kt/V")
        if ktv_val is not None:
            lab_analysis_details["ktv"] = {"value": ktv_val}
            if ktv_val < 1.2:
                abnormal_labs.append({
                    "name": "Kt/V", "value": ktv_val, "unit": "",
                    "domain": "adequacy", "severity": "high" if ktv_val < 1.0 else "moderate",
                })

        # Calcium
        ca_val = _latest_lab_value(labs, "Calcium")
        if ca_val is not None:
            lab_analysis_details["calcium"] = {"value": ca_val, "unit": "mg/dL"}
            if ca_val < 8.4 or ca_val > 9.5:
                abnormal_labs.append({
                    "name": "Calcium", "value": ca_val, "unit": "mg/dL",
                    "domain": "mbd", "severity": "moderate",
                })

        # ── Risk level assignment ────────────────────────────────────────
        score = min(score, 100)  # Cap at 100
        if score >= 66:
            risk_level = "CRITICAL"
        elif score >= 41:
            risk_level = "HIGH"
        elif score >= 21:
            risk_level = "MEDIUM"
        else:
            risk_level = "LOW"

        end = now_iso()
        logger.info(
            "run_lab_analysis: SUCCESS — risk_level=%s risk_score=%d "
            "factors=%d flags=%d abnormal=%d",
            risk_level, score, len(risk_factors),
            len(critical_flags), len(abnormal_labs),
        )

        return {
            "risk_level": risk_level,
            "risk_score": score,
            "risk_factors": risk_factors,
            "critical_flags": critical_flags,
            "abnormal_labs": abnormal_labs,
            "lab_analysis": lab_analysis_details,
            "run_lab_analysis_status": "SUCCESS",
            "run_lab_analysis_start": start,
            "run_lab_analysis_end": end,
        }

    except Exception as exc:
        end = now_iso()
        logger.error("run_lab_analysis: FAILED — %s", exc)
        return {
            "run_lab_analysis_status": "FAILED",
            "run_lab_analysis_start": start,
            "run_lab_analysis_end": end,
            "failed_node": "run_lab_analysis",
            "error_message": str(exc),
        }
