from __future__ import annotations

import argparse
import json
import os
import re
import statistics
import time
from pathlib import Path
from datetime import datetime
from decimal import Decimal
from typing import Any, Callable

from dotenv import load_dotenv

from pedidos.catalog import Catalog
from pedidos.interpreter import Interpreter, heuristic_parse
from pedidos.rules import build_order
from pedidos.tracing import flush_traces, safe_span, safe_trace_id

load_dotenv()


def evaluate(source: Path, output: Path, data_dir: str, use_llm: bool = False, catalog: Catalog | None = None, interpret: Callable | None = None) -> dict:
    catalog = catalog or Catalog.load(data_dir)
    interpreter = Interpreter(catalog) if use_llm else None
    cases = [json.loads(line) for line in source.read_text(encoding="utf-8").splitlines() if line.strip()]
    exact = 0
    latencies = []
    rows = []
    costs: list[float] = []
    model_name = "heuristic"
    for case in cases:
        request = case.get("entrada", case)
        with safe_span("evaluacion.interpretar_caso", "CHAIN", experiment_name="lab3-pedidos-evaluacion") as trace:
            if trace:
                trace.set_inputs({"case_id": case.get("id"), "message_count": len(request["mensajes"]), "message_lengths": [len(message) for message in request["mensajes"]]})
            started = time.perf_counter()
            if interpret:
                intent, model_name, usage = interpret(request["mensajes"])
            elif interpreter:
                intent, metadata = interpreter.parse(request["mensajes"])
                model_name = metadata["model"]
                usage = getattr(interpreter, "last_usage", None)
            else:
                intent = heuristic_parse(request["mensajes"], catalog)
                model_name = "heuristic"
                usage = None
            actual = build_order(intent, request["cliente_id"], datetime.fromisoformat(request["fecha_hora"]), catalog)
            latencies.append((time.perf_counter() - started) * 1000)
            if trace:
                trace.set_attributes({"model": model_name})
                trace.set_outputs({"state": actual["estado"], "total": actual["total"], "line_items": [{"sku": item["sku"], "quantity": item["cantidad"]} for item in actual["lineas"]], "pending_reasons": actual["motivos_revision"]})
        expected = case.get("esperado", {})
        keys = ("estado", "lineas", "total", "fecha_entrega", "sustituciones", "pendientes", "motivos_revision")
        match = all(_equivalent(actual.get(key), expected.get(key)) for key in keys)
        exact += int(match)
        if usage and usage.get("cost_usd") is not None:
            costs.append(float(usage["cost_usd"]))
        trace_id = safe_trace_id()
        rows.append({"id": case.get("id"), "exact_match": match, "trace_id": trace_id, "expected": expected, "actual": actual})
        print(f"Caso {len(rows)}/{len(cases)}: {'exacto' if match else 'diferente'}", flush=True)
    summary = {
        "source": str(source),
        "evaluated_at": datetime.now().astimezone().isoformat(),
        "cases": len(cases),
        "exact_matches": exact,
        "exact_accuracy": exact / max(1, len(cases)),
        "mean_latency_ms": statistics.mean(latencies) if latencies else 0,
        "model": model_name if cases else "unknown",
        "cost_usd": sum(costs) if costs and len(costs) == len(cases) else None,
        "cost_cases": len(costs),
        "traced_cases": sum(row["trace_id"] is not None for row in rows),
        "rows": rows,
    }
    flush_traces()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    try:
        import mlflow
        mlflow.set_tracking_uri(os.getenv("MLFLOW_TRACKING_URI", "http://localhost:5000"))
        mlflow.set_experiment(os.getenv("MLFLOW_EXPERIMENT_NAME", "lab3-pedidos-evaluacion"))
        with mlflow.start_run():
            mlflow.log_params({"model": summary["model"], "dataset": source.name})
            metrics = {"exact_accuracy": summary["exact_accuracy"], "mean_latency_ms": summary["mean_latency_ms"]}
            if summary["cost_usd"] is not None:
                metrics["cost_usd"] = summary["cost_usd"]
            mlflow.log_metrics(metrics)
            mlflow.log_artifact(str(output))
    except Exception:
        pass
    return summary


def _equivalent(actual, expected) -> bool:
    """JSON reference comparison tolerant of 3 versus 3.0, but not money drift."""
    if isinstance(actual, dict) and isinstance(expected, dict):
        return actual.keys() == expected.keys() and all(_equivalent(actual[k], expected[k]) for k in actual)
    if isinstance(actual, list) and isinstance(expected, list):
        return len(actual) == len(expected) and all(_equivalent(a, e) for a, e in zip(actual, expected))
    if isinstance(actual, (int, float)) and not isinstance(actual, bool) and isinstance(expected, (int, float)) and not isinstance(expected, bool):
        return Decimal(str(actual)) == Decimal(str(expected))
    return actual == expected


def main() -> None:
    parser = argparse.ArgumentParser(description="Evalúa mensajes JSONL en modo determinista offline")
    parser.add_argument("source", type=Path)
    parser.add_argument("--output", type=Path, default=Path("evidencia/evaluacion.json"))
    parser.add_argument("--data-dir", default=os.getenv("DATA_DIR", "../lab3/datos"))
    parser.add_argument("--llm", action="store_true", help="Invoca el modelo ORDER_MODEL remoto; requiere credenciales")
    parser.add_argument("--compare", action="store_true", help="Compara Claude Haiku 5.5 y Gemini 3.5 Flash")
    args = parser.parse_args()
    if args.compare:
        for model in ("anthropic/claude-haiku-5.5", "google/gemini-3.5-flash"):
            os.environ["ORDER_MODEL"] = model
            output = args.output.with_name(f"{args.output.stem}_{re.sub(r'[^a-z0-9]+', '_', model.lower()).strip('_')}{args.output.suffix or '.json'}")
            result = evaluate(args.source, output, args.data_dir, use_llm=True)
            print(json.dumps({k: v for k, v in result.items() if k != "rows"}, ensure_ascii=False, indent=2))
        return
    result = evaluate(args.source, args.output, args.data_dir, args.llm)
    print(json.dumps({k: v for k, v in result.items() if k != "rows"}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
