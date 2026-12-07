#!/bin/sh
set -eu

mkdir -p /app/runtime/sqlite /app/runtime/chroma /app/runtime/queue

# Mide recursos y disponibilidad desde el inicio: el arranque también cuenta como tiempo sin servicio.
python -m scripts.monitor &

DB_PATH="${DB_PATH:-/app/runtime/sqlite/agente_simulado.db}"
if [ ! -s "$DB_PATH" ]; then
  echo "Inicializando SQLite simulado por primera vez"
  python -m scripts.seed_data
fi

# Revisa el contenido y no solo la carpeta: un índice a medias también se repara.
python -m scripts.index_politicas --si-falta || echo "AVISO: índice semántico no disponible; el modo de reglas seguirá activo"

exec "$@"
