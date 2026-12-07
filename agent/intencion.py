"""Reconoce órdenes en el modo de reglas, cuando no hay LLM.

Planificar registra pedidos, así que ante la duda el mensaje NO es una orden.
"""
import re

PREGUNTA_LOCAL = "¿Para qué local? Puede ser 14 (diseñador), 15 (árabes) o 16 (online)."

_INICIO = (
    r"^[\s¿¡]*"
    r"(?:(?:hola|buenas|buenos días|buenas tardes|por favor|porfa|ya|ok|oye|ahora|entonces|bueno|s[ií])[\s,.:;!]+)*"
    r"(?:(?:me\s+)?(?:puedes|puede|podrías|podrias|podría|podria)\s+|"
    r"(?:quiero|necesito|quisiera)\s+(?:que\s+)?|vamos a\s+)?"
)
_PLANIFICAR = r"(?:me\s+)?(?:planifi(?:ca|car|que|ques)(?:me)?|rep[oó]n(?:er|e|ga|gas)?(?:me)?)\b"
_CREAR = (r"(?:me\s+)?(?:haz|hacer|hagas|genera|generar|generes|crea|crear|crees|"
          r"prepara|preparar|prepares)(?:me)?\s+")
_PEDIDO = r"(?:(?:el|la|un|una)\s+)?(?:nuevo\s+|nueva\s+)?(?:pedido|reposici[oó]n|plan|sugerido)\b"
# "Necesito la reposición" es una orden; "la reposición demora" no lo es.
_ORDEN = re.compile(
    f"{_INICIO}(?:{_PLANIFICAR}|{_CREAR}{_PEDIDO})"
    rf"|^(?:quiero|necesito|quisiera)\s+{_PEDIDO}",
    re.IGNORECASE,
)
# Palabras que muestran que se pide una explicación y no un pedido.
_CONSULTA = re.compile(
    r"\b(?:cómo|qué|cuánto|cuántos|cuándo|cuál|conviene|explica\w*|política|politica|regla|reglas|"
    # Sin tilde solo cuenta si la frase es claramente una pregunta.
    r"como (?:lo|la|se|hago|puedo|funciona)|que (?:pasa|significa)|por que|cuanto|cuantos)\b",
    re.IGNORECASE,
)
_NUMERO_LOCAL = re.compile(r"\b(14|15|16|37)\b(?!\s*(?:unidades|productos|días|dias|%))")


def es_orden_de_planificar(mensaje: str) -> bool:
    """Indica si el mensaje pide directamente planificar o generar una reposición."""
    return bool(_ORDEN.search(mensaje.strip())) and not _CONSULTA.search(mensaje)


def pide_recomendacion(mensaje: str) -> bool:
    """Indica si el mensaje pide un consejo sobre qué hacer, no una acción ni una regla."""
    return bool(re.search(r"\b(?:recomi?end\w*|aconsej\w*|consejos?|sugier\w*|sugerencias?|"
                          r"(?:puedo|podemos|podría|podria|cómo|como)\s+mejor\w*|"
                          r"qué (?:debería|deberia|debo|deberíamos|conviene) hacer|"
                          r"que (?:deberia|debo|conviene) hacer)\b", mensaje, re.IGNORECASE))


def menciona_reposicion(mensaje: str) -> bool:
    return bool(re.search(r"reposici|rep[oó]n|planific|sugerid", mensaje, re.IGNORECASE))


def numeros_de_local(mensaje: str) -> set[int]:
    """Locales escritos solo con su número: 'la 15'. La caja 37 es el local 16."""
    return {16 if n == "37" else int(n) for n in _NUMERO_LOCAL.findall(mensaje)}


def locales_nombrados(mensaje: str) -> set[int]:
    """Todos los locales que el texto nombra por número, caja, línea o en grupo."""
    texto = mensaje.lower()
    if re.search(r"\b(?:todos|todas|los tres|las tres|cada (?:local|tienda))\b", texto):
        return {14, 15, 16}
    nombrados = numeros_de_local(mensaje)
    nombrados |= {local for patron, local in ((r"dise[ñn]ador", 14), (r"[áa]rabe", 15), (r"\bonline\b", 16))
                  if re.search(patron, texto)}
    if re.search(r"\b(?:ambas|las dos|las) tiendas\b", texto):
        nombrados |= {14, 15}
    return nombrados


def locales_autorizados(mensaje: str, historial: list) -> set[int]:
    """Locales en los que se puede registrar un pedido: solo los que la persona nombró.

    Sin esto, un modelo de IA elige un local por su cuenta cuando no se lo indican.
    """
    nombrados = locales_nombrados(mensaje)
    if nombrados:
        return nombrados
    if historial and historial[-1].type == "ai" and re.match(
            r"\W*(?:s[ií]|dale|ok|confirmo|hazlo|adelante|correcto|exacto|por favor)\b", mensaje.lower()):
        # "¿Planifico el local 15?" "Sí": la persona confirmó un local concreto.
        propuestos = locales_nombrados(str(historial[-1].content))
        if len(propuestos) == 1:
            return propuestos
    for anterior in reversed(historial):
        if anterior.type == "human" and locales_nombrados(str(anterior.content)):
            return locales_nombrados(str(anterior.content))
    return set()


def responde_el_local(mensaje: str) -> bool:
    """Indica si el mensaje es una respuesta corta a PREGUNTA_LOCAL y no otra consulta."""
    return (len(mensaje.split()) <= 8
            and "?" not in mensaje
            and not _CONSULTA.search(mensaje)
            and not re.match(r"\s*(?:no\s+\w|cancela|olvida)", mensaje, re.IGNORECASE)
            and not re.search(r"stock|estado|pendiente|solicitud|venta|vendi", mensaje, re.IGNORECASE))
