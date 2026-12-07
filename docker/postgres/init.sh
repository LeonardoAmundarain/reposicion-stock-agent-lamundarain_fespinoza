#!/bin/sh
set -eu
GRAFANA_PASSWORD="$(cat /run/secrets/grafana_db_password)"
APP_PASSWORD="$(cat /run/secrets/app_db_password)"
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
  --set=grafana_password="$GRAFANA_PASSWORD" --set=app_password="$APP_PASSWORD" <<'SQL'
CREATE TABLE IF NOT EXISTS agent_events (
  id BIGSERIAL PRIMARY KEY,
  occurred_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  correlation_id UUID NOT NULL,
  operation VARCHAR(100) NOT NULL,
  status VARCHAR(32) NOT NULL CHECK (status IN ('ok', 'error')),
  duration_ms INTEGER NOT NULL CHECK (duration_ms >= 0),
  metadata JSONB NOT NULL DEFAULT '{}'::jsonb
);
CREATE INDEX IF NOT EXISTS agent_events_time_idx ON agent_events (occurred_at DESC);
CREATE UNIQUE INDEX IF NOT EXISTS agent_events_correlation_uq ON agent_events (correlation_id);
CREATE INDEX IF NOT EXISTS agent_events_operation_idx ON agent_events (operation, occurred_at DESC);
-- Duración de cada paso del plan: muestra dónde está el cuello de botella.
CREATE TABLE IF NOT EXISTS agent_steps (
  event_id UUID PRIMARY KEY,
  occurred_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  correlation_id UUID NOT NULL,
  position INTEGER NOT NULL,
  step VARCHAR(100) NOT NULL,
  duration_ms DOUBLE PRECISION NOT NULL CHECK (duration_ms >= 0)
);
CREATE INDEX IF NOT EXISTS agent_steps_time_idx ON agent_steps (occurred_at DESC);
CREATE INDEX IF NOT EXISTS agent_steps_correlation_idx ON agent_steps (correlation_id);
-- Consumo del contenedor del agente.
CREATE TABLE IF NOT EXISTS resource_samples (
  event_id UUID PRIMARY KEY,
  occurred_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  cpu_pct DOUBLE PRECISION NOT NULL,
  memory_mb DOUBLE PRECISION NOT NULL,
  memory_pct DOUBLE PRECISION NOT NULL
);
CREATE INDEX IF NOT EXISTS resource_samples_time_idx ON resource_samples (occurred_at DESC);
-- Estado de la aplicación, los proveedores de IA, las reglas y PostgreSQL.
CREATE TABLE IF NOT EXISTS health_checks (
  event_id UUID PRIMARY KEY,
  occurred_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  component VARCHAR(40) NOT NULL,
  status VARCHAR(16) NOT NULL CHECK (status IN ('ok', 'error', 'sin_clave')),
  latency_ms DOUBLE PRECISION NOT NULL,
  detail VARCHAR(200) NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS health_checks_time_idx ON health_checks (component, occurred_at DESC);
-- Resultados de scripts/evaluar_agente.py.
CREATE TABLE IF NOT EXISTS evaluation_results (
  event_id UUID PRIMARY KEY,
  occurred_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  run_id UUID NOT NULL,
  -- 'sin_respuesta': la IA no contestó; no cuenta como acierto ni como error.
  kind VARCHAR(16) NOT NULL CHECK (kind IN ('precision', 'consistencia', 'sin_respuesta')),
  motor VARCHAR(20) NOT NULL DEFAULT 'reglas',
  scenario VARCHAR(60) NOT NULL,
  case_name VARCHAR(200) NOT NULL,
  hits INTEGER NOT NULL,
  total INTEGER NOT NULL CHECK (total > 0),
  expected VARCHAR(300) NOT NULL DEFAULT '',
  actual VARCHAR(300) NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS evaluation_results_run_idx ON evaluation_results (occurred_at DESC, run_id);
-- Qué se registró o se rechazó. Nunca guarda el texto de las conversaciones.
CREATE TABLE IF NOT EXISTS audit_log (
  event_id UUID PRIMARY KEY,
  occurred_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  correlation_id UUID NOT NULL,
  action VARCHAR(100) NOT NULL,
  result VARCHAR(16) NOT NULL CHECK (result IN ('registrado', 'rechazado')),
  detail JSONB NOT NULL DEFAULT '{}'::jsonb
);
CREATE INDEX IF NOT EXISTS audit_log_time_idx ON audit_log (occurred_at DESC);
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'stock_app') THEN
    CREATE ROLE stock_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'grafana_reader') THEN
    CREATE ROLE grafana_reader LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION;
  END IF;
END $$;
SELECT format('ALTER ROLE stock_app PASSWORD %L', :'app_password') \gexec
SELECT format('ALTER ROLE grafana_reader PASSWORD %L', :'grafana_password') \gexec
REVOKE ALL ON SCHEMA public FROM PUBLIC;
GRANT CONNECT ON DATABASE stock_agent TO stock_app;
GRANT USAGE ON SCHEMA public TO stock_app;
GRANT INSERT ON agent_events, agent_steps, resource_samples, health_checks, evaluation_results, audit_log TO stock_app;
GRANT USAGE, SELECT ON SEQUENCE agent_events_id_seq TO stock_app;
GRANT USAGE ON SCHEMA public TO grafana_reader;
GRANT SELECT ON agent_events, agent_steps, resource_samples, health_checks, evaluation_results, audit_log TO grafana_reader;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO grafana_reader;
SQL
