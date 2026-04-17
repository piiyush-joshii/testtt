"""
setup_db.py — Create the SQLite database with clinical source tables,
audit tables, and mock data.

This is a one-time setup script. It:
1. Creates the db/ directory
2. Creates clinical source tables (labs_1, meds, hospitalizations, etc.)
3. Creates audit/output tables via utils/db.init_audit_tables()
4. Loads mock data from dialysis_mock_data.sql
5. Seeds a patient_pipeline_config row for demo

Usage:
    python setup_db.py
"""

import logging
import os
import sqlite3

from config import get_settings
from utils.db import init_audit_tables

logger = logging.getLogger(__name__)

# ── Clinical source table DDL ─────────────────────────────────────────────────
# These map the mock data INSERT statements to proper table schemas.
# Column names match the DATA_DICTIONARY.md spec exactly.

CLINICAL_DDL = [
    # labs_1 — Using column names from DATA_DICTIONARY
    """
    CREATE TABLE IF NOT EXISTS labs_1 (
        PATIENT_ID         INTEGER NOT NULL,
        SHORT_DESC         TEXT,
        LAB_DATE_TIME      TEXT,
        LAB_TEST_RESULT    REAL,
        TEST_RESULT_UNITS  TEXT,
        REFERENCE_RANGE    TEXT
    );
    """,
    # meds
    """
    CREATE TABLE IF NOT EXISTS meds (
        PATIENT_ID          INTEGER NOT NULL,
        BRAND_NAME          TEXT,
        LABEL_NAME          TEXT,
        FIRST_DOSE_DATE_TIME TEXT,
        STOP_DATE_TIME      TEXT,
        DOSE                REAL,
        DOSE_UNIT_DESC      TEXT,
        FREQUENCY_CODE      TEXT,
        ROUTE_DESC          TEXT
    );
    """,
    # hospitalizations
    """
    CREATE TABLE IF NOT EXISTS hospitalizations (
        PATIENT_ID              INTEGER NOT NULL,
        NO_SHOW_TYPE            TEXT,
        HOSPITAL_NAME           TEXT,
        HOSPITALIZED_START_DATE TEXT,
        HOSPITALIZED_END_DATE   TEXT
    );
    """,
    # access_complications
    """
    CREATE TABLE IF NOT EXISTS access_complications (
        PATIENT_ID            INTEGER NOT NULL,
        TYPE_DESCRIPTION      TEXT,
        ACCESS_COMPLICATION   TEXT,
        COMPLICATION_DATE     TEXT,
        ACCESS_INTERVENTION   TEXT,
        COMMENTS              TEXT
    );
    """,
    # missed_Tx
    """
    CREATE TABLE IF NOT EXISTS missed_Tx (
        PATIENT_ID     INTEGER NOT NULL,
        DATETIME       TEXT,
        SESSION_NOTES  TEXT
    );
    """,
    # session_var_1kg
    """
    CREATE TABLE IF NOT EXISTS session_var_1kg (
        PATIENT_ID                          INTEGER NOT NULL,
        SESSION_DATE                        TEXT,
        POST_WEIGHT_AFTER_DIALYSIS_SESSION  REAL,
        PRESCRIBED_TARGET_DRY_WEIGHT        REAL
    );
    """,
]

# ── Mock data adapted for source table column names ──────────────────────────
# The dialysis_mock_data.sql uses different table/column names,
# so we translate to match our schema.

MOCK_DATA_SQL = """
-- Session data → session_var_1kg
INSERT INTO session_var_1kg (PATIENT_ID, SESSION_DATE, POST_WEIGHT_AFTER_DIALYSIS_SESSION, PRESCRIBED_TARGET_DRY_WEIGHT) VALUES
(1001, '2025-03-01', 73.2, 71.5),
(1001, '2025-03-04', 74.1, 71.5),
(1001, '2025-03-08', 75.0, 71.5),
(1001, '2025-03-11', 74.8, 71.5),
(1001, '2025-03-15', 76.2, 71.5),
(1002, '2025-03-02', 68.3, 68.0),
(1002, '2025-03-05', 68.5, 68.0),
(1002, '2025-03-09', 67.9, 68.0),
(1002, '2025-03-12', 68.1, 68.0),
(1002, '2025-03-16', 68.4, 68.0),
(1003, '2025-03-01', 82.0, 80.5),
(1003, '2025-03-04', 82.8, 80.5),
(1003, '2025-03-08', 83.5, 80.5),
(1003, '2025-03-11', 84.0, 80.5),
(1003, '2025-03-15', 85.1, 80.5),
(1004, '2025-03-03', 61.5, 61.0),
(1004, '2025-03-07', 62.8, 61.0),
(1004, '2025-03-10', 60.9, 61.0),
(1004, '2025-03-14', 62.5, 61.0),
(1004, '2025-03-17', 61.2, 61.0),
(1005, '2025-03-02', 91.0, 87.5),
(1005, '2025-03-05', 92.5, 87.5),
(1005, '2025-03-09', 90.8, 87.5),
(1005, '2025-03-12', 93.2, 87.5),
(1006, '2025-03-06', 77.0, 76.5),
(1006, '2025-03-10', 77.3, 76.5),
(1006, '2025-03-13', 76.8, 76.5),
(1006, '2025-03-17', 77.5, 76.5),
(1006, '2025-03-20', 77.1, 76.5);

-- Access complications → access_complications
INSERT INTO access_complications (PATIENT_ID, TYPE_DESCRIPTION, ACCESS_COMPLICATION, COMPLICATION_DATE, ACCESS_INTERVENTION, COMMENTS) VALUES
(1001, 'AV Fistula', 'Stenosis', '2025-02-10', 'Angioplasty', 'Flow reduced; angioplasty performed with good result'),
(1001, 'AV Fistula', 'Thrombosis', '2025-03-05', 'Thrombectomy', 'Clot found at anastomosis; urgent thrombectomy done'),
(1002, 'Tunneled CVC', 'Exit site infection', '2025-01-20', 'Antibiotic lock + dressing change', 'Mild erythema, culture sent; started vancomycin'),
(1003, 'AV Graft', 'Pseudoaneurysm', '2025-02-28', 'Surgical repair', 'Expanding pseudoaneurysm at mid-graft; repaired'),
(1003, 'AV Graft', 'Infection', '2025-03-10', 'IV antibiotics + wound care', 'Graft site erythema and purulent discharge'),
(1004, 'AV Fistula', 'Steal syndrome', '2025-03-01', 'DRIL procedure', 'Hand ischemia noted post-fistula maturation'),
(1004, 'AV Fistula', 'Prolonged bleeding', '2025-03-14', 'Pressure dressing', 'Post-session bleeding >15 min; compression applied'),
(1005, 'Tunneled CVC', 'Bacteremia', '2025-02-15', 'CVC removal + new line placed', 'Blood cultures positive for Staph aureus; line changed'),
(1005, 'Tunneled CVC', 'Fibrin sheath', '2025-03-08', 'tPA instillation', 'Poor flows; fibrin sheath confirmed on imaging; tPA given'),
(1006, 'AV Fistula', 'Maturation failure', '2025-03-12', 'Fistulogram + angioplasty', 'Fistula not usable at 8 weeks; angioplasty attempted');

-- Hospitalizations → hospitalizations
INSERT INTO hospitalizations (PATIENT_ID, NO_SHOW_TYPE, HOSPITAL_NAME, HOSPITALIZED_START_DATE, HOSPITALIZED_END_DATE) VALUES
(1001, 'Emergency Admission', 'Apollo Hospitals Mumbai', '2025-01-10', '2025-01-15'),
(1001, 'Planned Admission', 'Apollo Hospitals Mumbai', '2025-02-20', '2025-02-23'),
(1002, 'Emergency Admission', 'Kokilaben Dhirubhai Ambani Hospital', '2025-02-05', '2025-02-07'),
(1003, 'Emergency Admission', 'Lilavati Hospital', '2025-01-18', '2025-01-25'),
(1003, 'Planned Admission', 'Lilavati Hospital', '2025-02-28', '2025-03-02'),
(1003, 'Missed Treatment', 'N/A', '2025-03-09', NULL),
(1004, 'Emergency Admission', 'Hinduja Hospital', '2025-02-14', '2025-02-17'),
(1005, 'Emergency Admission', 'Breach Candy Hospital', '2025-01-05', '2025-01-12'),
(1005, 'Emergency Admission', 'Breach Candy Hospital', '2025-02-18', '2025-02-26'),
(1005, 'Missed Treatment', 'N/A', '2025-03-05', NULL),
(1005, 'Missed Treatment', 'N/A', '2025-03-12', NULL),
(1006, 'Planned Admission', 'Nanavati Hospital', '2025-02-10', '2025-02-13');

-- Labs → labs_1
INSERT INTO labs_1 (PATIENT_ID, SHORT_DESC, LAB_DATE_TIME, LAB_TEST_RESULT, TEST_RESULT_UNITS, REFERENCE_RANGE) VALUES
(1001, 'Hemoglobin', '2025-03-01 08:00:00', 9.2, 'g/dL', '10-12'),
(1001, 'Potassium', '2025-03-01 08:00:00', 5.9, 'mEq/L', '3.5-5.5'),
(1001, 'Phosphorus', '2025-03-01 08:00:00', 6.8, 'mg/dL', '3.5-5.5'),
(1001, 'Kt/V', '2025-03-01 08:00:00', 1.1, NULL, '>=1.2'),
(1001, 'BUN', '2025-03-01 08:00:00', 85.0, 'mg/dL', NULL),
(1001, 'Creatinine', '2025-03-01 08:00:00', 10.4, 'mg/dL', NULL),
(1001, 'Calcium', '2025-03-01 08:00:00', 8.1, 'mg/dL', '8.4-9.5'),
(1001, 'PTH', '2025-03-01 08:00:00', 620.0, 'pg/mL', '150-600'),
(1002, 'Hemoglobin', '2025-03-02 08:30:00', 11.4, 'g/dL', '10-12'),
(1002, 'Potassium', '2025-03-02 08:30:00', 4.5, 'mEq/L', '3.5-5.5'),
(1002, 'Phosphorus', '2025-03-02 08:30:00', 4.2, 'mg/dL', '3.5-5.5'),
(1002, 'Kt/V', '2025-03-02 08:30:00', 1.4, NULL, '>=1.2'),
(1002, 'BUN', '2025-03-02 08:30:00', 52.0, 'mg/dL', NULL),
(1002, 'Creatinine', '2025-03-02 08:30:00', 7.8, 'mg/dL', NULL),
(1002, 'Calcium', '2025-03-02 08:30:00', 9.2, 'mg/dL', '8.4-9.5'),
(1002, 'PTH', '2025-03-02 08:30:00', 210.0, 'pg/mL', '150-600'),
(1003, 'Hemoglobin', '2025-03-01 07:45:00', 8.4, 'g/dL', '10-12'),
(1003, 'Potassium', '2025-03-01 07:45:00', 6.3, 'mEq/L', '3.5-5.5'),
(1003, 'Phosphorus', '2025-03-01 07:45:00', 7.5, 'mg/dL', '3.5-5.5'),
(1003, 'Kt/V', '2025-03-01 07:45:00', 0.9, NULL, '>=1.2'),
(1003, 'BUN', '2025-03-01 07:45:00', 102.0, 'mg/dL', NULL),
(1003, 'Creatinine', '2025-03-01 07:45:00', 12.1, 'mg/dL', NULL),
(1003, 'Calcium', '2025-03-01 07:45:00', 7.8, 'mg/dL', '8.4-9.5'),
(1003, 'PTH', '2025-03-01 07:45:00', 890.0, 'pg/mL', '150-600'),
(1004, 'Hemoglobin', '2025-03-03 08:00:00', 10.1, 'g/dL', '10-12'),
(1004, 'Potassium', '2025-03-03 08:00:00', 5.1, 'mEq/L', '3.5-5.5'),
(1004, 'Phosphorus', '2025-03-03 08:00:00', 5.5, 'mg/dL', '3.5-5.5'),
(1004, 'Kt/V', '2025-03-03 08:00:00', 1.2, NULL, '>=1.2'),
(1004, 'BUN', '2025-03-03 08:00:00', 68.0, 'mg/dL', NULL),
(1004, 'Creatinine', '2025-03-03 08:00:00', 9.0, 'mg/dL', NULL),
(1004, 'Calcium', '2025-03-03 08:00:00', 8.8, 'mg/dL', '8.4-9.5'),
(1004, 'PTH', '2025-03-03 08:00:00', 340.0, 'pg/mL', '150-600'),
(1005, 'Hemoglobin', '2025-03-02 09:00:00', 7.8, 'g/dL', '10-12'),
(1005, 'Potassium', '2025-03-02 09:00:00', 6.7, 'mEq/L', '3.5-5.5'),
(1005, 'Phosphorus', '2025-03-02 09:00:00', 8.1, 'mg/dL', '3.5-5.5'),
(1005, 'Kt/V', '2025-03-02 09:00:00', 0.85, NULL, '>=1.2'),
(1005, 'BUN', '2025-03-02 09:00:00', 118.0, 'mg/dL', NULL),
(1005, 'Creatinine', '2025-03-02 09:00:00', 13.5, 'mg/dL', NULL),
(1005, 'Calcium', '2025-03-02 09:00:00', 7.2, 'mg/dL', '8.4-9.5'),
(1005, 'PTH', '2025-03-02 09:00:00', 1100.0, 'pg/mL', '150-600'),
(1006, 'Hemoglobin', '2025-03-06 08:15:00', 10.8, 'g/dL', '10-12'),
(1006, 'Potassium', '2025-03-06 08:15:00', 4.8, 'mEq/L', '3.5-5.5'),
(1006, 'Phosphorus', '2025-03-06 08:15:00', 4.9, 'mg/dL', '3.5-5.5'),
(1006, 'Kt/V', '2025-03-06 08:15:00', 1.3, NULL, '>=1.2'),
(1006, 'BUN', '2025-03-06 08:15:00', 61.0, 'mg/dL', NULL),
(1006, 'Creatinine', '2025-03-06 08:15:00', 8.6, 'mg/dL', NULL),
(1006, 'Calcium', '2025-03-06 08:15:00', 9.0, 'mg/dL', '8.4-9.5'),
(1006, 'PTH', '2025-03-06 08:15:00', 275.0, 'pg/mL', '150-600');

-- Medications → meds
INSERT INTO meds (PATIENT_ID, BRAND_NAME, LABEL_NAME, FIRST_DOSE_DATE_TIME, STOP_DATE_TIME, DOSE, DOSE_UNIT_DESC) VALUES
(1001, 'Epogen', 'Epoetin Alfa', '2024-10-01 08:00:00', NULL, 4000, 'units'),
(1001, 'PhosLo', 'Calcium Acetate', '2024-10-01 08:00:00', NULL, 667, 'mg'),
(1001, 'Sensipar', 'Cinacalcet', '2025-01-15 08:00:00', NULL, 30, 'mg'),
(1001, 'Lasix', 'Furosemide', '2025-02-01 08:00:00', NULL, 80, 'mg'),
(1001, 'Norvasc', 'Amlodipine', '2024-09-01 08:00:00', NULL, 10, 'mg'),
(1002, 'Aranesp', 'Darbepoetin Alfa', '2024-11-01 08:00:00', NULL, 25, 'mcg'),
(1002, 'Renvela', 'Sevelamer Carbonate', '2024-11-01 08:00:00', NULL, 800, 'mg'),
(1002, 'Zemplar', 'Paricalcitol', '2025-01-01 08:00:00', NULL, 2, 'mcg'),
(1002, 'Toprol XL', 'Metoprolol Succinate', '2024-08-01 08:00:00', NULL, 50, 'mg'),
(1003, 'Epogen', 'Epoetin Alfa', '2024-09-01 08:00:00', NULL, 6000, 'units'),
(1003, 'Auryxia', 'Ferric Citrate', '2025-01-10 08:00:00', NULL, 210, 'mg'),
(1003, 'Sensipar', 'Cinacalcet', '2024-12-01 08:00:00', NULL, 60, 'mg'),
(1003, 'Lisinopril', 'Lisinopril', '2024-07-01 08:00:00', '2025-02-28 08:00:00', 10, 'mg'),
(1003, 'Carvedilol', 'Carvedilol', '2025-01-01 08:00:00', NULL, 12.5, 'mg'),
(1004, 'Aranesp', 'Darbepoetin Alfa', '2025-01-01 08:00:00', NULL, 40, 'mcg'),
(1004, 'PhosLo', 'Calcium Acetate', '2025-01-01 08:00:00', NULL, 667, 'mg'),
(1004, 'Vitamin D3', 'Cholecalciferol', '2024-12-01 08:00:00', NULL, 1000, 'units'),
(1004, 'Atenolol', 'Atenolol', '2024-10-01 08:00:00', NULL, 25, 'mg'),
(1005, 'Epogen', 'Epoetin Alfa', '2024-07-01 08:00:00', NULL, 8000, 'units'),
(1005, 'Renvela', 'Sevelamer Carbonate', '2024-07-01 08:00:00', NULL, 1600, 'mg'),
(1005, 'Sensipar', 'Cinacalcet', '2024-09-01 08:00:00', NULL, 90, 'mg'),
(1005, 'Lasix', 'Furosemide', '2024-10-01 08:00:00', NULL, 120, 'mg'),
(1005, 'Coreg', 'Carvedilol', '2024-11-01 08:00:00', NULL, 25, 'mg'),
(1005, 'Venofer', 'Iron Sucrose', '2025-02-01 08:00:00', '2025-03-01 08:00:00', 100, 'mg'),
(1006, 'Aranesp', 'Darbepoetin Alfa', '2025-02-10 08:00:00', NULL, 25, 'mcg'),
(1006, 'Renvela', 'Sevelamer Carbonate', '2025-02-10 08:00:00', NULL, 800, 'mg'),
(1006, 'Zemplar', 'Paricalcitol', '2025-02-10 08:00:00', NULL, 1, 'mcg'),
(1006, 'Amlodipine', 'Amlodipine', '2025-02-10 08:00:00', NULL, 5, 'mg');

-- Missed treatments → missed_Tx
INSERT INTO missed_Tx (PATIENT_ID, DATETIME, SESSION_NOTES) VALUES
(1003, '2025-03-09', 'Patient reported transportation issue'),
(1005, '2025-03-05', 'Patient refused treatment due to fatigue'),
(1005, '2025-03-12', 'No-show — unable to reach patient');

-- Patient pipeline config (demo seed)
INSERT INTO patient_pipeline_config (patient_id, retry_threshold, use_rag, created_by) VALUES
(1001, 3, 0, 'setup_db'),
(1002, 3, 0, 'setup_db'),
(1003, 3, 0, 'setup_db'),
(1004, 3, 0, 'setup_db'),
(1005, 3, 0, 'setup_db'),
(1006, 3, 0, 'setup_db');
"""


def setup():
    """Create the full database with source tables, audit tables, and mock data."""
    logging.basicConfig(level="INFO")
    settings = get_settings()

    # Ensure db directory exists
    db_dir = os.path.dirname(settings.db_path)
    if db_dir:
        os.makedirs(db_dir, exist_ok=True)

    # Remove existing DB for a clean setup
    if os.path.exists(settings.db_path):
        os.remove(settings.db_path)
        logger.info("Removed existing database at %s", settings.db_path)

    logger.info("Creating database at %s", settings.db_path)

    # Create clinical source tables
    conn = sqlite3.connect(settings.db_path)
    for ddl in CLINICAL_DDL:
        conn.execute(ddl)
    conn.commit()
    conn.close()
    logger.info("Clinical source tables created")

    # Create audit/output tables (must happen BEFORE mock data
    # because MOCK_DATA_SQL inserts into patient_pipeline_config)
    init_audit_tables()
    logger.info("Audit and output tables created")

    # Load mock data (includes clinical data + pipeline config seeds)
    conn = sqlite3.connect(settings.db_path)
    conn.executescript(MOCK_DATA_SQL)
    logger.info("Mock data loaded")
    conn.close()

    # Verify
    conn = sqlite3.connect(settings.db_path)
    tables = [
        r[0]
        for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
        ).fetchall()
    ]
    conn.close()

    logger.info("Database ready. Tables: %s", tables)
    print(f"\nDatabase created at: {settings.db_path}")
    print(f"Tables: {tables}")
    print("\nYou can now run:")
    print("  python pipeline/main.py --patient_id 1001")
    print("  uvicorn api.main:app --reload --port 8000")


if __name__ == "__main__":
    setup()
