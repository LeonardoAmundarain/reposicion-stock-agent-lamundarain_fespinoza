#!/bin/sh
set -eu
export GRAFANA_DB_PASSWORD="$(cat /run/secrets/grafana_db_password)"
exec /run.sh
