from __future__ import annotations

from datetime import datetime
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator


class PedidoRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    cliente_id: str = Field(min_length=1, max_length=40)
    fecha_hora: datetime
    mensajes: list[str] = Field(min_length=1, max_length=30)

    @field_validator("mensajes")
    @classmethod
    def validar_mensajes(cls, mensajes: list[str]) -> list[str]:
        if any(not m.strip() or len(m) > 5000 for m in mensajes):
            raise ValueError("Cada mensaje debe tener entre 1 y 5000 caracteres")
        return [m.strip() for m in mensajes]

    @field_validator("cliente_id")
    @classmethod
    def limpiar_cliente_id(cls, cliente_id: str) -> str:
        value = cliente_id.strip()
        if not value:
            raise ValueError("cliente_id no puede estar vacío")
        return value


class LineaPedido(BaseModel):
    sku: str
    cantidad: int = Field(gt=0)
    precio_unitario: float = Field(ge=0)
    descuento_pct: float = Field(ge=0, le=100)
    subtotal: float = Field(ge=0)


class Pendiente(BaseModel):
    motivo: Literal["producto_ambiguo", "producto_no_existe", "cantidad_no_convertible", "agotado_sin_sustituto"]
    texto: str
    opciones: list[str] = Field(default_factory=list)


class Sustitucion(BaseModel):
    sku_solicitado: str
    sku_entregado: str
    cantidad: int = Field(gt=0)


class PedidoResponse(BaseModel):
    estado: Literal["confirmado", "requiere_revision", "fuera_de_alcance"]
    lineas: list[LineaPedido]
    total: float = Field(ge=0)
    fecha_entrega: str | None
    sustituciones: list[Sustitucion]
    pendientes: list[Pendiente]
    motivos_revision: list[Literal["producto_ambiguo", "producto_no_existe", "cantidad_no_convertible", "agotado_sin_sustituto", "credito_excedido"]]
    confirmacion: str
    latencia_ms: float | None = Field(default=None, ge=0)
