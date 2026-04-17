"""
utils/db.py — SQLite connection helpers and audit-table initialisation.

Clinical source tables (labs_1, meds, etc.) already exist in the DB.
This module creates the three audit/output tables if they don't exist,
and exposes helpers for reading and writing rows.

Usage:
    # Create tables on first run
    python utils/db.py --init-audit-tables

    # Programmatic
    from utils.db import get_connection, init_audit_tables
"""

import argparse
import logging
import sqlite3

from config import get_settings

logger = logging.getLogger(__name__)


# ── DDL ───────────────────────────────────────────────────────────────────────

PATIENT_PIPELINE_CONFIG_DDL = """
CREATE TABLE IF NOT EXISTS patient_pipeline_config (
    patient_id        INTEGER NOT NULL,
    retry_threshold   INTEGER DEFAULT 3,
    use_rag           INTEGER DEFAULT 1,
    created_at        TEXT    DEFAULT (datetime('now')),
    created_by        TEXT
);
"""

PATIENT_SUMMARY_AUDIT_DDL = """
CREATE TABLE IF NOT EXISTS patient_summary_audit (
    audit_id                    TEXT    PRIMARY KEY DEFAULT (lower(hex(randomblob(16)))),
    patient_id                  INTEGER NOT NULL,
    run_date                    TEXT    NOT NULL,
    data_window_start           TEXT,
    data_window_end             TEXT,
    data_structuring_status     TEXT,
    data_structuring_start      TEXT,
    data_structuring_end        TEXT,
    run_lab_analysis_status     TEXT,
    run_lab_analysis_start      TEXT,
    run_lab_analysis_end        TEXT,
    llm_summarization_status    TEXT,
    llm_summarization_start     TEXT,
    llm_summarization_end       TEXT,
    finalize_status             TEXT,
    finalize_start              TEXT,
    finalize_end                TEXT,
    failed_node                 TEXT,
    error_message               TEXT,
    retry_count                 INTEGER DEFAULT 0,
    retry_status                INTEGER DEFAULT 0,
    error_queued                INTEGER DEFAULT 0,
    error_queued_at             TEXT,
    total_duration_seconds      INTEGER
);
"""

PATIENT_SUMMARY_AUDIT_INDEXES = [
    "CREATE INDEX IF NOT EXISTS idx_audit_patient_id ON patient_summary_audit(patient_id);",
    "CREATE INDEX IF NOT EXISTS idx_audit_run_date   ON patient_summary_audit(run_date);",
]

PATIENT_SUMMARY_EVALUATION_DDL = """
CREATE TABLE IF NOT EXISTS patient_summary_evaluation (
    evaluation_id               TEXT    PRIMARY KEY DEFAULT (lower(hex(randomblob(16)))),
    patient_id                  INTEGER NOT NULL,
    audit_id                    TEXT    NOT NULL,
    evaluation_status           TEXT,
    evaluation_start            TEXT,
    evaluation_end              TEXT,
    labs_record_count           INTEGER,
    meds_record_count           INTEGER,
    sessions_record_count       INTEGER,
    hospitalizations_count      INTEGER,
    missed_tx_count             INTEGER,
    access_complications_count  INTEGER,
    overall_grade               TEXT,
    hallucination_detected      INTEGER,
    hallucination_detail        TEXT,
    cosmos_document_id          TEXT
);
"""

PATIENT_SUMMARY_EVALUATION_INDEXES = [
    "CREATE INDEX IF NOT EXISTS idx_eval_patient_id ON patient_summary_evaluation(patient_id);",
    "CREATE INDEX IF NOT EXISTS idx_eval_audit_id   ON patient_summary_evaluation(audit_id);",
]

PATIENT_SUMMARIES_DDL = """
CREATE TABLE IF NOT EXISTS patient_summaries (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    patient_id       INTEGER NOT NULL,
    generated_at     TEXT    NOT NULL,
    risk_level       TEXT    NOT NULL,
    risk_score       INTEGER NOT NULL,
    rag_used         INTEGER NOT NULL DEFAULT 0,
    summary_json     TEXT    NOT NULL,
    short_summary    TEXT,
    evaluation_json  TEXT,
    pipeline_version TEXT    NOT NULL DEFAULT '0.1.0',
    lookback_days    INTEGER NOT NULL DEFAULT 60
);
"""

PATIENT_SUMMARIES_INDEXES = [
    "CREATE INDEX IF NOT EXISTS idx_summaries_patient_id   ON patient_summaries(patient_id);",
    "CREATE INDEX IF NOT EXISTS idx_summaries_generated_at ON patient_summaries(generated_at);",
]


# ── Connection ────────────────────────────────────────────────────────────────

def get_connection(db_path: str | None = None) -> sqlite3.Connection:
    """Return a sqlite3 Connection with row_factory set to sqlite3.Row."""
    if db_path is None:
        db_path = get_settings().db_path
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    return conn


# ── Init ──────────────────────────────────────────────────────────────────────

def init_audit_tables(db_path: str | None = None) -> None:
    """Create all audit and output tables (idempotent)."""
    conn = get_connection(db_path)
    try:
        conn.execute(PATIENT_PIPELINE_CONFIG_DDL)

        conn.execute(PATIENT_SUMMARY_AUDIT_DDL)
        for idx in PATIENT_SUMMARY_AUDIT_INDEXES:
            conn.execute(idx)

        conn.execute(PATIENT_SUMMARY_EVALUATION_DDL)
        for idx in PATIENT_SUMMARY_EVALUATION_INDEXES:
            conn.execute(idx)

        conn.execute(PATIENT_SUMMARIES_DDL)
        for idx in PATIENT_SUMMARIES_INDEXES:
            conn.execute(idx)

        conn.commit()
        logger.info("Audit tables created / verified in %s", db_path or get_settings().db_path)
    finally:
        conn.close()


# ── CLI ───────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Database utilities")
    parser.add_argument(
        "--init-audit-tables",
        action="store_true",
        help="Create audit and output tables in the configured SQLite DB",
    )
    args = parser.parse_args()

    logging.basicConfig(level="INFO")

    if args.init_audit_tables:
        init_audit_tables()
        print("Done — audit tables created.")
    else:
        parser.print_help()
