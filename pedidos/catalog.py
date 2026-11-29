from __future__ import annotations

import os
import re
import unicodedata
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

import pandas as pd


def normalizar(value: Any) -> str:
    value = unicodedata.normalize("NFKD", str(value).lower())
    value = "".join(c for c in value if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", " ", value).strip()


def _bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"true", "1", "si", "sí"}


def _pick(row: dict[str, Any], *names: str, default: Any = None) -> Any:
    normalized = {normalizar(k).replace(" ", "_"): v for k, v in row.items()}
    for name in names:
        key = normalizar(name).replace(" ", "_")
        if key in normalized and not _is_missing(normalized[key]):
            return normalized[key]
    return default


def _is_missing(value: Any) -> bool:
    try:
        marker = pd.isna(value)
        if isinstance(marker, bool) or marker.__class__.__name__ == "bool_":
            return bool(marker)
        return False
    except (TypeError, ValueError):
        # pandas may return an array-like marker for list cells; those are valid
        # values, not a scalar null marker.
        return False


def _json_value(value: Any) -> Any:
    if not isinstance(value, str):
        return value
    import json
    try:
        return json.loads(value)
    except ValueError:
        return value


@dataclass
class Catalog:
    productos: dict[str, dict[str, Any]]
    sinonimos: dict[str, list[str]]
    escalas: list[dict[str, Any]]
    clientes: dict[str, dict[str, Any]]
    historial: list[dict[str, Any]]

    @classmethod
    def load(cls, data_dir: str | Path | None = None) -> "Catalog":
        root = Path(data_dir or os.getenv("DATA_DIR", "../lab3/datos")).expanduser()
        if not root.is_absolute():
            root = (Path.cwd() / root).resolve()
        required = ("productos", "sinonimos", "precios_escala", "clientes", "historial_pedidos")
        frames: dict[str, list[dict[str, Any]]] = {}
        for name in required:
            path = root / f"{name}.parquet"
            if not path.is_file():
                raise FileNotFoundError(f"Falta el archivo de datos: {path}")
            frames[name] = pd.read_parquet(path).to_dict(orient="records")

        productos: dict[str, dict[str, Any]] = {}
        aliases: dict[str, list[str]] = {}
        for raw in frames["productos"]:
            sku = str(_pick(raw, "sku", "producto_id", "codigo_sku", "codigo", "id_producto", default="")).strip()
            if not sku:
                continue
            p = {
                "sku": sku,
                "nombre": str(_pick(raw, "nombre", "producto", "descripcion", "nombre_producto", "producto_nombre", default=sku)),
                "categoria": str(_pick(raw, "categoria", "categoría", default="")),
                "unidad_venta": str(_pick(raw, "unidad_venta", "unidad", "presentacion_venta", "presentacion", default="unidad")),
                "unidades_por_empaque": int(float(_pick(raw, "unidades_por_empaque", "unidades_por_presentacion", "unidades_empaque", "unidades_por_unidad_venta", "unidades_por_venta", "unidades_por_paquete", "contenido_empaque", default=1) or 1)),
                "precio": float(_pick(raw, "precio", "precio_unitario", "precio_venta", "precio_q", default=0) or 0),
                "disponible": _bool(_pick(raw, "disponible", "en_stock", "stock_disponible", "activo", default=True)),
                "sustituto_sku": str(_pick(raw, "sustituto_sku", "sku_sustituto", default="") or "").strip(),
            }
            if isinstance(raw.get("disponible"), str) and raw["disponible"].strip().lower() in {"false", "0", "no", "agotado", "sin stock"}:
                p["disponible"] = False
            elif isinstance(raw.get("disponible"), str) and raw["disponible"].strip().lower() in {"true", "1", "si", "sí", "disponible"}:
                p["disponible"] = True
            if p["precio"] <= 0 or p["unidades_por_empaque"] <= 0:
                raise ValueError(f"Producto {sku} tiene precio o unidades_por_empaque inválido")
            productos[sku] = p
            aliases.setdefault(normalizar(p["nombre"]), []).append(sku)
            aliases.setdefault(normalizar(sku), []).append(sku)
        product_names = {normalizar(p["nombre"]): sku for sku, p in productos.items()}
        for raw in frames["sinonimos"]:
            # Support either (alias, sku) rows or one JSON/list of aliases per product.
            sku = str(_pick(raw, "sku", "producto_sku", "sku_producto", "producto_id", "codigo_sku", default="")).strip()
            if sku not in productos:
                target_name = normalizar(_pick(raw, "producto", "nombre_producto", "nombre_oficial", "descripcion", default=""))
                sku = product_names.get(target_name, "")
            raw_aliases = _pick(raw, "sinonimo", "sinónimo", "alias", "nombre_alternativo", "aliases", "sinonimos", "termino", "nombre_comercial", default=None)
            if raw_aliases is None:
                raw_aliases = _pick(raw, "producto", "nombre_producto", "nombre", "texto", default="")
            if isinstance(raw_aliases, str):
                try:
                    import json
                    parsed = json.loads(raw_aliases)
                    raw_aliases = parsed if isinstance(parsed, list) else [raw_aliases]
                except (ValueError, TypeError):
                    raw_aliases = [x.strip() for x in re.split(r"[,;|]", raw_aliases) if x.strip()]
            if sku in productos and isinstance(raw_aliases, (list, tuple, set)):
                for alias in raw_aliases:
                    if str(alias).strip():
                        aliases.setdefault(normalizar(alias), []).append(sku)

        clientes: dict[str, dict[str, Any]] = {}
        for raw in frames["clientes"]:
            cid = str(_pick(raw, "cliente_id", "id_cliente", "codigo_cliente", "id", default="")).strip()
            if not cid:
                continue
            days = _pick(raw, "dias_visita", "días_visita", "dias de visita", "dias_visita_ruta", "dia_visita", "dias_reparto", default=[])
            if isinstance(days, str):
                parsed_days = _json_value(days)
                if isinstance(parsed_days, (list, tuple, set)):
                    days = parsed_days
                else:
                    days = [x.strip() for x in re.split(r"[,;/| ]+", days) if x.strip()]
            if not isinstance(days, (list, tuple, set)):
                days = [days]
            clientes[cid] = {
                "saldo_pendiente": float(_pick(raw, "saldo_pendiente", "saldo", "deuda", default=0) or 0),
                "limite_credito": float(_pick(raw, "limite_credito", "límite_crédito", "credito_maximo", "limite_credito_q", default=0) or 0),
                "dias_visita": [str(d).strip() for d in days if str(d).strip()],
            }

        if not productos or not clientes:
            raise ValueError("Los Parquet de productos y clientes deben contener filas")

        return cls(
            productos=productos,
            sinonimos={k: sorted(set(v)) for k, v in aliases.items()},
            escalas=frames["precios_escala"],
            clientes=clientes,
            historial=frames["historial_pedidos"],
        )

    @property
    def skus(self) -> set[str]:
        return set(self.productos)

    def model_catalog(self) -> list[dict[str, Any]]:
        """Minimal trusted reference context for product name resolution."""
        aliases_by_sku: dict[str, list[str]] = {sku: [] for sku in self.productos}
        for alias, skus in self.sinonimos.items():
            for sku in skus:
                if sku in aliases_by_sku and alias != normalizar(self.productos[sku]["nombre"]):
                    aliases_by_sku[sku].append(alias)
        return [
            {
                "sku": sku,
                "nombre": product["nombre"],
                "categoria": product["categoria"],
                "unidad_venta": product["unidad_venta"],
                "unidades_por_empaque": product["unidades_por_empaque"],
                "sinonimos": sorted(set(aliases_by_sku[sku])),
                "disponible": product["disponible"],
                "sustituto_sku": product["sustituto_sku"] or None,
            }
            for sku, product in sorted(self.productos.items())
        ]

    def find_matches(self, phrase: str) -> list[str]:
        q = normalizar(phrase)
        exact = self.sinonimos.get(q)
        if exact:
            return exact
        # A distinctive complete alias inside a larger phrase is a stronger
        # signal than fuzzy overlap (e.g. "aceite girasol" vs "aceite").
        contained = [(len(alias), skus) for alias, skus in self.sinonimos.items() if len(alias) >= 4 and re.search(rf"\b{re.escape(alias)}\b", q)]
        if contained:
            longest = max(size for size, _ in contained)
            return sorted({sku for size, skus in contained if size == longest for sku in skus})
        matches: set[str] = set()
        for alias, skus in self.sinonimos.items():
            if len(alias) >= 4 and (alias in q or q in alias):
                matches.update(skus)
        # Prefer aliases with the greatest shared text when matching noisy messages.
        if matches:
            return sorted(matches)
        qt = set(q.split())
        scored = []
        for alias, skus in self.sinonimos.items():
            at = set(alias.split())
            overlap = len(qt & at)
            if overlap and overlap / max(1, len(at)) >= 0.7:
                scored.append((overlap / max(1, len(at)), skus))
        if scored:
            best = max(score for score, _ in scored)
            return sorted({sku for score, skus in scored if score == best for sku in skus})
        fuzzy = []
        for alias, skus in self.sinonimos.items():
            if len(alias) >= 5:
                score = SequenceMatcher(None, q, alias).ratio()
                if score >= 0.78:
                    fuzzy.append((score, skus))
        if fuzzy:
            best = max(score for score, _ in fuzzy)
            return sorted({sku for score, skus in fuzzy if score >= best - 0.03 for sku in skus})
        return []

    def discount(self, product: dict[str, Any], quantity: int) -> float:
        candidates = []
        for raw in self.escalas:
            category = str(_pick(raw, "categoria", "categoría", default=""))
            minimum = int(float(_pick(raw, "cantidad_minima", "minimo", "mínimo", "desde", "unidades_minimas", "cantidad_min", "cantidad_desde", "cantidad_minima_unidades", "min_cantidad", default=0) or 0))
            pct = float(_pick(raw, "descuento_pct", "porcentaje_descuento", "descuento", "porcentaje", "porcentaje_descuento_pct", "descuento_porcentaje", "pct_descuento", default=0) or 0)
            if normalizar(category) == normalizar(product["categoria"]) and quantity >= minimum:
                candidates.append(pct)
        return max(candidates, default=0.0)

    def last_delivered(self, client_id: str) -> list[dict[str, Any]]:
        candidates = []
        for raw in self.historial:
            cid = str(_pick(raw, "cliente_id", "id_cliente", "codigo_cliente", default="")).strip()
            status = normalizar(_pick(raw, "estado", "status", "estado_pedido", default=""))
            if cid == client_id and status == "entregado":
                candidates.append(raw)
        if not candidates:
            return []
        candidates.sort(key=lambda r: str(_pick(r, "fecha", "fecha_pedido", "fecha_hora", "fecha_entrega", default="")))
        row = candidates[-1]
        # Some published data stores one delivered order per SKU row rather
        # than a nested line list. Collect all rows sharing this order ID/date.
        lines = _pick(row, "lineas", "líneas", "productos", "items", "detalle", default=[])
        if isinstance(lines, str):
            lines = _json_value(lines)
        result = []
        if isinstance(lines, list):
            for line in lines:
                if isinstance(line, dict):
                    sku = str(_pick(line, "sku", "producto_sku", "codigo_sku", "producto_id", default=""))
                    qty = _pick(line, "cantidad", "quantity", default=0)
                    if sku in self.productos and int(float(qty or 0)) > 0:
                        result.append({"sku": sku, "cantidad": int(float(qty))})
        if not result:
            order_id = _pick(row, "pedido_id", "id_pedido", "orden_id", default=None)
            order_date = _pick(row, "fecha", "fecha_pedido", "fecha_hora", default=None)
            rows = [r for r in candidates if (order_id is not None and _pick(r, "pedido_id", "id_pedido", "orden_id", default=None) == order_id) or (order_id is None and _pick(r, "fecha", "fecha_pedido", "fecha_hora", default=None) == order_date)]
            for current in rows:
                sku = str(_pick(current, "sku", "producto_sku", "codigo_sku", "producto_id", default=""))
                qty = _pick(current, "cantidad", "quantity", default=0)
                if sku in self.productos and int(float(qty or 0)) > 0:
                    result.append({"sku": sku, "cantidad": int(float(qty))})
        return result
