"""Best-effort MLflow spans that never make order handling depend on MLflow."""

from __future__ import annotations

import logging
import os
import threading
import time
from contextlib import nullcontext
from typing import Any

logger = logging.getLogger(__name__)
_configured: tuple[str, str] | None = None
_configure_lock = threading.Lock()
_retry_after: dict[tuple[str, str], float] = {}


def _configure(experiment_name: str | None = None) -> Any | None:
    global _configured
    uri = os.getenv("MLFLOW_TRACKING_URI", "").strip()
    experiment = experiment_name or os.getenv("MLFLOW_EXPERIMENT_NAME", "lab3-pedidos")
    if not uri:
        return None
    target = (uri, experiment)
    try:
        import mlflow

        if time.monotonic() < _retry_after.get(target, 0):
            return None
        if _configured != target:
            with _configure_lock:
                if _configured != target:
                    mlflow.set_tracking_uri(uri)
                    mlflow.set_experiment(experiment_name=experiment)
                    _configured = target
        return mlflow
    except Exception as exc:
        _retry_after[target] = time.monotonic() + 5
        logger.info("Trazas MLflow no disponibles: %s", type(exc).__name__)
        return None


class _SafeSpan:
    """Suppress tracking failures while allowing application errors through."""

    def __init__(self, name: str, span_type: str, experiment_name: str | None):
        self.name = name
        self.span_type = span_type
        self.experiment_name = experiment_name
        self.context = None
        self.span = None

    def __enter__(self):
        mlflow = _configure(self.experiment_name)
        if mlflow is None:
            return None
        try:
            self.context = mlflow.start_span(name=self.name, span_type=self.span_type)
            self.span = self.context.__enter__()
            return self.span
        except Exception as exc:
            self.context = None
            uri = os.getenv("MLFLOW_TRACKING_URI", "").strip()
            experiment = self.experiment_name or os.getenv("MLFLOW_EXPERIMENT_NAME", "lab3-pedidos")
            _retry_after[(uri, experiment)] = time.monotonic() + 5
            logger.info("No se pudo iniciar span MLflow: %s", type(exc).__name__)
            return None

    def __exit__(self, exc_type, exc, traceback):
        if self.context is None:
            return False
        try:
            return self.context.__exit__(exc_type, exc, traceback)
        except Exception as tracking_exc:
            uri = os.getenv("MLFLOW_TRACKING_URI", "").strip()
            experiment = self.experiment_name or os.getenv("MLFLOW_EXPERIMENT_NAME", "lab3-pedidos")
            _retry_after[(uri, experiment)] = time.monotonic() + 5
            logger.info("No se pudo cerrar span MLflow: %s", type(tracking_exc).__name__)
            return False


def safe_span(name: str, span_type: str = "CHAIN", experiment_name: str | None = None):
    """Return an MLflow span context when configured, or a no-op context."""
    return _SafeSpan(name, span_type, experiment_name) if os.getenv("MLFLOW_TRACKING_URI") else nullcontext(None)


def safe_trace_id() -> str | None:
    if not os.getenv("MLFLOW_TRACKING_URI"):
        return None
    try:
        import mlflow

        return mlflow.get_last_active_trace_id()
    except Exception:
        return None


def flush_traces() -> None:
    mlflow = _configure()
    if mlflow is None:
        return
    try:
        mlflow.flush_trace_async_logging()
    except Exception as exc:
        logger.info("No se pudieron vaciar las trazas MLflow: %s", type(exc).__name__)


def safe_log_metrics(
    params: dict[str, Any],
    metrics: dict[str, float],
    tags: dict[str, str] | None = None,
    artifact: str | None = None,
    experiment_name: str | None = None,
) -> None:
    """Log a run when tracking is healthy; skip during the short outage cooldown."""
    mlflow = _configure(experiment_name)
    if mlflow is None:
        return
    try:
        with mlflow.start_run():
            if params:
                mlflow.log_params(params)
            if metrics:
                mlflow.log_metrics(metrics)
            if tags:
                mlflow.set_tags(tags)
            if artifact:
                mlflow.log_artifact(artifact)
    except Exception as exc:
        uri = os.getenv("MLFLOW_TRACKING_URI", "").strip()
        experiment = experiment_name or os.getenv("MLFLOW_EXPERIMENT_NAME", "lab3-pedidos")
        _retry_after[(uri, experiment)] = time.monotonic() + 5
        logger.info("No se pudo registrar run MLflow: %s", type(exc).__name__)
