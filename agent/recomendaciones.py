"""Convierte la situación de un local en recomendaciones con su dato y su política.

Son funciones puras sobre datos ya leídos: no registran pedidos ni inventan cifras.
"""
import math
from datetime import date, timedelta

from config import settings

DIAS_EXCESO = 60      # Stock para más días que estos: conviene venderlo antes de pedir otra vez.
DIAS_AVISO_TEMPORADA = 14


def _ejemplos(lineas: list[dict], cantidad: int = 3) -> str:
    return ", ".join(l["codigo"] for l in lineas[:cantidad])


def _productos(lineas: list[dict]) -> str:
    return f"{len(lineas)} producto" + ("" if len(lineas) == 1 else "s")


def recomendar(lineas: list[dict], abiertas: list[dict], local: int, fecha: date) -> list[dict]:
    """Devuelve las recomendaciones de mayor a menor urgencia.

    Cada una trae qué hacer, el dato que la respalda y la sección de la política que se aplica.
    """
    salida: list[dict] = []

    def agregar(accion: str, dato: str, politica: str) -> None:
        salida.append({"accion": accion, "dato": dato, "politica": politica})

    piden = [l for l in lineas if l["accion"] in ("reponer", "reponer_parcial", "sin_stock_central")]
    quebrados = [l for l in piden if l["prioridad"] == 1]
    if quebrados:
        # Lo que se deja de vender mientras llega la mercadería, aunque se pida hoy.
        perdida = math.ceil(sum(l["venta_diaria"] for l in quebrados) * settings.DIAS_REPOSICION)
        agregar("Pide primero lo que está sin stock",
                f"{_productos(quebrados)} con venta y stock en cero ({_ejemplos(quebrados)}); cada pedido demora "
                f"{settings.DIAS_REPOSICION} días, unas {perdida} ventas sin cubrir",
                "Prioridades cuando la bodega central no alcanza")
    por_quebrar = [l for l in piden if l["prioridad"] == 2]
    if por_quebrar:
        agregar("Adelanta lo que se agota antes de que llegue el pedido",
                f"{_productos(por_quebrar)} con stock para menos de {settings.DIAS_REPOSICION} días "
                f"({_ejemplos(por_quebrar)})", "Reposición de tiendas")
    atrasadas = [s for s in abiertas if s["tipo"] == "reposicion" and s["local"] == local
                 and date.fromisoformat(s["fecha"]) + timedelta(days=settings.DIAS_REPOSICION) < fecha]
    if atrasadas:
        agregar("Confirma los pedidos que ya debieron llegar",
                f"{len(atrasadas)} reposiciones llevan más de {settings.DIAS_REPOSICION} días en camino; mientras no se "
                "confirmen, el agente cuenta con ese stock", "Reposición de tiendas")
    compras = sorted((l for l in lineas if l["compra"] > 0), key=lambda l: -l["compra"])
    if compras:
        agregar("Solicita la compra de lo que la central no cubre",
                f"faltan {sum(l['compra'] for l in compras)} unidades de {_productos(compras)} para llegar a fin de "
                f"diciembre (las mayores: {_ejemplos(compras)})", "Compras")
    devolver = sorted((l for l in lineas if l["accion"] == "devolver_central"), key=lambda l: -l["cantidad"])
    if devolver:
        agregar("Devuelve a la central lo que no se mueve",
                f"{sum(l['cantidad'] for l in devolver)} unidades de {_productos(devolver)} sin ventas en "
                f"{settings.DIAS_SIN_MOVIMIENTO} días ocupan espacio ({_ejemplos(devolver)})",
                "Devoluciones a bodega central")
    faltan = (settings.PICO_INICIO - fecha).days
    if 0 < faltan <= DIAS_AVISO_TEMPORADA and piden:
        agregar("Prepara la temporada alta",
                f"empieza en {faltan} días y la venta sube a {str(settings.FACTOR_PICO).replace('.', ',')} veces lo normal",
                "Temporada alta")
    exceso = sorted((l for l in lineas if l["accion"] == "cubierto" and l["venta_diaria"] > 0
                     and l["stock_local"] / l["venta_diaria"] > DIAS_EXCESO),
                    key=lambda l: -l["stock_local"] / l["venta_diaria"])
    if exceso:
        agregar("No vuelvas a pedir lo que sobra",
                f"{_productos(exceso)} con stock para más de {DIAS_EXCESO} días de venta ({_ejemplos(exceso)})",
                "Aprobación de solicitudes")
    otra_linea = [l for l in lineas if l["accion"] == "fuera_de_linea" and l["stock_local"] > 0]
    if otra_linea:
        agregar("Vende hasta agotar lo de otra línea",
                f"quedan {sum(l['stock_local'] for l in otra_linea)} unidades de {_productos(otra_linea)} que esta tienda "
                "ya no repone", "Línea de cada tienda")
    return salida


def redactar(recomendaciones: list[dict], local: int, fecha: date) -> str:
    """Escribe las recomendaciones en orden de urgencia."""
    nombre = settings.LOCALES[local]["nombre"]
    if not recomendaciones:
        return f"{nombre} (local {local}) está al día al {fecha:%d-%m-%Y}: no veo acciones pendientes."
    lineas = [f"Recomendaciones para {nombre} (local {local}) al {fecha:%d-%m-%Y}, de mayor a menor urgencia:"]
    lineas += [f"{n}. **{r['accion']}**: {r['dato']}. Política: {r['politica']}."
               for n, r in enumerate(recomendaciones, start=1)]
    return "\n".join(lineas)
