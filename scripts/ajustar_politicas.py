"""Compara los parámetros de agent/politicas.py con preguntas de uno y de dos temas.

Usa las 17 preguntas de eval_embeddings.py, solas y unidas de a dos. No usa las de evaluar_agente.py:
ajustar con los mismos casos que después miden el resultado lo haría parecer mejor de lo que es.

Uso: python -m scripts.ajustar_politicas
"""
import itertools
from functools import lru_cache

from agent import politicas
from agent.memory import semantic
from scripts.eval_embeddings import PREGUNTAS


def medir(casos: list[tuple[str, set[str]]], **parametros) -> tuple[float, float]:
    """Devuelve qué parte de las políticas necesarias se encontró y qué parte de las citadas hacía falta."""
    encontradas = necesarias = citadas = 0
    for pregunta, esperadas in casos:
        secciones = set(politicas.por_seccion(politicas.reunir_politicas(pregunta, **parametros)))
        encontradas += len(secciones & esperadas)
        necesarias += len(esperadas)
        citadas += len(secciones)
    return encontradas / necesarias, encontradas / max(citadas, 1)


if __name__ == "__main__":
    # Guarda las búsquedas: todas las combinaciones usan las mismas preguntas.
    politicas.buscar = lru_cache(maxsize=None)(semantic.buscar)
    solas = [(p, {s}) for p, s in PREGUNTAS]
    pares = [(f"{a} y {b}", {sa, sb}) for (a, sa), (b, sb) in itertools.combinations(PREGUNTAS, 2) if sa != sb]
    print(f"{len(solas)} preguntas de un tema y {len(pares)} de dos")
    print("                   un tema                  dos temas")
    print("distancia  margen  encontradas  útiles      encontradas  útiles  balance")
    for distancia, margen in itertools.product((12.0, 14.0, 16.0), (1.0, 1.1, 1.2, 1.3)):
        una = medir(solas, margen=margen, distancia_maxima=distancia)
        dos = medir(pares, margen=margen, distancia_maxima=distancia)
        balance = 2 * dos[0] * dos[1] / (dos[0] + dos[1])
        print(f"{distancia:9} {margen:7} {una[0]:12.0%} {una[1]:7.0%} {dos[0]:16.0%} {dos[1]:7.0%} {balance:8.0%}")
