-- Documentação das operações SQLite em server/app/.
-- Blocos independentes; valores de ? são fornecidos pelo Python. Não execute em sequência.

-- server/app/monitoring_store.py: save_fire_events / load_fire_events
DELETE FROM fire_events;
DELETE FROM fire_events_snapshot;
INSERT INTO fire_events_snapshot (id, updated_at, saved_at) VALUES (1, ?, ?);
INSERT INTO fire_events
    (event_id, fire_type, status, started_at, last_seen_at, area_km2,
     municipalities, states, last_focus_at, geometry)
VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'fire_events_snapshot';
SELECT updated_at FROM fire_events_snapshot WHERE id = 1;
SELECT * FROM fire_events ORDER BY event_id;

-- server/app/monitoring_store.py: save_region_weather / load_region_weather
INSERT INTO region_weather
    (region, location, observed_at, saved_at, temperature_c, humidity_pct,
     wind_kmh, uv_index, visibility_km)
VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
ON CONFLICT(region) DO UPDATE SET
    location = excluded.location,
    observed_at = excluded.observed_at,
    saved_at = excluded.saved_at,
    temperature_c = excluded.temperature_c,
    humidity_pct = excluded.humidity_pct,
    wind_kmh = excluded.wind_kmh,
    uv_index = excluded.uv_index,
    visibility_km = excluded.visibility_km
WHERE excluded.observed_at >= region_weather.observed_at;
SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'region_weather';
SELECT * FROM region_weather WHERE region = ?;

-- server/app/monitoring_store.py: save_summary / save_comparison
DELETE FROM monitoring_snapshot;
DELETE FROM monitoring_detections;
DELETE FROM monitoring_points;
INSERT INTO monitoring_snapshot
    (id, snapshot_id, updated_at, saved_at, last_24h, last_7d, by_region)
VALUES (1, ?, ?, ?, ?, ?, ?);
INSERT INTO monitoring_history
    (snapshot_id, updated_at, saved_at, last_24h, last_7d, by_region)
SELECT snapshot_id, updated_at, saved_at, last_24h, last_7d, by_region
FROM monitoring_snapshot WHERE id = 1;
INSERT INTO monitoring_detections
    (position, recorded_at, region, state, satellite, latitude, longitude)
VALUES (?, ?, ?, ?, ?, ?, ?);
INSERT INTO monitoring_points (source, position, recorded_at, latitude, longitude)
VALUES ('inpe', ?, ?, ?, ?);
UPDATE monitoring_snapshot
SET nasa_status = ?, nasa_matches = ?, nasa_examined = ?, nasa_error = ?
WHERE id = 1 AND snapshot_id = ?;
UPDATE monitoring_history
SET nasa_status = ?, nasa_matches = ?, cloud_synced_at = NULL
WHERE snapshot_id = ?;
DELETE FROM monitoring_points WHERE source = 'nasa';
INSERT INTO monitoring_points (source, position, recorded_at, latitude, longitude)
VALUES ('nasa', ?, ?, ?, ?);

-- server/app/monitoring_store.py: list_monitoring_history / mark_monitoring_synced / load_snapshot
SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'monitoring_history';
SELECT * FROM monitoring_history ORDER BY saved_at DESC LIMIT ?;
-- Variante com unsynced_only=True: o Python acrescenta esta condição.
SELECT * FROM monitoring_history
WHERE cloud_synced_at IS NULL AND nasa_status != 'pending'
ORDER BY saved_at DESC LIMIT ?;
UPDATE monitoring_history SET cloud_synced_at = ?
WHERE snapshot_id = ? AND nasa_status = ? AND nasa_matches IS ?
  AND nasa_status != 'pending' AND cloud_synced_at IS NULL;
SELECT * FROM monitoring_snapshot WHERE id = 1;
SELECT * FROM monitoring_detections ORDER BY position;
SELECT * FROM monitoring_points WHERE source = ? ORDER BY position;

-- server/app/alert_history.py: save_dispatch_results / list_dispatch_results
PRAGMA table_info(alert_dispatches);
INSERT INTO alert_dispatches
    (batch_id, sent_at, recipient_id, recipient_name, alert_type,
     danger_level, instruction, coordinates, accepted, receipt_id, cloud_uid)
VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
SELECT count(*) FROM alert_dispatches;
SELECT sent_at, recipient_id, recipient_name, alert_type, danger_level,
       instruction, coordinates, accepted, receipt_id, cloud_uid
FROM alert_dispatches ORDER BY id DESC LIMIT ? OFFSET ?;
-- Para bancos antigos, o Python substitui a coluna ausente por '' AS receipt_id
-- e/ou '' AS cloud_uid na consulta SELECT acima.

-- server/app/automatic_alerts.py: _reserve / dispatch_planned_alerts
BEGIN IMMEDIATE;
SELECT latitude, longitude FROM automatic_alert_attempts
WHERE device_id = ? AND created_at >= ?;
INSERT INTO automatic_alert_attempts
    (focus_key, device_id, created_at, latitude, longitude, status)
VALUES (?, ?, ?, ?, ?, 'reserved');
UPDATE automatic_alert_attempts SET status = ?, detail = ?
WHERE focus_key = ? AND device_id = ?;

-- server/app/incident_registry.py: register_event / list_incidents / review_incident
INSERT INTO reviewed_incidents
    (incident_id, source_event_id, source_updated_at, fire_type, states,
     municipalities, latitude, longitude, estimated_area_km2, status, created_at)
VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?);
SELECT * FROM reviewed_incidents WHERE incident_id = ?;
SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'reviewed_incidents';
SELECT * FROM reviewed_incidents ORDER BY created_at DESC LIMIT ?;
UPDATE reviewed_incidents
SET status = ?, reviewed_at = ?, reviewer = ?, review_note = ?, radius_km = ?
WHERE incident_id = ? AND status = 'pending';

-- server/app/recent_fire_data.py: save_recent_observations
DELETE FROM recent_fire_observations WHERE source = ?;
INSERT INTO recent_fire_observations
    (source, satellite, recorded_at, latitude, longitude, confidence, fetched_at)
VALUES (?, ?, ?, ?, ?, ?, ?);
