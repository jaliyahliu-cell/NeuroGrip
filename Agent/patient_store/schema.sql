-- 仅保存随机编号、摘要键、版本、时间和受保护的数据块。
CREATE TABLE patients (
    patient_ref TEXT PRIMARY KEY NOT NULL,
    storage_consent_at TEXT NOT NULL
) STRICT;

CREATE TABLE assessments (
    patient_ref TEXT NOT NULL REFERENCES patients ON DELETE CASCADE,
    revision INTEGER NOT NULL CHECK(revision >= 1),
    saved_at TEXT NOT NULL,
    profile BLOB NOT NULL,
    PRIMARY KEY(patient_ref, revision)
) STRICT;

CREATE TABLE plans (
    plan_id TEXT PRIMARY KEY NOT NULL,
    patient_ref TEXT NOT NULL,
    revision INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    draft BLOB NOT NULL,
    FOREIGN KEY(patient_ref,revision) REFERENCES assessments ON DELETE CASCADE
) STRICT;

CREATE TABLE training_sessions (
    result_key TEXT PRIMARY KEY NOT NULL,
    task_key TEXT NOT NULL UNIQUE,
    plan_id TEXT NOT NULL REFERENCES plans ON DELETE CASCADE,
    recorded_at TEXT NOT NULL,
    game_data BLOB NOT NULL
) STRICT;

CREATE TABLE patient_feedback (
    result_key TEXT NOT NULL REFERENCES training_sessions ON DELETE CASCADE,
    version INTEGER NOT NULL CHECK(version >= 1),
    received_at TEXT NOT NULL,
    self_report BLOB NOT NULL,
    PRIMARY KEY(result_key,version)
) STRICT;

CREATE TABLE adjustments (
    result_key TEXT NOT NULL REFERENCES training_sessions ON DELETE CASCADE,
    version INTEGER NOT NULL CHECK(version >= 0),
    recorded_at TEXT NOT NULL,
    candidate BLOB NOT NULL,
    PRIMARY KEY(result_key,version)
) STRICT;

CREATE INDEX plans_by_patient ON plans(patient_ref, revision);
CREATE INDEX training_by_plan ON training_sessions(plan_id, recorded_at);
PRAGMA application_id = 1313296468;
PRAGMA user_version = 1;
