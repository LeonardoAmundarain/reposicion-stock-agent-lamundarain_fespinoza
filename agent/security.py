"""Validaciones compartidas para entradas e identificadores SQL."""
import re

from config import settings

SQL_IDENTIFIERS = frozenset({"b14", "b15", "b16", "total"})
PRODUCT_CODE_RE = re.compile(r"^[A-Za-z0-9_.:/ -]{1,64}$")


def sql_identifier(value: str) -> str:
    """Devuelve solo identificadores incluidos en la lista permitida."""
    if value not in SQL_IDENTIFIERS:
        raise ValueError("Identificador SQL no permitido")
    return value


def product_code(value: str) -> str:
    """Normaliza un código y rechaza caracteres de control o SQL."""
    cleaned = str(value).strip()
    if not PRODUCT_CODE_RE.fullmatch(cleaned):
        raise ValueError("Código de producto inválido")
    return cleaned


def bounded_text(value: str, field: str = "texto") -> str:
    """Limita entradas libres para evitar cargas accidentales o abusivas."""
    cleaned = str(value).strip()
    if not cleaned:
        raise ValueError(f"{field} no puede estar vacío")
    if len(cleaned) > settings.MAX_INPUT_CHARS:
        raise ValueError(f"{field} supera {settings.MAX_INPUT_CHARS} caracteres")
    return cleaned


def positive_quantity(value: int) -> int:
    """Valida cantidades operacionales dentro del límite configurado."""
    quantity = int(value)
    if not 1 <= quantity <= settings.MAX_PEDIDO_UNIDADES:
        raise ValueError(f"La cantidad debe estar entre 1 y {settings.MAX_PEDIDO_UNIDADES}")
    return quantity
