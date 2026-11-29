from __future__ import annotations

import logging
import os
import time
from contextlib import asynccontextmanager
from zoneinfo import ZoneInfo
from urllib.request import Request, urlopen

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException

from .catalog import Catalog
from .interpreter import Interpreter
from .rules import build_order
from .schemas import PedidoRequest, PedidoResponse
from .tracing import safe_span, safe_trace_id

load_dotenv()

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        data_dir = os.getenv("DATA_DIR", "../lab3/datos")
        app.state.catalog = Catalog.load(data_dir)
        app.state.interpreter = Interpreter(app.state.catalog)
        app.state.catalog_error = None
        logger.info("Catálogo cargado (%s productos, %s clientes)", len(app.state.catalog.productos), len(app.state.catalog.clientes))
    except Exception as exc:
        app.state.catalog = None
        app.state.interpreter = None
        app.state.catalog_error = type(exc).__name__
        logger.exception("No se pudo cargar el catálogo")
    yield


app = FastAPI(title="NovaDistribuidora · API de pedidos", version="1.0.0", lifespan=lifespan)


@app.get("/health")
async def health():
    catalog = getattr(app.state, "catalog", None)
    interpreter = getattr(app.state, "interpreter", None)
    mlflow_status = "desconocido"
    if not os.getenv("MLFLOW_TRACKING_URI"):
        mlflow_status = "no_configurado"
    else:
        try:
            tracking_uri = os.getenv("MLFLOW_TRACKING_URI").rstrip("/")
            probe = Request(
                f"{tracking_uri}/api/2.0/mlflow/experiments/search",
                data=b'{"max_results":1}',
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urlopen(probe, timeout=2):
                pass
            mlflow_status = "disponible"
        except Exception:
            mlflow_status = "degradado"
    model_configured = bool(os.getenv("OPENROUTER_API_KEY"))
    fallback_enabled = os.getenv("ALLOW_HEURISTIC_FALLBACK", "false").lower() == "true"
    interpretation_status = "disponible" if model_configured else ("heuristica" if fallback_enabled else "respaldo_seguro")
    degraded = catalog is None or mlflow_status == "degradado" or not model_configured or (interpreter is not None and interpreter.degraded)
    return {"status": "degradado" if degraded else "ok", "catalogo": "disponible" if catalog else "degradado", "mlflow": mlflow_status, "interpretacion": interpretation_status, "detalle": getattr(app.state, "catalog_error", None)}


@app.post("/v1/pedidos/interpretar", response_model=PedidoResponse)
async def interpretar(request: PedidoRequest):
    catalog: Catalog | None = getattr(app.state, "catalog", None)
    interpreter: Interpreter | None = getattr(app.state, "interpreter", None)
    if catalog is None or interpreter is None:
        raise HTTPException(status_code=503, detail="El catálogo no está disponible")
    if request.cliente_id not in catalog.clientes:
        raise HTTPException(status_code=404, detail={"error": "cliente_no_encontrado", "cliente_id": request.cliente_id})
    received = request.fecha_hora
    if received.tzinfo is not None:
        received = received.astimezone(ZoneInfo("America/Guatemala")).replace(tzinfo=None)
    started = time.perf_counter()
    try:
        with safe_span("pedido.interpretar", "CHAIN") as trace:
            if trace:
                # Keep customer content and identifiers out of telemetry.
                trace.set_inputs({"message_count": len(request.mensajes), "message_lengths": [len(message) for message in request.mensajes]})
            with safe_span("pedido.extraer_intencion", "LLM") as extraction:
                intent, metadata = interpreter.parse(request.mensajes)
                if extraction:
                    extraction.set_attributes({"model": metadata["model"], "source": metadata["source"]})
                    extraction.set_outputs({"contains_order": intent.contiene_pedido, "items": [{"sku": item.sku, "quantity": item.cantidad, "action": item.accion, "correction": item.correccion} for item in intent.items]})
            with safe_span("pedido.aplicar_politicas", "TOOL") as policy:
                result = build_order(intent, request.cliente_id, received, catalog)
                if policy:
                    policy.set_outputs({"state": result["estado"], "total": result["total"], "line_items": [{"sku": item["sku"], "quantity": item["cantidad"]} for item in result["lineas"]], "pending_reasons": result["motivos_revision"]})
            if trace:
                trace.set_outputs({"state": result["estado"], "total": result["total"], "line_count": len(result["lineas"]), "pending_reasons": result["motivos_revision"]})
    except Exception as exc:
        logger.exception("No fue posible interpretar el pedido")
        raise HTTPException(status_code=503, detail="Servicio de interpretación no disponible") from exc
    trace_id = safe_trace_id()
    if trace_id:
        logger.info("MLflow trace captured: %s", trace_id)
    result["latencia_ms"] = round((time.perf_counter() - started) * 1000, 2)
    if os.getenv("MLFLOW_TRACKING_URI"):
        try:
            import mlflow
            mlflow.set_tracking_uri(os.getenv("MLFLOW_TRACKING_URI"))
            mlflow.set_experiment(os.getenv("MLFLOW_EXPERIMENT_NAME", "lab3-pedidos"))
            with mlflow.start_run():
                mlflow.log_params({"model": metadata["model"], "source": metadata["source"]})
                mlflow.log_metrics({"latency_ms": result["latencia_ms"], "order_total": result["total"], "pending_count": len(result["pendientes"])})
                mlflow.set_tag("order_state", result["estado"])
        except Exception as exc:
            logger.info("Trazabilidad MLflow degradada: %s", type(exc).__name__)
    return result
