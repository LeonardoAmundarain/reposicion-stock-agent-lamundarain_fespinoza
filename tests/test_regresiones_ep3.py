"""Una prueba por cada fallo encontrado en la revisión del EP3."""
import json
import re
import sqlite3
import threading

import pytest
from langchain_core.messages import AIMessage

from agent import observability
from agent.core import confirmar_recepcion, conversar, evaluar_solicitud_tienda, planificar_local
from agent.db import conectar
from agent.intencion import PREGUNTA_LOCAL, es_orden_de_planificar
from agent.memory import semantic
from agent.memory.short_term import crear_memoria_corto_plazo
from config import settings
from scripts.index_politicas import asegurar_indice, documentos_politicas
from tests.conftest import FECHA
from tests.test_agente import LLMFalso, _llamada


@pytest.fixture(autouse=True)
def eventos_aparte(monkeypatch, tmp_path):
    """Las pruebas no envían eventos a la base ni a la cola de la demo."""
    monkeypatch.delenv("OBSERVABILITY_DB_HOST", raising=False)
    monkeypatch.setenv("OBSERVABILITY_QUEUE_PATH", str(tmp_path / "cola.db"))


def _consultar(sql: str, *parametros) -> list[tuple]:
    conn = conectar()
    filas = [tuple(f) for f in conn.execute(sql, parametros)]
    conn.close()
    return filas


def _en_paralelo(funcion, veces: int = 2) -> list:
    barrera, salidas = threading.Barrier(veces), []

    def correr():
        barrera.wait()
        salidas.append(funcion())

    hilos = [threading.Thread(target=correr) for _ in range(veces)]
    for hilo in hilos:
        hilo.start()
    for hilo in hilos:
        hilo.join()
    return salidas


# ---------- Chat por reglas ----------

@pytest.mark.parametrize("mensaje", [
    "explica la política de reposición del local 15",
    "¿puedes decirme si conviene reponer el local 14?",
    "quiero saber si hay que reponer la tienda 15",
    "me explicas cómo funciona la reposición de la tienda de árabes",
    "no repongas el local 15",
    "no planifiques el local 15",
    "la reposición del local 15 demora mucho",
    "quiero que me expliques la reposición del local 15",
])
def test_lo_que_no_es_una_orden_no_registra_pedidos(mensaje):
    conversar(mensaje, crear_memoria_corto_plazo(), FECHA)
    assert _consultar("SELECT COUNT(*) FROM solicitudes") == [(0,)]


@pytest.mark.parametrize("mensaje", [
    "planifica la tienda de árabes",
    "Planifica la reposición de la tienda de árabes",
    "por favor, planifica el local 15",
    "¿puedes planificar el local 15?",
    "hola, quiero planificar la tienda 15",
    "necesito que planifiques el local 15",
    "repón la tienda 15",
    "genera el pedido del local 15",
    "necesito la reposición del local 15",
    "planifica la 15",
])
def test_una_orden_directa_si_planifica(mensaje):
    assert es_orden_de_planificar(mensaje)
    r = conversar(mensaje, crear_memoria_corto_plazo(), FECHA)
    assert "local 15" in r["respuesta"]
    assert _consultar("SELECT local FROM ciclos") == [(15,)]


@pytest.mark.parametrize("respuesta, local", [
    ("15", 15), ("la 15", 15), ("la de árabes", 15), ("la de diseñador no, la 15", 15),
    ("online", 16), ("caja 37", 16), ("local 14", 14),
])
def test_entiende_la_respuesta_a_para_que_local(respuesta, local):
    memoria = crear_memoria_corto_plazo()
    assert conversar("planifica la reposición", memoria, FECHA)["respuesta"] == PREGUNTA_LOCAL
    conversar(respuesta, memoria, FECHA)
    assert _consultar("SELECT local FROM ciclos") == [(local,)]


@pytest.mark.parametrize("respuesta", [
    "gracias", "no planifiques la 15", "¿cuánto stock hay en el local 15?", "14 o 15",
])
def test_otra_respuesta_a_para_que_local_no_registra(respuesta):
    memoria = crear_memoria_corto_plazo()
    conversar("planifica la reposición", memoria, FECHA)
    conversar(respuesta, memoria, FECHA)
    assert _consultar("SELECT COUNT(*) FROM ciclos") == [(0,)]


def test_no_toma_el_local_de_su_propia_pregunta():
    memoria = crear_memoria_corto_plazo()
    conversar("planifica la reposición", memoria, FECHA)
    r = conversar("planifica la reposición", memoria, FECHA)
    assert r["respuesta"] == PREGUNTA_LOCAL
    assert _consultar("SELECT COUNT(*) FROM ciclos") == [(0,)]


# ---------- Duplicados ----------

def test_dos_planificaciones_a_la_vez_no_duplican():
    _en_paralelo(lambda: planificar_local(15, FECHA))
    assert _consultar("SELECT codigo, tipo FROM solicitudes GROUP BY codigo, tipo HAVING COUNT(*) > 1") == []
    assert _consultar("SELECT COUNT(*) FROM ciclos WHERE con_pedido = 1") == [(1,)]


def test_dos_recepciones_a_la_vez_suman_el_stock_una_vez():
    evaluar_solicitud_tienda(15, "QUIEBRE15", 9, FECHA)
    (identificador,), = _consultar("SELECT id FROM solicitudes")
    salidas = _en_paralelo(lambda: confirmar_recepcion(identificador, FECHA), veces=4)
    assert sorted(s["ok"] for s in salidas) == [False, False, False, True]
    assert _consultar("SELECT b15 FROM stock WHERE codigo = 'QUIEBRE15'") == [(9,)]


def test_un_pedido_repetido_no_repite_la_compra():
    primero = evaluar_solicitud_tienda(15, "AGOTADO15", 50, FECHA)
    segundo = evaluar_solicitud_tienda(15, "AGOTADO15", 50, FECHA)
    assert (primero["decision"], primero["compra"]) == ("enviada_a_compra", 4)
    assert (segundo["decision"], segundo["compra"]) == ("compra_en_curso", 0)
    assert _consultar("SELECT tipo, cantidad FROM solicitudes") == [("compra", 4)]


# ---------- Fallo del LLM a mitad de la respuesta ----------

def test_si_el_llm_falla_tras_registrar_no_planifica_de_nuevo():
    llm = LLMFalso(respuestas=[_llamada("planificar_reposicion", {"local": 15}), RuntimeError("429")])
    r = conversar("planifica la reposición del local 15", crear_memoria_corto_plazo(), FECHA, llm=llm)
    assert "reponer 80 unidades" in r["respuesta"]
    assert "después de registrar" in r["aviso"]
    assert r["pasos"][0]["herramienta"] == "planificar_reposicion"
    assert _consultar("SELECT COUNT(*) FROM ciclos") == [(1,)]


def test_un_fallo_no_afecta_al_mensaje_siguiente():
    memoria = crear_memoria_corto_plazo()
    llm = LLMFalso(respuestas=[_llamada("planificar_reposicion", {"local": 15}), RuntimeError("429")])
    conversar("planifica el local 15", memoria, FECHA, llm=llm)
    r = conversar("hola", memoria, FECHA, llm=LLMFalso(respuestas=[RuntimeError("429")]))
    assert "después de registrar" not in r["aviso"]


# ---------- Memoria semántica ----------

def test_un_indice_a_medias_se_repara_y_conserva_lo_aprendido():
    semantic.registrar_caso("Ciclo aprendido", "c1")
    semantic._coleccion("politicas").delete_collection()
    assert semantic.buscar("politicas", "devolver a la central") == []
    assert asegurar_indice() is True
    assert len(semantic._coleccion("politicas").get()["ids"]) == len(documentos_politicas())
    assert semantic._coleccion("casos_previos").get(where={"ciclo": "c1"})["documents"] == ["Ciclo aprendido"]
    assert asegurar_indice() is False


def test_sin_modelo_el_agente_planifica_y_no_reintenta_a_cada_paso(monkeypatch):
    intentos = []

    def sin_internet():
        intentos.append(1)
        raise OSError("sin conexión")

    monkeypatch.setattr(semantic, "_cargar_modelo", sin_internet)
    monkeypatch.setattr(semantic, "_ultimo_fallo", None)
    r = planificar_local(15, FECHA)
    assert r["ok"] and r["fuentes"] == []
    assert len(intentos) == 1


# ---------- Interfaz ----------

def _abrir_app():
    from streamlit.testing.v1 import AppTest
    return AppTest.from_file(str(settings.BASE_DIR / "app.py"), default_timeout=120).run()


def _boton(app, texto):
    return next(b for b in app.button if b.label == texto)


def test_la_app_abre_sin_el_modelo(monkeypatch):
    import streamlit as st
    st.cache_resource.clear()

    def sin_internet():
        raise OSError("sin conexión")

    monkeypatch.setattr(semantic, "_cargar_modelo", sin_internet)
    monkeypatch.setattr(semantic, "_ultimo_fallo", None)
    app = _abrir_app()
    assert not app.exception
    assert len(app.tabs) == 4
    assert any("no está disponible" in w.value for w in app.warning)


def test_confirmar_recepcion_actualiza_la_lista_y_exige_elegir():
    planificar_local(14, FECHA)
    app = _abrir_app()

    def selector():
        return next(s for s in app.selectbox if s.label == "Confirmar recepción")

    assert selector().value is None
    assert _boton(app, "Confirmar recepción").disabled
    total = len(selector().options)
    elegido = _consultar("SELECT MIN(id) FROM solicitudes WHERE tipo = 'reposicion'")[0][0]
    selector().set_value(elegido).run()
    _boton(app, "Confirmar recepción").click().run()
    assert not app.exception
    assert any(f"#{elegido}" in s.value for s in app.success)
    assert len(selector().options) == total - 1
    assert selector().value is None
    assert _consultar("SELECT id FROM solicitudes WHERE estado = 'recibida'") == [(elegido,)]


# ---------- Observabilidad ----------

@pytest.fixture
def cola(monkeypatch, tmp_path):
    """Simula PostgreSQL caído y entrega los eventos que quedaron en la cola."""
    ruta = tmp_path / "eventos.db"
    monkeypatch.setenv("OBSERVABILITY_QUEUE_PATH", str(ruta))

    def caido():
        raise OSError("postgres caído")

    monkeypatch.setattr(observability, "_connect", caido)

    def leer():
        conn = sqlite3.connect(ruta)
        eventos = [json.loads(f[0]) for f in conn.execute("SELECT payload FROM queue ORDER BY id")]
        conn.close()
        return eventos
    return leer


def test_una_falla_informada_sin_excepcion_cuenta_como_error(cola):
    with observability.trace("confirmar_recepcion") as evento:
        evento.resultado(confirmar_recepcion(99999, FECHA))
    with observability.trace("planificar_local", {"local": 15}) as evento:
        evento.resultado(planificar_local(15, FECHA))
    eventos = [e for e in cola() if "operation" in e]
    assert [e["status"] for e in eventos] == ["error", "ok"]
    metadatos = eventos[1]["metadata"]
    assert metadatos.pop("cpu_ms") >= 0
    assert metadatos == {"local": 15, "ok": True, "accion": "planificado", "origen": "uso"}


def test_la_conversacion_registra_motor_tokens_y_fallos(cola):
    buena = AIMessage(content="Hola", response_metadata={"model_name": "falso"},
                      usage_metadata={"input_tokens": 12, "output_tokens": 3, "total_tokens": 15})
    for respuesta in (buena, RuntimeError("429")):
        with observability.trace("conversar") as evento:
            evento.resultado(conversar("hola", crear_memoria_corto_plazo(), FECHA,
                                       llm=LLMFalso(respuestas=[respuesta])))
    primero, segundo = cola()
    assert primero["status"] == "ok"
    assert primero["metadata"].pop("cpu_ms") >= 0
    assert primero["metadata"] == {"ok": True, "motor": "LLM", "fallos_llm": 0, "origen": "uso",
                                   "tokens_entrada": 12, "tokens_salida": 3}
    assert (segundo["status"], segundo["metadata"]["fallos_llm"]) == ("error", 1)
    assert segundo["metadata"]["error_tipo"] == "RuntimeError"
    assert "respuesta" not in segundo["metadata"]


def test_un_evento_en_cola_conserva_la_hora_en_que_ocurrio(cola):
    observability.record_event("conversar", "ok", 10)
    ocurrio = cola()[0]["occurred_at"]
    enviados = []

    class Destino:
        def execute(self, sql, parametros):
            enviados.append((sql, parametros))

        def commit(self):
            pass

    assert observability.flush_queue(Destino()) == 1
    sql, parametros = enviados[0]
    assert parametros[0] == ocurrio
    assert sql.count("%s") == len(parametros)


# ---------- Despliegue ----------

def test_nginx_deja_pasar_la_carga_inicial_de_la_pagina():
    texto = (settings.BASE_DIR / "docker/nginx/nginx.conf").read_text(encoding="utf-8")
    assert int(re.search(r"burst=(\d+)", texto).group(1)) >= 200


def test_docker_entrega_las_claves_y_trae_el_modelo_que_usa_el_agente():
    compose = (settings.BASE_DIR / "docker-compose.yml").read_text(encoding="utf-8")
    assert "GOOGLE_API_KEY: ${GOOGLE_API_KEY:-}" in compose
    assert "ANTHROPIC_API_KEY: ${ANTHROPIC_API_KEY:-}" in compose
    assert settings.EMBEDDING_MODEL in (settings.BASE_DIR / "Dockerfile").read_text(encoding="utf-8")
