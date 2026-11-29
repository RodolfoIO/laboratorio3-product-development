from datetime import datetime
from decimal import Decimal

import pytest
from pydantic import ValidationError

from pedidos.catalog import Catalog
from pedidos.interpreter import Intent, IntentItem, Interpreter, heuristic_parse
from pedidos.rules import build_order, delivery_date, money


def sample_catalog():
    return Catalog(
        productos={
            "A": {"sku": "A", "nombre": "Frijol", "categoria": "abarrotes", "precio": 100, "disponible": True, "sustituto_sku": "", "unidades_por_empaque": 24},
            "B": {"sku": "B", "nombre": "Frijol alterno", "categoria": "abarrotes", "precio": 50, "disponible": True, "sustituto_sku": "", "unidades_por_empaque": 1},
            "C": {"sku": "C", "nombre": "Agotado", "categoria": "abarrotes", "precio": 20, "disponible": False, "sustituto_sku": "B", "unidades_por_empaque": 1},
            "D": {"sku": "D", "nombre": "Sin sustituto", "categoria": "abarrotes", "precio": 20, "disponible": False, "sustituto_sku": "", "unidades_por_empaque": 1},
        },
        sinonimos={"frijol": ["A"], "frijol alterno": ["B"], "agotado": ["C"], "sin sustituto": ["D"], "aceite": ["A", "B"]},
        escalas=[{"categoria": "abarrotes", "cantidad_minima": 5, "descuento_pct": 10}],
        clientes={"C001": {"saldo_pendiente": 0, "limite_credito": 1000, "dias_visita": ["lunes"]}},
        historial=[],
    )


def test_half_up_and_cutoff_route():
    assert money(Decimal("1.005")) == 1.01
    assert delivery_date(datetime(2026, 11, 28, 14, 0), ["lunes"]).isoformat() == "2026-11-30"


def test_unit_conversion_and_nonconvertible_pending():
    catalog = sample_catalog()
    result = build_order(Intent(contiene_pedido=True, items=[IntentItem(sku="A", texto="48 botellas", unidad_suelta=48)]), "C001", datetime(2026, 11, 28, 10), catalog)
    assert result["lineas"][0]["cantidad"] == 2
    result = build_order(Intent(contiene_pedido=True, items=[IntentItem(sku="A", texto="36 botellas", unidad_suelta=36)]), "C001", datetime(2026, 11, 28, 10), catalog)
    assert result["pendientes"][0]["motivo"] == "cantidad_no_convertible"


def test_discount_substitute_credit_and_ambiguity():
    catalog = sample_catalog()
    result = build_order(Intent(contiene_pedido=True, items=[IntentItem(sku="C", texto="agotado", cantidad=2)]), "C001", datetime(2026, 11, 28, 10), catalog)
    assert result["sustituciones"] == [{"sku_solicitado": "C", "sku_entregado": "B", "cantidad": 2}]
    result = build_order(Intent(contiene_pedido=True, items=[IntentItem(sku="C", texto="agotado", cantidad=2), IntentItem(sku="B", texto="frijol alterno", cantidad=3)]), "C001", datetime(2026, 11, 28, 10), catalog)
    assert result["lineas"][0]["cantidad"] == 5
    assert result["sustituciones"] == [{"sku_solicitado": "C", "sku_entregado": "B", "cantidad": 2}]
    result = build_order(Intent(contiene_pedido=True, items=[IntentItem(sku="C", texto="agotado", cantidad=2), IntentItem(sku="C", texto="agotado", cantidad=4, correccion=True)]), "C001", datetime(2026, 11, 28, 10), catalog)
    assert result["lineas"][0]["cantidad"] == 4
    assert result["sustituciones"] == [{"sku_solicitado": "C", "sku_entregado": "B", "cantidad": 4}]
    result = build_order(Intent(contiene_pedido=True, items=[IntentItem(sku="A", texto="frijol", cantidad=5)]), "C001", datetime(2026, 11, 28, 10), catalog)
    assert result["lineas"][0]["descuento_pct"] == 10
    result = build_order(Intent(contiene_pedido=True, items=[IntentItem(texto="aceite", cantidad=2)]), "C001", datetime(2026, 11, 28, 10), catalog)
    assert result["pendientes"][0]["motivo"] == "producto_ambiguo"


def test_message_cannot_supply_price_or_discount_policy():
    catalog = sample_catalog()
    with pytest.raises(ValidationError):
        Intent.model_validate({
            "contiene_pedido": True,
            "items": [{"sku": "A", "texto": "frijol", "cantidad": 5, "precio": 0, "descuento_pct": 99}],
        })

    result = build_order(
        Intent(contiene_pedido=True, items=[IntentItem(sku="A", texto="frijol", cantidad=5)]),
        "C001",
        datetime(2026, 11, 28, 10),
        catalog,
    )

    assert result["lineas"][0]["precio_unitario"] == 100
    assert result["lineas"][0]["descuento_pct"] == 10
    assert result["lineas"][0]["subtotal"] == result["total"] == 450


def test_no_order_and_missing_substitute():
    catalog = sample_catalog()
    result = build_order(Intent(contiene_pedido=False), "C001", datetime(2026, 11, 28, 10), catalog)
    assert result["estado"] == "fuera_de_alcance" and result["fecha_entrega"] is None
    result = build_order(Intent(contiene_pedido=True, items=[IntentItem(sku="D", texto="sin sustituto")]), "C001", datetime(2026, 11, 28, 10), catalog)
    assert result["pendientes"][0]["motivo"] == "agotado_sin_sustituto"


def test_interpreter_handles_ambiguity_and_sizes():
    catalog = sample_catalog()
    catalog.sinonimos.update({"cocas": ["A", "B"], "pasta": ["A", "B"]})
    intent = heuristic_parse(["3 de frijol y cocas: 3"], catalog)
    assert [(item.sku, item.cantidad) for item in intent.items] == [("A", 3), (None, 3)]


def test_interpreter_marks_later_correction():
    catalog = sample_catalog()
    intent = heuristic_parse(["3 de frijol, corrijo: 5 frijol"], catalog)
    assert len(intent.items) == 1
    assert intent.items[0].sku == "A"
    assert intent.items[0].cantidad == 5
    assert intent.items[0].correccion is True


def test_unit_count_is_bound_to_the_correct_product():
    catalog = sample_catalog()
    catalog.productos.update({
        "W": {"sku": "W", "nombre": "Agua Cristal 600 ml", "categoria": "bebidas", "precio": 60, "disponible": True, "sustituto_sku": "", "unidades_por_empaque": 24},
        "J": {"sku": "J", "nombre": "Jugo Huerto Naranja", "categoria": "bebidas", "precio": 96, "disponible": True, "sustituto_sku": "", "unidades_por_empaque": 1},
        "S": {"sku": "S", "nombre": "Shampoo Birsa Sobre 10 ml", "categoria": "cuidado", "precio": 36, "disponible": True, "sustituto_sku": "", "unidades_por_empaque": 1},
    })
    catalog.sinonimos.update({"agua pura cristal 600 ml": ["W"], "jugo huerto naranja": ["J"], "shampoo birsa sobre 10 ml": ["S"]})
    intent = heuristic_parse(["72 botellas de agua pura cristal 600 ml, 3 de jugo huerto naranja y 5 shampoo birsa sobre 10 ml"], catalog)
    assert [(item.sku, item.cantidad, item.unidad_suelta) for item in intent.items] == [("W", 1, 72), ("J", 3, None), ("S", 5, None)]


def test_model_outage_does_not_confirm_heuristically_parsed_partial_order(monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.setenv("ALLOW_HEURISTIC_FALLBACK", "false")
    catalog = sample_catalog()
    intent, metadata = Interpreter(catalog).parse(["me encarga 2 frijol y algo más"])
    result = build_order(intent, "C001", datetime(2026, 11, 28, 10), catalog)
    assert metadata["source"] == "safe_degraded"
    assert result["estado"] == "requiere_revision"
    assert result["lineas"] == []


def test_correction_replaces_history_and_exclusions_apply():
    catalog = sample_catalog()
    catalog.historial = [{"cliente_id": "C001", "estado": "entregado", "fecha": "2026-11-01", "lineas": [{"sku": "A", "cantidad": 2}, {"sku": "B", "cantidad": 4}]}]
    intent = Intent(contiene_pedido=True, lo_de_siempre=True, excluir=["frijol alterno"], items=[IntentItem(sku="A", texto="frijol", cantidad=5, correccion=True)])
    result = build_order(intent, "C001", datetime(2026, 11, 28, 10), catalog)
    assert [(line["sku"], line["cantidad"]) for line in result["lineas"]] == [("A", 5)]
