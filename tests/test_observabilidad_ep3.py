"""Pruebas de las métricas: trazas por paso, auditoría, monitor y evaluación."""
import json
import re
from datetime import date

import pytest

from agent import observability
from agent.core import confirmar_recepcion, conversar, evaluar_solicitud_tienda, planificar_local
from agent.memory.short_term import crear_memoria_corto_plazo
from config import settings
from scripts import evaluar_agente, monitor
from tests.conftest import FECHA


@pytest.fixture
def enviados(monkeypatch, tmp_path):
    """Guarda lo que se enviaría a PostgreSQL."""
    monkeypatch.setenv("OBSERVABILITY_QUEUE_PATH", str(tmp_path / "cola.db"))
    filas: list[dict] = []
    monkeypatch.setattr(observability, "enviar", lambda eventos: filas.extend(eventos) or True)
    return filas


def _de(filas: list[dict], tabla: str) -> list[dict]:
    return [f for f in filas if f.get("tabla", "agent_events") == tabla]


def test_cada_paso_del_plan_queda_con_su_duracion(enviados):
    with observability.trace("planificar_local", {"local": 15}) as evento:
        evento.resultado(planificar_local(15, FECHA))
    operacion, = _de(enviados, "agent_events")
    pasos = _de(enviados, "agent_steps")
    assert [p["position"] for p in pasos] == list(range(1, len(pasos) + 1))
    assert {"proyectar_demanda", "buscar_politicas", "registrar_reposiciones"} <= {p["step"] for p in pasos}
    assert {p["correlation_id"] for p in pasos} == {operacion["correlation_id"]}
    # Los pasos explican el tiempo total: no queda una parte importante sin medir.
    assert sum(p["duration_ms"] for p in pasos) <= operacion["duration_ms"] + 5
    assert sum(p["duration_ms"] for p in pasos) >= operacion["duration_ms"] * 0.8 - 10


def test_la_auditoria_distingue_lo_registrado_de_lo_rechazado(enviados):
    for salida in (evaluar_solicitud_tienda(15, "QUIEBRE15", 50, FECHA),
                   evaluar_solicitud_tienda(14, "CUBIERTO14", 5, FECHA),
                   evaluar_solicitud_tienda(15, "X'; DROP TABLE stock;--", 1, FECHA)):
        with observability.trace("evaluar_solicitud_tienda", {"local": 15, "codigo": "X"}) as evento:
            evento.resultado(salida)
    with observability.trace("confirmar_recepcion") as evento:
        evento.resultado(confirmar_recepcion(99999, FECHA))
    assert [a["result"] for a in _de(enviados, "audit_log")] == ["registrado", "rechazado", "rechazado", "rechazado"]
    assert _de(enviados, "audit_log")[0]["detail"]["aprobado"] == 9


def test_la_observabilidad_no_guarda_lo_que_escribe_el_usuario(enviados):
    for mensaje in ("mi rut es 11.111.111-1, planifica el local 15", "planifica el local 15 para Juana", "x" * 5000):
        with observability.trace("conversar") as evento:
            evento.resultado(conversar(mensaje, crear_memoria_corto_plazo(), FECHA))
    texto = json.dumps(enviados, ensure_ascii=False)
    assert "11.111.111-1" not in texto and "Juana" not in texto and "xxxx" not in texto


def test_una_consulta_no_genera_auditoria(enviados):
    with observability.trace("conversar") as evento:
        evento.resultado(conversar("¿cuánto stock hay de QUIEBRE15?", crear_memoria_corto_plazo(), FECHA))
    assert _de(enviados, "audit_log") == []


def test_todas_las_tablas_pasan_por_la_cola_si_postgres_esta_caido(monkeypatch, tmp_path):
    monkeypatch.setenv("OBSERVABILITY_QUEUE_PATH", str(tmp_path / "cola.db"))

    def caido():
        raise OSError("postgres caído")

    monkeypatch.setattr(observability, "_connect", caido)
    filas = [
        observability.fila("agent_steps", correlation_id="c", position=1, step="p", duration_ms=1.5),
        observability.fila("resource_samples", cpu_pct=1, memory_mb=2, memory_pct=3),
        observability.fila("health_checks", component="Gemini", status="ok", latency_ms=1, detail=""),
        observability.fila("evaluation_results", run_id="r", kind="precision", motor="reglas", scenario="e", case_name="c",
                           hits=1, total=1, expected="", actual=""),
        observability.fila("audit_log", correlation_id="c", action="a", result="registrado", detail={"local": 15}),
    ]
    assert observability.enviar(filas) is False
    recibidos = []

    class Destino:
        def execute(self, sql, parametros):
            assert sql.count("%s") == len(parametros)
            recibidos.append(sql.split()[2])

        def commit(self):
            pass

    assert observability.flush_queue(Destino()) == len(filas)
    assert recibidos == list(observability.TABLAS)


def test_las_columnas_coinciden_con_el_esquema_de_postgres():
    esquema = (settings.BASE_DIR / "docker/postgres/init.sh").read_text(encoding="utf-8")
    for tabla, columnas in observability.TABLAS.items():
        cuerpo = re.search(rf"CREATE TABLE IF NOT EXISTS {tabla} \((.*?)\n\);", esquema, re.S).group(1)
        definidas = re.findall(r"^  (\w+) ", cuerpo, re.M)
        assert definidas == ["event_id", "occurred_at", *columnas]


def test_el_monitor_lee_el_consumo_del_contenedor(tmp_path, monkeypatch):
    (tmp_path / "cpu.stat").write_text("usage_usec 1000000\nuser_usec 1\n")
    (tmp_path / "memory.current").write_text(str(700 * 2**20))
    (tmp_path / "memory.max").write_text(str(1000 * 2**20))
    (tmp_path / "memory.stat").write_text(f"anon 5\ninactive_file {200 * 2**20}\n")
    reloj = iter([100.0, 110.0])
    monkeypatch.setattr(monitor.time, "monotonic", lambda: next(reloj))
    monkeypatch.setattr(monitor.os, "cpu_count", lambda: 4)
    recursos = monitor.Recursos(tmp_path)
    (tmp_path / "cpu.stat").write_text("usage_usec 21000000\nuser_usec 1\n")
    # 20 segundos de CPU en 10 segundos son 2 de 4 núcleos; 700 - 200 MB son 500 de 1000.
    assert recursos.medir() == {"cpu_pct": 50.0, "memory_mb": 500.0, "memory_pct": 50.0}


def test_el_monitor_informa_el_estado_sin_mostrar_claves(monkeypatch):
    monkeypatch.setattr(settings, "GOOGLE_API_KEY", None)
    assert monitor._revisar("Gemini", lambda: monitor.probar_proveedor("gemini"))["status"] == "sin_clave"

    def rechaza(url, cabeceras=None, espera=5):
        raise RuntimeError(f"falló con {cabeceras}")

    monkeypatch.setattr(settings, "GOOGLE_API_KEY", "clave-secreta")
    monkeypatch.setattr(monitor, "_abrir", rechaza)
    fila = monitor._revisar("Gemini", lambda: monitor.probar_proveedor("gemini"))
    assert (fila["status"], fila["detail"]) == ("error", "RuntimeError")
    assert monitor.probar_reglas()[0] == "ok"


def _evaluacion(entorno, tmp_path):
    prueba = evaluar_agente.Evaluacion(tmp_path, "reglas")
    prueba.base = entorno["plantilla"]
    return prueba


def test_el_calculo_aparte_coincide_con_el_agente(entorno, tmp_path, monkeypatch, enviados):
    monkeypatch.setattr(evaluar_agente, "SEMILLAS", (1,))
    prueba = _evaluacion(entorno, tmp_path)
    prueba.datos_alterados()
    assert all(r["hits"] == r["total"] > 50 for r in prueba.resultados)


def test_la_precision_baja_si_una_regla_se_rompe(entorno, tmp_path, monkeypatch, enviados):
    """La evaluación no usa el código que mide: un error en las reglas tiene que notarse."""
    monkeypatch.setattr(evaluar_agente, "SEMILLAS", (1,))
    monkeypatch.setattr(settings, "DIAS_COBERTURA_TIENDA", 5)
    prueba = _evaluacion(entorno, tmp_path)
    prueba.datos_alterados()
    prueba.decisiones()
    resumen = evaluar_agente.resumir([*prueba.resultados, {"kind": "consistencia", "scenario": "x", "hits": 1,
                                                           "total": 1, "case_name": "", "expected": "", "actual": ""}])
    assert resumen["precision"]["porcentaje"] < 95
    assert resumen["fallos"]


def test_calculo_aparte_de_un_producto_conocido():
    esperado = evaluar_agente.calcular_aparte(15, date(2026, 11, 20))
    assert (esperado["QUIEBRE15"], esperado["LENTO15"], esperado["ESCASO"]) == (14, 5, 6)


def test_el_resumen_promedia_escenarios_y_no_casos():
    base = {"case_name": "c", "expected": "", "actual": ""}
    filas = [{**base, "kind": "precision", "scenario": "grande", "hits": 1000, "total": 1000},
             {**base, "kind": "precision", "scenario": "chico", "hits": 1, "total": 2},
             {**base, "kind": "consistencia", "scenario": "x", "hits": 1, "total": 1}]
    assert evaluar_agente.resumir(filas)["precision"]["porcentaje"] == 75.0


def test_si_la_ia_no_contesta_no_se_cuenta_el_respaldo(entorno, tmp_path, monkeypatch, enviados):
    """Sin esto, la evaluación de Gemini mediría las reglas cuando se acaba la cuota."""
    monkeypatch.setattr(settings, "GOOGLE_API_KEY", "clave")
    monkeypatch.setattr(settings, "MAX_INTENTOS_GEMINI", 1)
    monkeypatch.setattr(evaluar_agente, "ESPERA_REINTENTO", 0)
    monkeypatch.setitem(evaluar_agente.PAUSA, "gemini", 0)

    def sin_cuota(*_):
        raise RuntimeError("429 RESOURCE_EXHAUSTED")

    monkeypatch.setattr("agent.core.crear_agente", sin_cuota)
    prueba = evaluar_agente.Evaluacion(tmp_path, "gemini")
    prueba.base = entorno["plantilla"]
    with pytest.raises(evaluar_agente.SinServicio):
        prueba.lenguaje()
    assert [r["kind"] for r in prueba.resultados] == ["sin_respuesta"] * evaluar_agente.MAX_SIN_RESPUESTA
    resumen = evaluar_agente.resumir(prueba.resultados)
    assert resumen["precision"]["porcentaje"] is None and len(resumen["sin_respuesta"]) == 3


def test_la_evaluacion_con_ia_acepta_varias_herramientas_y_revisa_la_cifra(entorno, tmp_path, monkeypatch, enviados):
    from langchain_core.messages import AIMessage
    from tests.test_agente import LLMFalso, _llamada

    monkeypatch.setattr(settings, "GOOGLE_API_KEY", "clave")
    monkeypatch.setitem(evaluar_agente.PAUSA, "gemini", 0)
    monkeypatch.setattr(evaluar_agente, "MENSAJES", [("¿cuánto stock hay de QUIEBRE15?", "consulta stock")] * 2)
    llm = LLMFalso(respuestas=[_llamada("buscar_politicas", {"texto": "stock"}), _llamada("consultar_stock", {"consulta": "QUIEBRE15"}),
                  AIMessage(content="Quedan 200 en la central."),
                  _llamada("consultar_stock", {"consulta": "QUIEBRE15"}), AIMessage(content="Quedan 350.")])
    monkeypatch.setattr("agent.core.crear_llm", lambda *_: llm)
    prueba = evaluar_agente.Evaluacion(tmp_path, "gemini")
    prueba.base = entorno["plantilla"]
    prueba.lenguaje()
    assert [r["hits"] for r in prueba.resultados] == [1, 0]
    assert "la cifra no es correcta" in prueba.resultados[1]["actual"]
    assert {r["motor"] for r in prueba.resultados} == {"gemini"}


def test_el_tablero_solo_usa_tablas_que_existen():
    tablero = json.loads((settings.BASE_DIR / "docker/grafana/provisioning/dashboards/json/stock-agent.json")
                         .read_text(encoding="utf-8"))
    titulos = {p["title"] for p in tablero["panels"]}
    assert {"Ejecuciones", "Precisión", "Consistencia", "Latencia P95", "Errores", "Disponibilidad",
            "Latencia del agente (ms)", "CPU del agente", "Memoria RAM", "Estado de los modelos de IA"} <= titulos
    conocidas = {"agent_events", *observability.TABLAS}
    for panel in tablero["panels"]:
        for consulta in panel.get("targets", []):
            assert set(re.findall(r"(?:FROM|JOIN) ([a-z_]+)\b(?! AS \()", consulta["rawSql"])) <= conocidas | {"now", "ultimas", "casos", "eventos"}
