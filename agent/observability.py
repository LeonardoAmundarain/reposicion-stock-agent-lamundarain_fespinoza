"""Trazabilidad con PostgreSQL y cola SQLite local ante fallas de red."""
import json
import os
import sqlite3
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path


def _secret(name: str) -> str | None:
    path = os.getenv(f"{name}_FILE")
    if path and Path(path).is_file():
        return Path(path).read_text(encoding="utf-8").strip()
    return os.getenv(name)


# Columnas de cada tabla, además de event_id y occurred_at que llevan todas.
TABLAS = {
    "agent_steps": ("correlation_id", "position", "step", "duration_ms"),
    "resource_samples": ("cpu_pct", "memory_mb", "memory_pct"),
    "health_checks": ("component", "status", "latency_ms", "detail"),
    "evaluation_results": ("run_id", "kind", "motor", "scenario", "case_name", "hits", "total", "expected", "actual"),
    "audit_log": ("correlation_id", "action", "result", "detail"),
}
MAX_COLA = 20000


def _queue_path() -> Path:
    return Path(os.getenv("OBSERVABILITY_QUEUE_PATH", "/tmp/stock-agent-observability.db"))


def _safe(value) -> str:
    """Guarda metadatos técnicos acotados, nunca conversaciones ni claves."""
    if isinstance(value, dict):
        allowed = {"local", "accion", "ok", "motor", "status",
                   "fallos_llm", "tokens_entrada", "tokens_salida",
                   "origen", "escenario", "run_id", "cpu_ms", "error_tipo"}
        value = {key: item for key, item in value.items() if key in allowed}
    return json.dumps(value, ensure_ascii=False, default=str)[:2000]


def _enqueue(event: dict) -> None:
    path = _queue_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    if "metadata" in event:
        event = {**event, "metadata": json.loads(_safe(event["metadata"]))}
    with sqlite3.connect(path, timeout=10) as conn:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS queue (id INTEGER PRIMARY KEY, payload TEXT NOT NULL, created_at TEXT DEFAULT CURRENT_TIMESTAMP)"
        )
        conn.execute("INSERT INTO queue(payload) VALUES (?)", (json.dumps(event, ensure_ascii=False),))
        conn.execute("DELETE FROM queue WHERE id <= (SELECT MAX(id) FROM queue) - ?", (MAX_COLA,))


def _connect():
    import psycopg

    host = os.getenv("OBSERVABILITY_DB_HOST")
    if not host:
        return None
    return psycopg.connect(
        host=host,
        port=int(os.getenv("OBSERVABILITY_DB_PORT", "5432")),
        dbname=os.getenv("OBSERVABILITY_DB_NAME", "stock_agent"),
        user=os.getenv("OBSERVABILITY_DB_USER", "stock_agent"),
        password=_secret("OBSERVABILITY_DB_PASSWORD"),
        connect_timeout=2,
    )


def _insert(conn, event: dict) -> None:
    tabla = event.get("tabla", "agent_events")
    if tabla != "agent_events":
        columnas = ("event_id", "occurred_at", *TABLAS[tabla])
        valores = [json.dumps(event[c], ensure_ascii=False) if isinstance(event[c], dict) else event[c]
                   for c in columnas]
        conn.execute(
            f"INSERT INTO {tabla} ({', '.join(columnas)}) "
            f"VALUES ({', '.join(['%s'] * len(columnas))}) ON CONFLICT DO NOTHING",
            valores,
        )
        return
    conn.execute(
        "INSERT INTO agent_events (occurred_at, correlation_id, operation, status, duration_ms, metadata) "
        "VALUES (COALESCE(%s::timestamptz, now()), %s, %s, %s, %s, %s::jsonb) ON CONFLICT DO NOTHING",
        # Los eventos en cola de una versión anterior no traen la hora.
        (event.get("occurred_at"), event["correlation_id"], event["operation"], event["status"],
         event["duration_ms"], _safe(event["metadata"])),
    )


def flush_queue(conn=None) -> int:
    path = _queue_path()
    if not path.exists():
        return 0
    own_connection = conn is None
    conn = conn or _connect()
    if conn is None:
        return 0
    sent = 0
    try:
        with sqlite3.connect(path, timeout=10) as queue:
            queue.execute(
                "CREATE TABLE IF NOT EXISTS queue (id INTEGER PRIMARY KEY, payload TEXT NOT NULL, created_at TEXT DEFAULT CURRENT_TIMESTAMP)"
            )
            queue.execute(
                "CREATE TABLE IF NOT EXISTS dead_letter (id INTEGER PRIMARY KEY, payload TEXT NOT NULL, error TEXT NOT NULL, created_at TEXT DEFAULT CURRENT_TIMESTAMP)"
            )
            rows = queue.execute("SELECT id, payload FROM queue ORDER BY id LIMIT 200").fetchall()
            for row_id, payload in rows:
                try:
                    _insert(conn, json.loads(payload))
                except (KeyError, TypeError, ValueError) as error:
                    queue.execute(
                        "INSERT INTO dead_letter(payload, error) VALUES (?, ?)",
                        (payload, str(error)[:500]),
                    )
                else:
                    sent += 1
                queue.execute("DELETE FROM queue WHERE id = ?", (row_id,))
            conn.commit()  # La cola se confirma al salir del bloque, después del destino.
        return sent
    finally:
        if own_connection:
            conn.close()


def fila(tabla: str, **columnas) -> dict:
    """Prepara una fila para una de las TABLAS."""
    return {"tabla": tabla, "event_id": str(uuid.uuid4()),
            "occurred_at": datetime.now(timezone.utc).isoformat(), **columnas}


def enviar(eventos: list[dict]) -> bool:
    """Guarda los eventos en PostgreSQL; si no responde, los deja en la cola local.

    Devuelve False si quedaron en la cola.
    """
    conn = None
    try:
        conn = _connect()
        if conn is None:
            return True
        flush_queue(conn)
        for evento in eventos:
            _insert(conn, evento)
        conn.commit()
        return True
    except Exception:
        for evento in eventos:
            _enqueue(evento)
        return False
    finally:
        if conn is not None:
            conn.close()


def record_event(operation: str, status: str, duration_ms: int, metadata=None,
                 pasos: list[dict] | None = None, auditoria: dict | None = None) -> str:
    """Registra una operación del agente con sus pasos y, si cambió algo, su auditoría."""
    event = {
        # Hora en que ocurrió, no en la que llega a PostgreSQL: puede esperar en la cola.
        "occurred_at": datetime.now(timezone.utc).isoformat(),
        "correlation_id": str(uuid.uuid4()),
        "operation": str(operation)[:100],
        "status": str(status)[:32],
        "duration_ms": max(0, int(duration_ms)),
        "metadata": metadata or {},
    }
    correlacion = event["correlation_id"]
    eventos = [event]
    for posicion, paso in enumerate(pasos or [], start=1):
        eventos.append(fila("agent_steps", correlation_id=correlacion, position=posicion,
                            step=str(paso["paso"])[:100], duration_ms=paso["ms"]))
    if auditoria:
        eventos.append(fila("audit_log", correlation_id=correlacion, action=event["operation"], **auditoria))
    enviar(eventos)
    return correlacion


def _auditar(operacion: str, salida: dict) -> dict | None:
    """Resume qué quedó registrado o qué se rechazó. Una consulta no genera auditoría."""
    detalle = {c: salida[c] for c in ("local", "ciclo", "tipo", "codigo", "cantidad", "decision",
                                      "aprobado", "compra", "compras", "error")
               if salida.get(c) is not None}
    if salida.get("ok") is False and operacion != "conversar":
        return {"result": "rechazado", "detail": detalle}
    if salida.get("motor") == "validación":
        return {"result": "rechazado", "detail": {"error": "mensaje fuera de los límites"}}
    if operacion == "conversar":
        escrituras = [p["herramienta"] for p in salida.get("pasos", [])
                      if p["herramienta"] in ("planificar_local", "planificar_reposicion", "evaluar_pedido_tienda")]
        return {"result": "registrado", "detail": {"herramientas": escrituras}} if escrituras else None
    if salida.get("decision") == "rechazada":
        return {"result": "rechazado", "detail": detalle}
    if salida.get("ciclo") or salida.get("decision") or operacion == "confirmar_recepcion":
        return {"result": "registrado", "detail": detalle}
    return None


class trace:
    """Contexto pequeño para registrar duración, estado y correlación."""

    def __init__(self, operation: str, metadata=None):
        self.operation = operation
        # "uso" es una persona en la aplicación; "evaluacion", el script de pruebas.
        self.metadata = {"origen": "uso", **(metadata or {})}
        self.contexto = dict(metadata or {})
        self.fallo = False
        self.pasos: list[dict] = []
        self.auditoria: dict | None = None

    def resultado(self, salida: dict) -> dict:
        """Anota lo que devolvió la operación. El agente informa sus fallas sin lanzar excepciones."""
        self.fallo = salida.get("ok") is False
        for clave in ("ok", "accion", "motor", "fallos_llm", "tokens_entrada", "tokens_salida", "error_tipo"):
            if salida.get(clave) is not None:
                self.metadata[clave] = salida[clave]
        if self.fallo:
            self.metadata.setdefault("error_tipo", "SolicitudRechazada")
        self.pasos = [p for p in salida.get("traza", []) if "ms" in p]
        self.auditoria = _auditar(self.operation, {**self.contexto, **salida})
        return salida

    def __enter__(self):
        self.started = time.perf_counter()
        self.cpu = time.process_time()
        return self

    def __exit__(self, exc_type, exc, tb):
        status = "error" if exc or self.fallo else "ok"
        if exc_type:
            self.metadata["error_tipo"] = exc_type.__name__
        self.metadata["cpu_ms"] = int((time.process_time() - self.cpu) * 1000)
        self.correlation_id = record_event(
            self.operation,
            status,
            int((time.perf_counter() - self.started) * 1000),
            self.metadata,
            self.pasos,
            self.auditoria,
        )
        return False
