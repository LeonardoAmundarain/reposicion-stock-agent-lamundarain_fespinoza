"""Run in the dedicated secrets directory supplied by the launcher."""
import secrets
from pathlib import Path

for name in ("postgres_password", "app_db_password", "grafana_db_password",
             "grafana_admin_password", "nginx_password"):
    try:
        with Path(name).open("x", encoding="ascii") as target:
            target.write(secrets.token_hex(32))
    except FileExistsError:
        if Path(name).stat().st_size == 0:
            raise RuntimeError(f"Archivo de clave vacio: {name}")
