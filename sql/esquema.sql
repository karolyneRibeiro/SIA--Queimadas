-- Documentação do esquema SQLite atual. Fonte: server/app/monitoring_store.py.
-- O servidor cria as tabelas sob demanda. Este arquivo não é usado pela aplicação.

PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS monitoring_snapshot (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    snapshot_id TEXT NOT NULL UNIQUE,
    updated_at TEXT NOT NULL,
    saved_at TEXT NOT NULL,
    last_24h INTEGER NOT NULL,
    last_7d INTEGER NOT NULL,
    by_region TEXT NOT NULL,
    nasa_status TEXT NOT NULL DEFAULT 'pending',
    nasa_matches INTEGER,
    nasa_examined INTEGER,
    nasa_error TEXT
);

CREATE TABLE IF NOT EXISTS monitoring_detections (
    position INTEGER PRIMARY KEY,
    recorded_at TEXT NOT NULL,
    region TEXT NOT NULL,
    state TEXT NOT NULL,
    satellite TEXT NOT NULL,
    latitude REAL,
    longitude REAL
);

CREATE TABLE IF NOT EXISTS monitoring_points (
    source TEXT NOT NULL CHECK (source IN ('inpe', 'nasa')),
    position INTEGER NOT NULL,
    recorded_at TEXT NOT NULL,
    latitude REAL NOT NULL,
    longitude REAL NOT NULL,
    PRIMARY KEY (source, position)
);

CREATE TABLE IF NOT EXISTS monitoring_history (
    snapshot_id TEXT PRIMARY KEY,
    updated_at TEXT NOT NULL,
    saved_at TEXT NOT NULL,
    last_24h INTEGER NOT NULL,
    last_7d INTEGER NOT NULL,
    by_region TEXT NOT NULL,
    nasa_status TEXT NOT NULL DEFAULT 'pending',
    nasa_matches INTEGER,
    cloud_synced_at TEXT
);

CREATE TABLE IF NOT EXISTS region_weather (
    region TEXT PRIMARY KEY,
    location TEXT NOT NULL,
    observed_at TEXT NOT NULL,
    saved_at TEXT NOT NULL,
    temperature_c REAL NOT NULL,
    humidity_pct REAL NOT NULL,
    wind_kmh REAL NOT NULL,
    uv_index REAL NOT NULL,
    visibility_km REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS fire_events_snapshot (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    updated_at TEXT NOT NULL,
    saved_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS fire_events (
    event_id INTEGER PRIMARY KEY,
    fire_type TEXT NOT NULL,
    status TEXT NOT NULL,
    started_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL,
    area_km2 REAL,
    municipalities TEXT NOT NULL,
    states TEXT NOT NULL,
    last_focus_at TEXT,
    geometry BLOB
);

PRAGMA user_version = 2;

-- Fonte: server/app/alert_history.py. Banco local separado do monitoramento.
CREATE TABLE IF NOT EXISTS alert_dispatches (
    id INTEGER PRIMARY KEY,
    batch_id TEXT NOT NULL,
    sent_at TEXT NOT NULL,
    recipient_id TEXT NOT NULL,
    recipient_name TEXT NOT NULL,
    alert_type TEXT NOT NULL,
    danger_level TEXT NOT NULL,
    instruction TEXT NOT NULL,
    coordinates TEXT NOT NULL,
    accepted INTEGER NOT NULL,
    receipt_id TEXT NOT NULL DEFAULT '',
    cloud_uid TEXT NOT NULL DEFAULT ''
);

-- Em bancos antigos, o Python consulta PRAGMA table_info(alert_dispatches)
-- e executa somente o ALTER TABLE correspondente à coluna ausente:
-- ALTER TABLE alert_dispatches ADD COLUMN receipt_id TEXT NOT NULL DEFAULT '';
-- ALTER TABLE alert_dispatches ADD COLUMN cloud_uid TEXT NOT NULL DEFAULT '';

-- Fonte: server/app/automatic_alerts.py. Banco local de tentativas automáticas.
CREATE TABLE IF NOT EXISTS automatic_alert_attempts (
    focus_key TEXT NOT NULL,
    device_id TEXT NOT NULL,
    created_at TEXT NOT NULL,
    latitude REAL NOT NULL,
    longitude REAL NOT NULL,
    status TEXT NOT NULL,
    detail TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (focus_key, device_id)
);

-- Fonte: server/app/incident_registry.py. Banco local de ocorrências analisadas.
CREATE TABLE IF NOT EXISTS reviewed_incidents (
    incident_id TEXT PRIMARY KEY,
    source_event_id INTEGER NOT NULL UNIQUE,
    source_updated_at TEXT NOT NULL,
    fire_type TEXT NOT NULL,
    states TEXT NOT NULL,
    municipalities TEXT NOT NULL,
    latitude REAL NOT NULL,
    longitude REAL NOT NULL,
    estimated_area_km2 REAL,
    status TEXT NOT NULL CHECK (status IN ('pending', 'validated', 'rejected')),
    created_at TEXT NOT NULL,
    reviewed_at TEXT,
    reviewer TEXT NOT NULL DEFAULT '',
    review_note TEXT NOT NULL DEFAULT '',
    radius_km REAL
);

-- Fonte: server/app/recent_fire_data.py. Banco local de observações recentes.
CREATE TABLE IF NOT EXISTS recent_fire_observations (
    source TEXT NOT NULL,
    satellite TEXT NOT NULL,
    recorded_at TEXT NOT NULL,
    latitude REAL NOT NULL,
    longitude REAL NOT NULL,
    confidence TEXT NOT NULL,
    fetched_at TEXT NOT NULL,
    PRIMARY KEY (source, satellite, recorded_at, latitude, longitude)
);
