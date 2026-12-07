"""Mide el consumo del contenedor y el estado de cada componente, y lo guarda en PostgreSQL.

Se ejecuta junto al agente dentro del contenedor: python -m scripts.monitor
"""
import os
import sqlite3
import time
import urllib.error
import urllib.request
from pathlib import Path

from agent import planner
from agent.observability import enviar, fila
from config import settings

INTERVALO = int(os.getenv("MONITOR_INTERVALO", "15"))
# La clave de cada proveedor se revisa con menos frecuencia: es una consulta a internet.
INTERVALO_PROVEEDORES = 300
CGROUP = Path("/sys/fs/cgroup")
URL_APP = "http://127.0.0.1:8501/_stcore/health"


class Recursos:
    """Lee el consumo del contenedor desde cgroup v2, igual que docker stats."""

    def __init__(self, raiz: Path = CGROUP):
        self.raiz = raiz
        self.anterior = self._cpu_segundos(), time.monotonic()

    def _campo(self, archivo: str, nombre: str) -> int:
        for linea in (self.raiz / archivo).read_text().splitlines():
            clave, valor = linea.split()
            if clave == nombre:
                return int(valor)
        return 0

    def _cpu_segundos(self) -> float:
        return self._campo("cpu.stat", "usage_usec") / 1_000_000

    def medir(self) -> dict:
        """CPU sobre todos los núcleos disponibles y memoria sobre el límite del contenedor."""
        cpu, ahora = self._cpu_segundos(), time.monotonic()
        uso = (cpu - self.anterior[0]) / max(ahora - self.anterior[1], 0.001) / (os.cpu_count() or 1)
        self.anterior = cpu, ahora
        # El caché de archivos se puede liberar: no es memoria que el agente necesite.
        memoria = int((self.raiz / "memory.current").read_text()) - self._campo("memory.stat", "inactive_file")
        limite = (self.raiz / "memory.max").read_text().strip()
        if limite == "max":
            limite = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
        return {"cpu_pct": round(max(uso, 0) * 100, 2), "memory_mb": round(memoria / 2**20, 1),
                "memory_pct": round(memoria / int(limite) * 100, 2)}


def _revisar(componente: str, prueba) -> dict:
    """Ejecuta la prueba y la convierte en una fila. La prueba devuelve (estado, detalle)."""
    inicio = time.perf_counter()
    try:
        estado, detalle = prueba()
    except urllib.error.HTTPError as error:
        estado, detalle = "error", f"HTTP {error.code}"
    except Exception as error:
        estado, detalle = "error", type(error).__name__
    return fila("health_checks", component=componente, status=estado, detail=detalle[:200],
                latency_ms=round((time.perf_counter() - inicio) * 1000, 2))


def _abrir(url: str, cabeceras: dict | None = None, espera: int = 5) -> None:
    with urllib.request.urlopen(urllib.request.Request(url, headers=cabeceras or {}), timeout=espera) as r:
        r.read(1)


def probar_app() -> tuple[str, str]:
    _abrir(URL_APP)
    return "ok", ""


def probar_reglas() -> tuple[str, str]:
    """Las reglas deciden bien un caso conocido y la base del inventario responde."""
    estado = planner.construir_estado("tienda", 0, 0, 100, 1.0, 9, True)
    accion = planner.decidir_accion(estado)
    if (accion.tipo, accion.cantidad) != ("reponer", 9):
        return "error", "Una regla devolvió un resultado inesperado"
    conn = sqlite3.connect(f"file:{settings.DB_PATH}?mode=ro", uri=True, timeout=5)
    try:
        productos = conn.execute("SELECT COUNT(*) FROM stock").fetchone()[0]
    finally:
        conn.close()
    return ("ok", f"{productos} productos") if productos else ("error", "Inventario vacío")


def probar_proveedor(proveedor: str) -> tuple[str, str]:
    """Lista los modelos del proveedor: comprueba la clave sin gastar tokens ni enviar datos."""
    if not settings.clave_configurada(proveedor):
        return "sin_clave", "Falta la clave en .env"
    if proveedor == "claude":
        _abrir("https://api.anthropic.com/v1/models",
               {"x-api-key": settings.ANTHROPIC_API_KEY, "anthropic-version": "2023-06-01"}, 15)
    else:
        _abrir("https://generativelanguage.googleapis.com/v1beta/models",
               {"x-goog-api-key": settings.GOOGLE_API_KEY}, 15)
    return "ok", "Clave aceptada"


def main() -> None:
    recursos = Recursos()
    proxima_revision = 0.0
    while True:
        time.sleep(INTERVALO)
        filas = []
        try:
            filas.append(fila("resource_samples", **recursos.medir()))
        except (OSError, ValueError) as error:
            print(f"[MONITOR] No se pudo medir el contenedor: {error}", flush=True)
        filas += [_revisar("Aplicación", probar_app), _revisar("Motor de reglas", probar_reglas)]
        if time.monotonic() >= proxima_revision:
            filas += [_revisar("Gemini", lambda: probar_proveedor("gemini")),
                      _revisar("Claude", lambda: probar_proveedor("claude"))]
            proxima_revision = time.monotonic() + INTERVALO_PROVEEDORES
        inicio = time.perf_counter()
        guardado = enviar(filas)
        # Si PostgreSQL está caído, el registro queda en la cola y llega con su hora original.
        enviar([fila("health_checks", component="PostgreSQL", status="ok" if guardado else "error",
                     latency_ms=round((time.perf_counter() - inicio) * 1000, 2),
                     detail="" if guardado else "No respondió; los eventos quedaron en la cola")])


if __name__ == "__main__":
    main()
