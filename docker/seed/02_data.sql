-- Seed data: realistic claims-style dataset with deliberate dirty rows.
-- Dirty rows: null claim_id-equivalent (paid_amount negative), bad status values,
-- orphan member_id, negative claim_amount — for DQ and quarantine testing.

INSERT INTO providers (provider_name, npi, specialty, active) VALUES
  ('Metro Health Clinic',   '1234567890', 'Primary Care',      TRUE),
  ('Riverside Imaging',     '9876543210', 'Radiology',         TRUE),
  ('Valley Surgical Group', '5556667777', 'General Surgery',   TRUE),
  ('Sunshine Pediatrics',   '1112223333', 'Pediatrics',        TRUE),
  ('Inactive Clinic',       NULL,         'Internal Medicine', FALSE);

INSERT INTO members (ssn, first_name, last_name, dob, gender, plan_id, enrolled_at, terminated_at) VALUES
  ('123-45-6789', 'Alice',   'Johnson',  '1985-03-15', 'F', 'PLAN_A', '2020-01-01', NULL),
  ('234-56-7890', 'Bob',     'Williams', '1978-07-22', 'M', 'PLAN_B', '2019-06-01', NULL),
  ('345-67-8901', 'Carol',   'Martinez', '1992-11-30', 'F', 'PLAN_A', '2021-03-01', NULL),
  ('456-78-9012', 'David',   'Brown',    '1960-05-10', 'M', 'PLAN_C', '2018-01-01', '2024-12-31'),
  ('567-89-0123', 'Evelyn',  'Davis',    '2005-08-19', 'F', 'PLAN_B', '2022-09-01', NULL),
  (NULL,          'Unknown', 'Patient',  NULL,          NULL,'PLAN_X', '2023-01-01', NULL); -- dirty: null SSN/DOB

INSERT INTO claims
  (member_id, provider_id, service_date, procedure_code, diagnosis_code,
   claim_amount, paid_amount, claim_status, submitted_at, processed_at, denial_reason)
VALUES
  -- Clean approved claims
  (1, 1, '2024-01-15', '99213', 'Z00.00', 150.00, 120.00, 'APPROVED', '2024-01-20', '2024-01-25', NULL),
  (2, 2, '2024-02-10', '71046', 'J18.9',  800.00, 640.00, 'APPROVED', '2024-02-15', '2024-02-20', NULL),
  (3, 3, '2024-03-05', '27447', 'M17.11',12500.00,10000.00,'APPROVED','2024-03-10','2024-03-20', NULL),
  (1, 4, '2024-04-01', '99392', 'Z00.129', 200.00, 160.00,'APPROVED', '2024-04-05', '2024-04-10', NULL),
  (5, 1, '2024-05-20', '99213', 'J06.9',  150.00, 120.00, 'APPROVED', '2024-05-25', '2024-05-30', NULL),

  -- Pending claims
  (2, 1, '2024-06-01', '99214', 'E11.9',  250.00, NULL,   'PENDING',  '2024-06-05', NULL,         NULL),
  (3, 2, '2024-06-15', '74177', 'R10.9', 1200.00, NULL,   'PENDING',  '2024-06-20', NULL,         NULL),

  -- Denied claims
  (4, 3, '2024-07-01', '27447', 'M17.12', 9000.00, 0.00,  'DENIED',   '2024-07-05', '2024-07-15',
   'Benefit period exhausted'),
  (1, 5, '2024-08-10', '99213', 'Z00.00', 150.00,  0.00,  'DENIED',   '2024-08-15', '2024-08-20',
   'Provider not in network'),

  -- DIRTY ROWS for DQ testing
  -- Negative claim_amount (should trigger min_value DQ rule)
  (2, 1, '2024-09-01', '99213', 'Z00.00', -50.00,  NULL,  'SUBMITTED','2024-09-05', NULL,         NULL),

  -- Orphan member_id = 999 (FK violation, should trigger referential_integrity DQ)
  (999, 1, '2024-09-10', '99213', 'Z00.00', 200.00, NULL, 'SUBMITTED','2024-09-12', NULL,         NULL),

  -- Invalid claim_status (should trigger accepted_values DQ rule)
  (3, 2, '2024-09-15', '71046', 'J18.9',  600.00, NULL,   'INVALID_STATUS','2024-09-16',NULL,     NULL),

  -- NULL procedure_code (nullable column — caught by a DQ warn rule in the bronze layer)
  (1, 1, '2024-09-20', NULL,    'Z00.00', 150.00, NULL,   'SUBMITTED','2024-09-20', NULL,         NULL);
