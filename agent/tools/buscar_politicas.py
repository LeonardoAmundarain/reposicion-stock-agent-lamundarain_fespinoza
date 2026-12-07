"""Tool: recupera políticas y casos anteriores por significado (RAG)."""
from langchain_core.tools import tool

from agent.memory.semantic import buscar
from agent.politicas import politicas_para_ia


@tool
def buscar_politicas(texto: str, amplia: bool = True) -> list[dict]:
    """Busca por significado políticas de reposición y casos anteriores similares.

    Trae las secciones de la política con todas sus reglas, primero las más cercanas a la pregunta.
    Léelas todas y usa solo las que respondan. Con amplia=False trae solo las 2 reglas más cercanas.
    Devuelve fragmentos con tipo ('politica' o 'caso'), texto y fuente.
    """
    politicas = politicas_para_ia(texto) if amplia else buscar("politicas", texto, k=2)
    return (
        [{"tipo": "politica", **d} for d in politicas]
        + [{"tipo": "caso", **d} for d in buscar("casos_previos", texto, k=2)]
    )
