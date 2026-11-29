from __future__ import annotations

import re
from datetime import date, datetime, time, timedelta
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from .catalog import Catalog, normalizar
from .interpreter import Intent

WEEKDAYS = {
    "lunes": 0, "martes": 1, "miercoles": 2, "jueves": 3,
    "viernes": 4, "sabado": 5, "domingo": 6,
}


def money(value: float | int | Decimal) -> float:
    return float(Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def _day_index(day: Any) -> int | None:
    s = normalizar(day)
    for name, idx in WEEKDAYS.items():
        if s == name or s.startswith(name):
            return idx
    try:
        n = int(s)
        if 1 <= n <= 7:
            return (n - 1) % 7
    except ValueError:
        pass
    return None


def delivery_date(received: datetime, visit_days: list[Any]) -> date | None:
    if not visit_days:
        return None
    effective = received.date() + (timedelta(days=1) if received.time() >= time(14, 0) else timedelta())
    indices = {_day_index(x) for x in visit_days}
    indices.discard(None)
    if not indices:
        return None
    for offset in range(8):
        candidate = effective + timedelta(days=offset)
        if candidate.weekday() in indices:
            return candidate
    return None


def _pending(reason: str, text: str, options: list[str] | None = None) -> dict[str, Any]:
    return {"motivo": reason, "texto": text, "opciones": options or []}


def _excluded(item: Any, terms: list[str], catalog: Catalog) -> bool:
    text = normalizar(item.texto)
    for term in terms:
        normalized = normalizar(term)
        if not normalized:
            continue
        if normalized == text:
            return True
        excluded_skus = set(catalog.find_matches(term))
        item_skus = set(catalog.find_matches(item.texto))
        if excluded_skus and item_skus:
            if excluded_skus.intersection(item_skus):
                return True
            continue
    return False


def _requested_sku(item: Any, catalog: Catalog) -> tuple[str | None, list[str]]:
    if item.sku and item.sku in catalog.skus:
        matches = catalog.find_matches(item.texto)
        if len(matches) > 1:
            return None, matches
        if len(matches) == 1 and item.sku != matches[0]:
            return None, matches
        return item.sku, matches or [item.sku]
    matches = catalog.find_matches(item.texto)
    # A phrase containing a broad word such as "aceite" stays ambiguous even
    # if fuzzy matching found a single nearest alias.
    # An LLM's single guess is only accepted when its text also resolves to a
    # unique catalog alias. Contextual certainty cannot bypass the allow-list.
    if item.sku:
        if len(matches) > 1:
            return None, matches
        if len(matches) == 1 and item.sku != matches[0]:
            return None, matches
        return item.sku, matches or [item.sku]
    if len(matches) == 1:
        return matches[0], matches
    # Broad aliases must remain ambiguous even if the similarity matcher can
    # find a single nearest product.
    ambiguous_cues = {"aceite", "coca", "coca cola", "cocas", "jugo", "jugos", "papel higienico", "papel", "pasta", "cafe", "cafe altura", "naranjita", "naranjitas", "juguitos"}
    if normalizar(item.texto) in ambiguous_cues:
        # Resolve broad words only when the sentence carries a distinguishing
        # presentation or brand; option lists come from the alias map.
        matches = catalog.find_matches(item.texto)
        if len(matches) == 1:
            return matches[0], matches
        return None, matches
    broad_phrases = ("pasta", "aceite", "coca", "coca cola", "papel higienico", "papel", "naranjita", "jugo", "cafe")
    normalized_text = normalizar(item.texto)
    for cue in broad_phrases:
        if normalized_text.startswith(cue + " "):
            ambiguous = catalog.sinonimos.get(cue, [])
            if len(ambiguous) > 1:
                return None, ambiguous
    if any(normalizar(cue) in normalizar(item.texto) for cue in ("aceite", "coca", "coca cola", "jugo", "papel", "pasta", "cafe", "naranjita", "juguito")) and not matches:
        return None, catalog.find_matches(item.texto)
    return None, matches


def _canonical_pending_text(text: str, options: list[str], catalog: Catalog) -> str:
    normalized = normalizar(text)
    if "papel higien" in normalized:
        return "papel higiénico"
    if "naranjit" in normalized and len(options) > 1:
        return "naranjitas"
    if "coca" in normalized and len(options) > 1:
        return "cocas"
    if "aceite" in normalized and len(options) > 1:
        return "aceite"
    if normalized.startswith("pasta ") or normalized == "pasta":
        return "pasta"
    return text.strip()


def _history_add(intent: Intent, client_id: str, catalog: Catalog) -> list[Any]:
    if not intent.lo_de_siempre:
        return []
    lines = catalog.last_delivered(client_id)
    # A phrase with no last delivered order is resolved as an empty usual order.
    from .interpreter import IntentItem
    return [IntentItem(sku=line["sku"], cantidad=line["cantidad"], texto=catalog.productos[line["sku"]]["nombre"]) for line in lines]


def build_order(intent: Intent, client_id: str, received: datetime, catalog: Catalog) -> dict[str, Any]:
    if not intent.contiene_pedido:
        return {"estado": "fuera_de_alcance", "lineas": [], "total": 0.0, "fecha_entrega": None, "sustituciones": [], "pendientes": [], "motivos_revision": [], "confirmacion": "Con gusto. Si necesita hacer un pedido, envíenos los productos y cantidades."}

    quantities: dict[str, int] = {}
    substituted_quantities: dict[str, int] = {}
    pending: list[dict[str, Any]] = []
    excluded_terms = list(intent.excluir)
    excluded_terms.extend(item.texto for item in intent.items if getattr(item, "accion", "agregar") == "excluir")
    all_items = _history_add(intent, client_id, catalog) + list(intent.items)
    # Corrections replace all earlier mentions of that SKU, including those
    # inherited from the last delivered order. Repeated ordinary mentions sum.
    correction_skus: set[str] = set()
    for item in all_items:
        if getattr(item, "correccion", False):
            corrected, _ = _requested_sku(item, catalog)
            if corrected:
                correction_skus.add(corrected)

    for item in all_items:
        if getattr(item, "accion", "agregar") == "excluir":
            continue
        if _excluded(item, excluded_terms, catalog):
            continue
        if getattr(item, "accion", "agregar") == "pendiente":
            pending.append(_pending("producto_no_existe", item.texto))
            continue
        sku, options = _requested_sku(item, catalog)
        if not sku:
            reason = "producto_ambiguo" if options else "producto_no_existe"
            pending.append(_pending(reason, _canonical_pending_text(item.texto, options, catalog), options))
            continue
        product = catalog.productos[sku]
        qty = item.cantidad if item.cantidad is not None else 1
        if item.unidad_suelta is not None:
            units_per_pack = product["unidades_por_empaque"]
            # Some source catalogs describe a bundle inside a case (e.g. 24
            # bottles per case); legacy single-count SKUs default to one.
            if units_per_pack <= 0 or item.unidad_suelta % units_per_pack:
                pending.append(_pending("cantidad_no_convertible", item.texto, [sku]))
                continue
            qty = item.unidad_suelta // units_per_pack
        if qty <= 0:
            pending.append(_pending("cantidad_no_convertible", item.texto, [sku]))
            continue
        if not product["disponible"]:
            replacement_sku = product["sustituto_sku"]
            replacement = catalog.productos.get(replacement_sku)
            if replacement and replacement["disponible"]:
                if item.correccion:
                    previous_substitution_qty = substituted_quantities.get(sku, 0)
                    quantities.pop(sku, None)
                    substituted_quantities[sku] = qty
                    quantities[replacement_sku] = max(0, quantities.get(replacement_sku, 0) - previous_substitution_qty) + qty
                elif sku in correction_skus:
                    continue
                else:
                    substituted_quantities[sku] = substituted_quantities.get(sku, 0) + qty
                    quantities[replacement_sku] = quantities.get(replacement_sku, 0) + qty
            else:
                pending.append(_pending("agotado_sin_sustituto", product["nombre"], [sku]))
            continue
        if getattr(item, "correccion", False):
            quantities[sku] = qty
        else:
            if sku not in correction_skus:
                quantities[sku] = quantities.get(sku, 0) + qty

    lines: list[dict[str, Any]] = []
    substitutions: list[dict[str, Any]] = []
    for sku, qty in quantities.items():
        product = catalog.productos[sku]
        discount = catalog.discount(product, qty)
        subtotal = money(Decimal(qty) * Decimal(str(product["precio"])) * (Decimal(1) - Decimal(str(discount)) / Decimal(100)))
        lines.append({"sku": sku, "cantidad": qty, "precio_unitario": money(product["precio"]), "descuento_pct": discount, "subtotal": subtotal})
    for requested_sku, substituted_qty in substituted_quantities.items():
        delivered_sku = catalog.productos[requested_sku]["sustituto_sku"]
        if substituted_qty > 0:
            substitutions.append({"sku_solicitado": requested_sku, "sku_entregado": delivered_sku, "cantidad": substituted_qty})
    lines.sort(key=lambda x: x["sku"])
    total = money(sum((Decimal(str(line["subtotal"])) for line in lines), Decimal(0)))

    if not lines and not pending:
        return {"estado": "fuera_de_alcance", "lineas": [], "total": 0.0, "fecha_entrega": None, "sustituciones": [], "pendientes": [], "motivos_revision": [], "confirmacion": "Con gusto. Si necesita hacer un pedido, envíenos los productos y cantidades."}

    client = catalog.clientes[client_id]
    reasons = sorted({p["motivo"] for p in pending})
    if client["saldo_pendiente"] + total > client["limite_credito"]:
        reasons.append("credito_excedido")
    reasons = sorted(set(reasons))
    state = "requiere_revision" if reasons else "confirmado"
    delivery = delivery_date(received, client["dias_visita"])
    date_text = delivery.isoformat() if delivery else None
    if state == "requiere_revision":
        confirmation = "Recibimos su pedido. Un asesor revisará los productos pendientes o las condiciones de crédito y se lo confirmará."
    elif lines:
            confirmation = f"Su pedido quedó registrado. La entrega está prevista para el {delivery.strftime('%d/%m/%Y') if delivery else 'la próxima visita de ruta'}."
    else:
        confirmation = "No encontramos productos en el pedido. ¿Nos indica qué necesita?"
    return {"estado": state, "lineas": lines, "total": total, "fecha_entrega": date_text, "sustituciones": substitutions, "pendientes": pending, "motivos_revision": reasons, "confirmacion": confirmation}
