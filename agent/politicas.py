"""Reúne todas las reglas de la política que hacen falta para responder una pregunta.

Una pregunta puede tocar varios temas: se busca completa y por partes, y cada parte aporta la
política que mejor le responde. No hay un número fijo de políticas, depende de la pregunta.
"""
import re

from agent.memory.semantic import buscar

# Elegidos con scripts/ajustar_politicas.py, que usa otras preguntas que la evaluación.
DISTANCIA_MAXIMA = 14.0    # Más lejos que esto, la regla habla de otra cosa.
MARGEN_PRECISO = 1.0       # La mejor política de cada parte: se responde con su texto.
MARGEN_AMPLIO = 1.3        # También las cercanas, si la política es muy larga para entregarla completa.
REGLAS_COMPLETAS = 60      # Hasta aquí la IA recibe toda la política: no depende de que el buscador acierte.
MARGEN_MISMA_SECCION = 1.3  # Otras reglas de una política que ya se eligió.

_CORTES = re.compile(r"[?¿!¡.,;:]|\s(?:y|e|o|u|pero|además)\s", re.IGNORECASE)


def partes_de(pregunta: str) -> list[str]:
    """La pregunta completa y cada una de sus partes con al menos tres palabras."""
    trozos = [t.strip() for t in _CORTES.split(pregunta)]
    return list(dict.fromkeys([pregunta.strip(), *(t for t in trozos if len(t.split()) >= 3)]))


def reunir_politicas(pregunta: str, margen: float = MARGEN_PRECISO,
                     distancia_maxima: float = DISTANCIA_MAXIMA) -> list[dict]:
    """Devuelve las reglas que hacen falta, de la más cercana a la más lejana."""
    elegidas: dict[str, dict] = {}
    for parte in partes_de(pregunta):
        cercanas = buscar("politicas", parte, k=12)
        if not cercanas or cercanas[0]["distancia"] > distancia_maxima:
            continue
        mejor = cercanas[0]["distancia"]
        secciones = {r["meta"]["seccion"] for r in cercanas if r["distancia"] <= mejor * margen}
        for regla in cercanas:
            if regla["meta"]["seccion"] not in secciones:
                continue
            if regla["distancia"] > min(mejor * max(margen, MARGEN_MISMA_SECCION), distancia_maxima):
                continue
            anterior = elegidas.get(regla["texto"])
            if not anterior or regla["distancia"] < anterior["distancia"]:
                elegidas[regla["texto"]] = regla
    return sorted(elegidas.values(), key=lambda r: r["distancia"])


def politicas_para_ia(pregunta: str) -> list[dict]:
    """Un fragmento por sección, de la más cercana a la más lejana, con todas sus reglas."""
    reglas = buscar("politicas", pregunta, k=REGLAS_COMPLETAS + 1)
    if len(reglas) > REGLAS_COMPLETAS:
        reglas = reunir_politicas(pregunta, margen=MARGEN_AMPLIO)
    return [{"texto": f"{seccion}: " + " ".join(textos), "meta": {"fuente": "politicas.md", "seccion": seccion}}
            for seccion, textos in por_seccion(reglas).items()]


def por_seccion(reglas: list[dict]) -> dict[str, list[str]]:
    """Agrupa las reglas por sección y les quita el título, que se muestra una sola vez."""
    secciones: dict[str, list[str]] = {}
    for regla in reglas:
        seccion = regla["meta"]["seccion"]
        secciones.setdefault(seccion, []).append(regla["texto"].removeprefix(f"{seccion}: "))
    return secciones


def redactar(reglas: list[dict]) -> str:
    """Escribe una respuesta con todas las reglas reunidas y la sección de cada una."""
    secciones = por_seccion(reglas)
    if len(secciones) == 1:
        seccion, textos = next(iter(secciones.items()))
        return f"Según la política «{seccion}»: " + " ".join(textos)
    lineas = [f"Para responder hay que unir {len(secciones)} políticas:"]
    lineas += [f"- **{seccion}**: " + " ".join(textos) for seccion, textos in secciones.items()]
    return "\n".join(lineas)
