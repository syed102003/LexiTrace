PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    email TEXT NOT NULL UNIQUE,
    display_name TEXT NOT NULL DEFAULT '',
    password_hash TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS user_llm_credentials (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    provider TEXT NOT NULL,
    model TEXT NOT NULL DEFAULT '',
    encrypted_api_key TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(user_id, provider),
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS lectures (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER,
    title TEXT NOT NULL,
    course_tag TEXT NOT NULL DEFAULT 'General',
    intake_mode TEXT NOT NULL DEFAULT 'file_upload',
    source_filename TEXT NOT NULL,
    source_url TEXT NOT NULL DEFAULT '',
    normalized_url TEXT NOT NULL DEFAULT '',
    source_platform TEXT NOT NULL DEFAULT 'local_upload',
    source_adapter_id TEXT NOT NULL DEFAULT 'local_file_upload',
    retrieval_status TEXT NOT NULL DEFAULT 'stored_local',
    retrieval_error TEXT NOT NULL DEFAULT '',
    stored_media_path TEXT NOT NULL DEFAULT '',
    normalized_audio_path TEXT NOT NULL DEFAULT '',
    media_type TEXT NOT NULL DEFAULT 'audio',
    has_video_track INTEGER NOT NULL DEFAULT 0,
    file_size_bytes INTEGER NOT NULL DEFAULT 0,
    duration_sec REAL,
    is_sample_demo INTEGER NOT NULL DEFAULT 0,
    backend_mode TEXT NOT NULL DEFAULT 'sample_stub',
    notes_disclaimer TEXT NOT NULL DEFAULT '',
    stage_telemetry_json TEXT NOT NULL DEFAULT '{}',
    selected_languages_json TEXT NOT NULL DEFAULT '["en"]',
    primary_language TEXT NOT NULL DEFAULT 'en',
    note_template TEXT NOT NULL DEFAULT 'auto',
    target_note_count INTEGER NOT NULL DEFAULT 5,
    processing_options_json TEXT NOT NULL DEFAULT '{}',
    transcript_dirty INTEGER NOT NULL DEFAULT 0,
    hardware_profile_json TEXT NOT NULL DEFAULT '{}',
    document_title TEXT NOT NULL DEFAULT '',
    document_order_json TEXT NOT NULL DEFAULT '[]',
    export_history_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS processing_jobs (
    id TEXT PRIMARY KEY,
    lecture_id INTEGER NOT NULL,
    status TEXT NOT NULL,
    current_stage_num INTEGER NOT NULL DEFAULT 1,
    progress_pct INTEGER NOT NULL DEFAULT 0,
    stage_message TEXT NOT NULL DEFAULT '',
    stage_log_json TEXT NOT NULL DEFAULT '[]',
    backend_mode TEXT NOT NULL DEFAULT 'sample_stub',
    remote_job_id TEXT NOT NULL DEFAULT '',
    error_message TEXT NOT NULL DEFAULT '',
    started_at TEXT,
    finished_at TEXT,
    created_at TEXT NOT NULL,
    FOREIGN KEY (lecture_id) REFERENCES lectures(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS transcript_segments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    lecture_id INTEGER NOT NULL,
    chunk_index INTEGER NOT NULL,
    segment_index INTEGER NOT NULL,
    start_sec REAL NOT NULL,
    end_sec REAL NOT NULL,
    orig_start_sec REAL NOT NULL DEFAULT 0.0,
    orig_end_sec REAL NOT NULL DEFAULT 0.0,
    timestamp_label TEXT NOT NULL,
    asr_text TEXT NOT NULL,
    edited_text TEXT NOT NULL,
    user_edited INTEGER NOT NULL DEFAULT 0,
    asr_uncertainty_flag TEXT NOT NULL DEFAULT 'Clean',
    uncertainty_detail TEXT NOT NULL DEFAULT '',
    needs_audio_check INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (lecture_id) REFERENCES lectures(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS lecture_notes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    lecture_id INTEGER NOT NULL,
    chunk_index INTEGER NOT NULL,
    sort_order INTEGER NOT NULL DEFAULT 0,
    note_title TEXT NOT NULL DEFAULT '',
    section_type TEXT NOT NULL DEFAULT 'topic',
    content_html TEXT NOT NULL DEFAULT '',
    is_ai_suggested INTEGER NOT NULL DEFAULT 1,
    needs_review INTEGER NOT NULL DEFAULT 0,
    source_segment_ids TEXT NOT NULL DEFAULT '',
    start_sec REAL NOT NULL DEFAULT 0.0,
    end_sec REAL NOT NULL DEFAULT 0.0,
    timestamp_range TEXT NOT NULL DEFAULT '',
    source_asr_excerpt TEXT NOT NULL DEFAULT '',
    english_note TEXT NOT NULL,
    hindi_translation TEXT NOT NULL DEFAULT '',
    urdu_translation TEXT NOT NULL DEFAULT '',
    translations_json TEXT NOT NULL DEFAULT '{}',
    terminology_terms_json TEXT NOT NULL DEFAULT '[]',
    preserved_terms_json TEXT NOT NULL DEFAULT '[]',
    translation_metrics_json TEXT NOT NULL DEFAULT '{}',
    verification_state TEXT NOT NULL DEFAULT 'unreviewed_heuristic',
    is_selected INTEGER NOT NULL DEFAULT 1,
    note_status TEXT NOT NULL DEFAULT 'active',
    user_edited_en INTEGER NOT NULL DEFAULT 0,
    user_edited_hi INTEGER NOT NULL DEFAULT 0,
    user_edited_ur INTEGER NOT NULL DEFAULT 0,
    translation_stale_hi INTEGER NOT NULL DEFAULT 0,
    translation_stale_ur INTEGER NOT NULL DEFAULT 0,
    risk_flags_json TEXT NOT NULL DEFAULT '[]',
    error_provenance TEXT NOT NULL DEFAULT 'None_Flagged',
    pipeline_model_info TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL,
    FOREIGN KEY (lecture_id) REFERENCES lectures(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS note_revisions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    note_id INTEGER NOT NULL,
    stage TEXT NOT NULL,
    previous_value TEXT NOT NULL,
    new_value TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (note_id) REFERENCES lecture_notes(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS lecture_diagrams (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    lecture_id INTEGER NOT NULL,
    attached_note_id INTEGER,
    title TEXT NOT NULL DEFAULT 'Untitled Diagram',
    diagram_type TEXT NOT NULL DEFAULT 'concept_map',
    placement_mode TEXT NOT NULL DEFAULT 'standalone',
    suggestion_status TEXT NOT NULL DEFAULT 'accepted',
    sort_order INTEGER NOT NULL DEFAULT 0,
    is_selected INTEGER NOT NULL DEFAULT 1,
    timestamp_sec REAL,
    timestamp_label TEXT NOT NULL DEFAULT '',
    width INTEGER NOT NULL DEFAULT 920,
    height INTEGER NOT NULL DEFAULT 480,
    objects_json TEXT NOT NULL DEFAULT '[]',
    svg_snapshot TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (lecture_id) REFERENCES lectures(id) ON DELETE CASCADE,
    FOREIGN KEY (attached_note_id) REFERENCES lecture_notes(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS app_settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_jobs_lecture ON processing_jobs(lecture_id);
CREATE INDEX IF NOT EXISTS idx_segments_lecture ON transcript_segments(lecture_id, chunk_index, segment_index);
CREATE INDEX IF NOT EXISTS idx_notes_lecture ON lecture_notes(lecture_id, note_status, sort_order, chunk_index);
CREATE INDEX IF NOT EXISTS idx_diagrams_lecture ON lecture_diagrams(lecture_id, sort_order, id);
CREATE INDEX IF NOT EXISTS idx_user_creds_user ON user_llm_credentials(user_id, provider);
