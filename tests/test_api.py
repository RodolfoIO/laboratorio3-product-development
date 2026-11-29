import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from pedidos import api
from pedidos.interpreter import Intent


def run_no_io(coroutine):
    """Run these endpoint functions directly; they perform no awaits or I/O."""
    with pytest.raises(StopIteration) as result:
        coroutine.send(None)
    return result.value.value


class FakeCatalog:
    productos = {}
    sinonimos = {}
    escalas = []
    historial = []
    clientes = {"C1": {"saldo_pendiente": 0, "limite_credito": 1000, "dias_visita": ["lunes"]}}


class FakeInterpreter:
    def __init__(self, catalog):
        self.degraded = False

    def parse(self, messages):
        return Intent(contiene_pedido=False), {"model": "test-double", "source": "test"}


def test_request_validation_and_unknown_client():
    with pytest.raises(ValidationError):
        api.PedidoRequest.model_validate({"cliente_id": "C1", "mensajes": []})
    api.app.state.catalog = FakeCatalog()
    api.app.state.interpreter = FakeInterpreter(api.app.state.catalog)
    request = api.PedidoRequest.model_validate({"cliente_id": "C404", "fecha_hora": "2026-11-28T10:00:00", "mensajes": ["hola"]})
    with pytest.raises(HTTPException) as error:
        run_no_io(api.interpretar(request))
    assert error.value.status_code == 404


def test_order_api_and_health_work_without_mlflow(monkeypatch):
    monkeypatch.delenv("MLFLOW_TRACKING_URI", raising=False)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    api.app.state.catalog = FakeCatalog()
    api.app.state.interpreter = FakeInterpreter(api.app.state.catalog)
    health = run_no_io(api.health())
    request = api.PedidoRequest.model_validate({"cliente_id": "C1", "fecha_hora": "2026-11-28T10:00:00", "mensajes": ["gracias"]})
    response = run_no_io(api.interpretar(request))
    assert health["mlflow"] == "no_configurado"
    assert response["estado"] == "fuera_de_alcance"
    assert response["fecha_entrega"] is None
