from pathlib import Path

from pedidos.catalog import Catalog, _is_missing


class FakeFrame:
    def __init__(self, rows):
        self.rows = rows

    def to_dict(self, orient):
        assert orient == "records"
        return self.rows


def test_loads_all_parquet_schemas_without_serializing_list_cells(tmp_path, monkeypatch):
    data = {
        "productos": [{"sku": "B01", "nombre": "Agua Cristal", "categoria": "Bebidas", "unidad_venta": "fardo", "unidades_por_empaque": 24, "precio": 60, "disponible": True}],
        "sinonimos": [{"sku": "B01", "alias": "agua pura cristal"}, {"sku": "B01", "aliases": ["agua cristal 600", "aguas cristal"]}],
        "precios_escala": [{"categoria": "Bebidas", "cantidad_minima": 5, "descuento_pct": 3}],
        "clientes": [{"cliente_id": "C001", "dias_visita": ["lunes", "jueves"], "saldo_pendiente": 20, "limite_credito": 500}],
        "historial_pedidos": [
            {"cliente_id": "C001", "estado": "entregado", "fecha": "2026-11-20", "sku": "B01", "cantidad": 2},
            {"cliente_id": "C001", "estado": "cancelado", "fecha": "2026-11-25", "sku": "B01", "cantidad": 9},
        ],
    }
    for name in data:
        (tmp_path / f"{name}.parquet").touch()
    monkeypatch.setattr("pedidos.catalog.pd.read_parquet", lambda path: FakeFrame(data[Path(path).stem]))

    catalog = Catalog.load(tmp_path)

    assert catalog.productos["B01"]["unidades_por_empaque"] == 24
    assert catalog.find_matches("agua cristal 600") == ["B01"]
    assert catalog.discount(catalog.productos["B01"], 5) == 3
    assert catalog.clientes["C001"]["dias_visita"] == ["lunes", "jueves"]
    assert catalog.last_delivered("C001") == [{"sku": "B01", "cantidad": 2}]
    assert "agua pura cristal" in catalog.model_catalog()[0]["sinonimos"]


def test_list_cells_are_not_treated_as_null(monkeypatch):
    monkeypatch.setattr("pedidos.catalog.pd.isna", lambda _value: [False, False])
    assert _is_missing(["lunes", "jueves"]) is False
