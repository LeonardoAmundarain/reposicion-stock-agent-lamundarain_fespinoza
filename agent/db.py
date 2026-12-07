"""Conexión a SQLite usada por las tools y la memoria."""
import functools
import sqlite3
import threading

from config import settings

_candado = threading.RLock()


def exclusivo(funcion):
    """Ejecuta de a una las operaciones que leen el stock y después registran pedidos.

    Streamlit atiende cada sesión en un hilo del mismo proceso. Sin esto, dos personas
    que planifican a la vez parten del mismo stock y registran el pedido dos veces.
    """
    @functools.wraps(funcion)
    def envuelta(*args, **kwargs):
        with _candado:
            return funcion(*args, **kwargs)
    return envuelta


def conectar() -> sqlite3.Connection:
    """Abre la base de datos; las filas se pueden leer por nombre de columna."""
    settings.DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(settings.DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA busy_timeout = 10000")
    return conn
