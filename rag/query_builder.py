"""
rag/query_builder.py — Builds Chroma queries from abnormal lab flags.

Takes state["abnormal_labs"] (list of dicts with name, value, unit, domain,
severity) and produces one semantic query string per domain for retrieval.
"""

import logging

logger = logging.getLogger(__name__)

# Map (lab_name, domain) → query template
_QUERY_TEMPLATES: dict[str, str] = {
    "Hemoglobin": (
        "Hemoglobin {value} below 10 ESA initiation threshold anemia"
    ),
    "Potassium": (
        "Potassium {value} hyperkalemia dangerous dialysis management"
    ),
    "Phosphorus": (
        "Phosphorus {value} elevated hyperphosphatemia 3.5-5.5 binder management"
    ),
    "PTH": (
        "PTH {value} elevated secondary hyperparathyroidism 150-600 calcimimetic"
    ),
    "Calcium": (
        "Calcium {value} abnormal mineral bone disease dialysis"
    ),
    "Albumin": (
        "Albumin {value} hypoalbuminemia malnutrition dialysis protein"
    ),
    "Kt/V": (
        "Kt/V {value} inadequate below 1.2 KDOQI session prescription"
    ),
    "Ferritin": (
        "Ferritin {value} iron stores ESA response anemia management"
    ),
    "TSAT": (
        "TSAT {value} iron saturation low anemia IV iron"
    ),
    "Bicarbonate": (
        "Bicarbonate {value} metabolic acidosis dialysis management"
    ),
}


def build_queries(abnormal_labs: list[dict]) -> list[dict]:
    """
    Build one query per abnormal lab entry.

    Returns a list of dicts:
        [{"domain": "anemia", "query": "Hemoglobin 7.8 below 10 ESA ..."}]
    """
    queries: list[dict] = []
    seen_domains: set[str] = set()

    for lab in abnormal_labs:
        name = lab.get("name", "")
        domain = lab.get("domain", "")
        value = lab.get("value", "")

        if domain in seen_domains:
            continue  # one query per domain is sufficient

        template = _QUERY_TEMPLATES.get(name)
        if template:
            query_text = template.format(value=value)
        else:
            # Fallback generic query
            query_text = f"{name} {value} abnormal dialysis management guideline"

        queries.append({"domain": domain, "query": query_text})
        seen_domains.add(domain)
        logger.debug("query_builder: domain=%s query=%s", domain, query_text)

    return queries
