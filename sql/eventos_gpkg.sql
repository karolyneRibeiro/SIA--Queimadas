-- Fonte: server/app/fire_events.py, função parse_active_events.
-- Consultas feitas no GeoPackage SQLite baixado do INPE, não nos bancos locais.
-- A tabela eventos_ativos é fornecida pelo arquivo externo.

PRAGMA table_info(eventos_ativos);

SELECT id_evento, tipo_fogo, status_nome, data_min, data_max,
       area_ha, municipios, estados, ultimo_foco, geom
FROM eventos_ativos ORDER BY id_evento;
