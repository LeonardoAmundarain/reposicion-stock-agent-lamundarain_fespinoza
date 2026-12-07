import pytest

from agent.security import bounded_text, positive_quantity, product_code, sql_identifier


def test_sql_identifier_allowlist():
    assert sql_identifier("b14") == "b14"
    with pytest.raises(ValueError):
        sql_identifier("b14; DROP TABLE stock")


def test_product_code_rejects_sql_metacharacters():
    assert product_code("QUIEBRE15") == "QUIEBRE15"
    with pytest.raises(ValueError):
        product_code("X'; DROP TABLE stock;--")


def test_quantity_limits():
    assert positive_quantity(1) == 1
    with pytest.raises(ValueError):
        positive_quantity(0)
    with pytest.raises(ValueError):
        positive_quantity(10001)


def test_text_limit(monkeypatch):
    from config import settings
    monkeypatch.setattr(settings, "MAX_INPUT_CHARS", 4)
    assert bounded_text("hola") == "hola"
    with pytest.raises(ValueError):
        bounded_text("demasiado")
