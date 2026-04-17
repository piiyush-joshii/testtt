-- ============================================================
-- MOCK DATASET: AI-Driven Patient Clinical Summary & Risk Assessment
-- Use Case: Dialysis Patient Data
-- Patients: 6 (IDs: 1001–1006), ~30+ records per table
-- ============================================================

-- ============================================================
-- TABLE 1: Dialysis_Sessions
-- ============================================================
INSERT INTO Dialysis_Sessions (patient_id, session_date, post_weight_after_dialysis, prescribed_target_dry_weight) VALUES
-- Patient 1001: Consistently above dry weight (high risk)
(1001, '2025-03-01', 73.2, 71.5),
(1001, '2025-03-04', 74.1, 71.5),
(1001, '2025-03-08', 75.0, 71.5),
(1001, '2025-03-11', 74.8, 71.5),
(1001, '2025-03-15', 76.2, 71.5),  -- variance >1kg, flag

-- Patient 1002: Well-controlled weight (low risk)
(1002, '2025-03-02', 68.3, 68.0),
(1002, '2025-03-05', 68.5, 68.0),
(1002, '2025-03-09', 67.9, 68.0),
(1002, '2025-03-12', 68.1, 68.0),
(1002, '2025-03-16', 68.4, 68.0),

-- Patient 1003: Increasing trend (medium-high risk)
(1003, '2025-03-01', 82.0, 80.5),
(1003, '2025-03-04', 82.8, 80.5),
(1003, '2025-03-08', 83.5, 80.5),  -- variance >1kg
(1003, '2025-03-11', 84.0, 80.5),  -- variance >1kg
(1003, '2025-03-15', 85.1, 80.5),  -- variance >4kg, critical

-- Patient 1004: Erratic weights (medium risk)
(1004, '2025-03-03', 61.5, 61.0),
(1004, '2025-03-07', 62.8, 61.0),  -- variance >1kg
(1004, '2025-03-10', 60.9, 61.0),
(1004, '2025-03-14', 62.5, 61.0),  -- variance >1kg
(1004, '2025-03-17', 61.2, 61.0),

-- Patient 1005: Severely fluid overloaded (high risk)
(1005, '2025-03-02', 91.0, 87.5),  -- variance >1kg
(1005, '2025-03-05', 92.5, 87.5),  -- variance >1kg
(1005, '2025-03-09', 90.8, 87.5),  -- variance >1kg
(1005, '2025-03-12', 93.2, 87.5),  -- critical

-- Patient 1006: New patient, stable (low-medium risk)
(1006, '2025-03-06', 77.0, 76.5),
(1006, '2025-03-10', 77.3, 76.5),
(1006, '2025-03-13', 76.8, 76.5),
(1006, '2025-03-17', 77.5, 76.5),
(1006, '2025-03-20', 77.1, 76.5);


-- ============================================================
-- TABLE 2: Access_Complications
-- ============================================================
INSERT INTO Access_Complications (patient_id, access_type, access_complication, complication_date, access_intervention, comments) VALUES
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


-- ============================================================
-- TABLE 3: Hospitalization
-- ============================================================
INSERT INTO Hospitalization (patient_id, no_show_type, hospital_name, hospitalized_start_date, hospitalized_end_date) VALUES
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


-- ============================================================
-- TABLE 4: Labs
-- ============================================================
INSERT INTO Labs (patient_id, lab_name, date_time, result_value) VALUES
-- Patient 1001
(1001, 'Hemoglobin', '2025-03-01 08:00:00', 9.2),       -- low
(1001, 'Potassium', '2025-03-01 08:00:00', 5.9),         -- high
(1001, 'Phosphorus', '2025-03-01 08:00:00', 6.8),        -- high
(1001, 'Kt/V', '2025-03-01 08:00:00', 1.1),              -- borderline
(1001, 'BUN', '2025-03-01 08:00:00', 85.0),              -- high
(1001, 'Creatinine', '2025-03-01 08:00:00', 10.4),
(1001, 'Calcium', '2025-03-01 08:00:00', 8.1),
(1001, 'PTH', '2025-03-01 08:00:00', 620.0),             -- high

-- Patient 1002
(1002, 'Hemoglobin', '2025-03-02 08:30:00', 11.4),       -- normal
(1002, 'Potassium', '2025-03-02 08:30:00', 4.5),
(1002, 'Phosphorus', '2025-03-02 08:30:00', 4.2),
(1002, 'Kt/V', '2025-03-02 08:30:00', 1.4),              -- adequate
(1002, 'BUN', '2025-03-02 08:30:00', 52.0),
(1002, 'Creatinine', '2025-03-02 08:30:00', 7.8),
(1002, 'Calcium', '2025-03-02 08:30:00', 9.2),
(1002, 'PTH', '2025-03-02 08:30:00', 210.0),

-- Patient 1003
(1003, 'Hemoglobin', '2025-03-01 07:45:00', 8.4),        -- low
(1003, 'Potassium', '2025-03-01 07:45:00', 6.3),         -- critical high
(1003, 'Phosphorus', '2025-03-01 07:45:00', 7.5),        -- high
(1003, 'Kt/V', '2025-03-01 07:45:00', 0.9),              -- inadequate
(1003, 'BUN', '2025-03-01 07:45:00', 102.0),             -- high
(1003, 'Creatinine', '2025-03-01 07:45:00', 12.1),
(1003, 'Calcium', '2025-03-01 07:45:00', 7.8),           -- low
(1003, 'PTH', '2025-03-01 07:45:00', 890.0),             -- very high

-- Patient 1004
(1004, 'Hemoglobin', '2025-03-03 08:00:00', 10.1),
(1004, 'Potassium', '2025-03-03 08:00:00', 5.1),
(1004, 'Phosphorus', '2025-03-03 08:00:00', 5.5),        -- high
(1004, 'Kt/V', '2025-03-03 08:00:00', 1.2),
(1004, 'BUN', '2025-03-03 08:00:00', 68.0),
(1004, 'Creatinine', '2025-03-03 08:00:00', 9.0),
(1004, 'Calcium', '2025-03-03 08:00:00', 8.8),
(1004, 'PTH', '2025-03-03 08:00:00', 340.0),

-- Patient 1005
(1005, 'Hemoglobin', '2025-03-02 09:00:00', 7.8),        -- critically low
(1005, 'Potassium', '2025-03-02 09:00:00', 6.7),         -- critical
(1005, 'Phosphorus', '2025-03-02 09:00:00', 8.1),        -- critical
(1005, 'Kt/V', '2025-03-02 09:00:00', 0.85),             -- inadequate
(1005, 'BUN', '2025-03-02 09:00:00', 118.0),             -- critical
(1005, 'Creatinine', '2025-03-02 09:00:00', 13.5),
(1005, 'Calcium', '2025-03-02 09:00:00', 7.2),           -- low
(1005, 'PTH', '2025-03-02 09:00:00', 1100.0),            -- very high

-- Patient 1006
(1006, 'Hemoglobin', '2025-03-06 08:15:00', 10.8),
(1006, 'Potassium', '2025-03-06 08:15:00', 4.8),
(1006, 'Phosphorus', '2025-03-06 08:15:00', 4.9),
(1006, 'Kt/V', '2025-03-06 08:15:00', 1.3),
(1006, 'BUN', '2025-03-06 08:15:00', 61.0),
(1006, 'Creatinine', '2025-03-06 08:15:00', 8.6),
(1006, 'Calcium', '2025-03-06 08:15:00', 9.0),
(1006, 'PTH', '2025-03-06 08:15:00', 275.0);


-- ============================================================
-- TABLE 5: Medication_List
-- ============================================================
INSERT INTO Medication_List (patient_id, brand_name, label_name, first_dose_date_time, stop_date_time, dose, dose_unit_desc) VALUES
-- Patient 1001
(1001, 'Epogen', 'Epoetin Alfa', '2024-10-01 08:00:00', NULL, 4000, 'units'),
(1001, 'PhosLo', 'Calcium Acetate', '2024-10-01 08:00:00', NULL, 667, 'mg'),
(1001, 'Sensipar', 'Cinacalcet', '2025-01-15 08:00:00', NULL, 30, 'mg'),
(1001, 'Lasix', 'Furosemide', '2025-02-01 08:00:00', NULL, 80, 'mg'),
(1001, 'Norvasc', 'Amlodipine', '2024-09-01 08:00:00', NULL, 10, 'mg'),

-- Patient 1002
(1002, 'Aranesp', 'Darbepoetin Alfa', '2024-11-01 08:00:00', NULL, 25, 'mcg'),
(1002, 'Renvela', 'Sevelamer Carbonate', '2024-11-01 08:00:00', NULL, 800, 'mg'),
(1002, 'Zemplar', 'Paricalcitol', '2025-01-01 08:00:00', NULL, 2, 'mcg'),
(1002, 'Toprol XL', 'Metoprolol Succinate', '2024-08-01 08:00:00', NULL, 50, 'mg'),

-- Patient 1003
(1003, 'Epogen', 'Epoetin Alfa', '2024-09-01 08:00:00', NULL, 6000, 'units'),
(1003, 'Auryxia', 'Ferric Citrate', '2025-01-10 08:00:00', NULL, 210, 'mg'),
(1003, 'Sensipar', 'Cinacalcet', '2024-12-01 08:00:00', NULL, 60, 'mg'),
(1003, 'Lisinopril', 'Lisinopril', '2024-07-01 08:00:00', '2025-02-28 08:00:00', 10, 'mg'),  -- stopped
(1003, 'Carvedilol', 'Carvedilol', '2025-01-01 08:00:00', NULL, 12.5, 'mg'),

-- Patient 1004
(1004, 'Aranesp', 'Darbepoetin Alfa', '2025-01-01 08:00:00', NULL, 40, 'mcg'),
(1004, 'PhosLo', 'Calcium Acetate', '2025-01-01 08:00:00', NULL, 667, 'mg'),
(1004, 'Vitamin D3', 'Cholecalciferol', '2024-12-01 08:00:00', NULL, 1000, 'units'),
(1004, 'Atenolol', 'Atenolol', '2024-10-01 08:00:00', NULL, 25, 'mg'),

-- Patient 1005
(1005, 'Epogen', 'Epoetin Alfa', '2024-07-01 08:00:00', NULL, 8000, 'units'),
(1005, 'Renvela', 'Sevelamer Carbonate', '2024-07-01 08:00:00', NULL, 1600, 'mg'),
(1005, 'Sensipar', 'Cinacalcet', '2024-09-01 08:00:00', NULL, 90, 'mg'),
(1005, 'Lasix', 'Furosemide', '2024-10-01 08:00:00', NULL, 120, 'mg'),
(1005, 'Coreg', 'Carvedilol', '2024-11-01 08:00:00', NULL, 25, 'mg'),
(1005, 'Venofer', 'Iron Sucrose', '2025-02-01 08:00:00', '2025-03-01 08:00:00', 100, 'mg'),  -- completed course

-- Patient 1006
(1006, 'Aranesp', 'Darbepoetin Alfa', '2025-02-10 08:00:00', NULL, 25, 'mcg'),
(1006, 'Renvela', 'Sevelamer Carbonate', '2025-02-10 08:00:00', NULL, 800, 'mg'),
(1006, 'Zemplar', 'Paricalcitol', '2025-02-10 08:00:00', NULL, 1, 'mcg'),
(1006, 'Amlodipine', 'Amlodipine', '2025-02-10 08:00:00', NULL, 5, 'mg');


-- ============================================================
-- SUMMARY OF PATIENTS & RISK INDICATORS
-- ============================================================
-- Patient 1001 | MEDIUM-HIGH  | Weight variance, high K+/Phos/PTH, low Hgb, 2 hospitalizations
-- Patient 1002 | LOW          | All labs stable, adequate Kt/V, no major complications
-- Patient 1003 | HIGH         | Critical K+ 6.3, Kt/V 0.9, multiple hospitalizations, missed session
-- Patient 1004 | MEDIUM       | Erratic weights, access complications (steal, bleeding)
-- Patient 1005 | CRITICAL     | Kt/V 0.85, K+ 6.7, Hgb 7.8, 2 missed sessions, 2 hospitalizations
-- Patient 1006 | LOW-MEDIUM   | New patient, access maturation failure, otherwise stable
-- ============================================================
