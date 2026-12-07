"""Respuestas que unen varias políticas y recomendaciones basadas en los datos del local."""
from datetime import date

import pytest
from langchain_core.messages import AIMessage

from agent import intencion, politicas, recomendaciones
from agent.core import PROMPT_SISTEMA, _crear_tools_agente, analizar_local, conversar, planificar_local
from agent.db import conectar
from agent.memory.short_term import crear_memoria_corto_plazo
from agent.tools.buscar_politicas import buscar_politicas
from config import settings
from scripts import evaluar_agente
from tests.conftest import FECHA
from tests.test_agente import LLMFalso, _llamada


def _solicitudes() -> int:
    conn = conectar()
    total = conn.execute("SELECT COUNT(*) FROM solicitudes").fetchone()[0]
    conn.close()
    return total


# ---------- Unir políticas ----------

def test_una_pregunta_de_dos_temas_une_las_dos_politicas():
    r = conversar("cómo libero espacio en el local y a quién se atiende primero si no alcanza el stock",
                  crear_memoria_corto_plazo(), FECHA)
    assert {"Devoluciones a bodega central", "Prioridades cuando la bodega central no alcanza"} <= \
        evaluar_agente.secciones_citadas(r["respuesta"])
    assert "hay que unir" in r["respuesta"]


def test_una_pregunta_de_un_tema_no_trae_politicas_de_mas():
    r = conversar("¿cuántos días de venta debe cubrir una tienda?", crear_memoria_corto_plazo(), FECHA)
    assert "7 días de venta más los 2 días de demora" in r["respuesta"]
    assert evaluar_agente.secciones_citadas(r["respuesta"]) == {"Reposición de tiendas"}


def test_no_hay_un_numero_fijo_de_politicas():
    temas = ["cómo libero espacio en el local", "cuánto más se vende en fin de año",
             "cada cuánto puede pedir productos un local físico", "a quién se atiende primero si no alcanza el stock"]
    cantidades = [len(politicas.por_seccion(politicas.reunir_politicas(". ".join(temas[:n])))) for n in (1, 2, 3, 4)]
    assert cantidades == sorted(cantidades) and cantidades[-1] >= 3


def test_un_tema_ajeno_no_trae_ninguna_politica():
    assert politicas.reunir_politicas("cuéntame un chiste") == []
    r = conversar("hola", crear_memoria_corto_plazo(), FECHA)
    assert "política" not in r["respuesta"].split("explicar")[0]


def test_la_ia_recibe_toda_la_politica_con_lo_mas_cercano_primero():
    texto = (settings.DATA_DIR / "politicas.md").read_text(encoding="utf-8")
    recibidas = [r for r in buscar_politicas.invoke({"texto": "cómo libero espacio en el local"}) if r["tipo"] == "politica"]
    assert recibidas[0]["meta"]["seccion"] == "Devoluciones a bodega central"
    assert {r["meta"]["seccion"] for r in recibidas} == {l[3:] for l in texto.splitlines() if l.startswith("## ")}
    todo = " ".join(r["texto"] for r in recibidas)
    assert all(l[2:] in todo for l in texto.splitlines() if l.startswith("- "))
    assert "une todas las políticas necesarias" in PROMPT_SISTEMA


# ---------- La IA no elige el local ----------

@pytest.mark.parametrize("herramienta, argumentos", [
    ("planificar_reposicion", {"local": 14}),
    ("evaluar_pedido_tienda", {"local": 15, "codigo": "QUIEBRE15", "cantidad": 20}),
])
def test_la_ia_no_registra_en_un_local_que_nadie_nombro(herramienta, argumentos):
    llm = LLMFalso(respuestas=[_llamada(herramienta, argumentos), AIMessage(content="¿Para qué local?")])
    conversar("haz el pedido de hoy de QUIEBRE15", crear_memoria_corto_plazo(), FECHA, llm=llm)
    assert _solicitudes() == 0


def test_la_ia_no_registra_en_otro_local_que_el_pedido():
    llm = LLMFalso(respuestas=[_llamada("planificar_reposicion", {"local": 14}), AIMessage(content="Listo")])
    conversar("planifica la tienda de árabes", crear_memoria_corto_plazo(), FECHA, llm=llm)
    assert _solicitudes() == 0


@pytest.mark.parametrize("conversacion, autorizados", [
    (["planifica la reposición"], set()),
    (["planifica la tienda de árabes"], {15}),
    (["planifica todos los locales"], {14, 15, 16}),
    (["planifica las tiendas"], {14, 15}),
    (["aprueba 15 unidades de QUIEBRE15"], set()),
    (["¿cuánto vendió el local 15?", "Vendió 4.016 unidades.", "entonces planifícalo"], {15}),
    (["planifica la reposición", "¿Planifico el local 16?", "sí, por favor"], {16}),
    (["planifica la reposición", "¿Es el 14, el 15 o el 16?", "sí"], set()),
    (["planifica la reposición", "¿Para qué local?", "la 14"], {14}),
])
def test_solo_autoriza_los_locales_que_nombro_la_persona(conversacion, autorizados):
    memoria = crear_memoria_corto_plazo()
    for pregunta, respuesta in zip(conversacion[:-1:2], conversacion[1::2]):
        memoria.save_context({"input": pregunta}, {"output": respuesta})
    historial = memoria.load_memory_variables({})["chat_history"]
    assert intencion.locales_autorizados(conversacion[-1], historial) == autorizados


# ---------- Recomendar con datos ----------

@pytest.mark.parametrize("local", [14, 15, 16])
def test_las_cifras_de_los_consejos_coinciden_con_un_calculo_aparte(local):
    texto = analizar_local(local, FECHA)["respuesta"]
    for nombre, valor in evaluar_agente.situacion_aparte(local, date.fromisoformat(FECHA)).items():
        assert f" {valor} " in texto, nombre


def test_recomendar_no_registra_nada():
    for mensaje in ("¿qué me recomiendas para el local 15?", "¿cómo puedo mejorar la tienda de diseñador?",
                    "dame consejos", "¿qué debería hacer hoy con la reposición?"):
        r = conversar(mensaje, crear_memoria_corto_plazo(), FECHA)
        assert r["pasos"][0]["herramienta"] == "recomendar_acciones"
    assert _solicitudes() == 0


def test_usa_el_local_que_ya_se_vio_en_la_conversacion():
    memoria = crear_memoria_corto_plazo()
    conversar("cuál es el estado de las solicitudes del local 15", memoria, FECHA)
    assert "(local 15)" in conversar("¿y qué me recomiendas?", memoria, FECHA)["respuesta"]


def test_los_consejos_cambian_con_la_situacion():
    antes = [c["accion"] for c in analizar_local(15, FECHA)["recomendaciones"]]
    planificar_local(15, FECHA)
    despues = [c["accion"] for c in analizar_local(15, FECHA)["recomendaciones"]]
    atrasado = [c["accion"] for c in analizar_local(15, "2026-11-10")["recomendaciones"]]
    assert "Pide primero lo que está sin stock" in antes and "Pide primero lo que está sin stock" not in "".join(
        a for a in despues if a.startswith("Solicita"))
    assert "Devuelve a la central lo que no se mueve" in antes
    assert "Devuelve a la central lo que no se mueve" not in despues
    assert "Confirma los pedidos que ya debieron llegar" not in despues
    assert "Confirma los pedidos que ya debieron llegar" in atrasado


def test_cada_consejo_cita_una_politica_que_existe():
    texto = (settings.DATA_DIR / "politicas.md").read_text(encoding="utf-8")
    for local in settings.LOCALES:
        for fecha in (FECHA, "2026-11-20", "2026-12-28"):
            for consejo in analizar_local(local, fecha)["recomendaciones"]:
                assert f"## {consejo['politica']}\n" in texto
                assert consejo["dato"]


def test_un_local_sin_problemas_lo_dice():
    assert "está al día" in recomendaciones.redactar([], 14, date(2026, 11, 3))
    assert analizar_local(99)["ok"] is False


def test_la_ia_puede_recomendar_y_solo_lee():
    nombres = {t.name for t in _crear_tools_agente(settings.fecha_plan(FECHA))}
    assert "recomendar_acciones" in nombres
    llm = LLMFalso(respuestas=[_llamada("recomendar_acciones", {"local": 15}), AIMessage(content="Pide QUIEBRE15.")])
    r = conversar("qué me aconsejas", crear_memoria_corto_plazo(), FECHA, llm=llm)
    assert r["pasos"][0]["herramienta"] == "recomendar_acciones"
    assert _solicitudes() == 0
