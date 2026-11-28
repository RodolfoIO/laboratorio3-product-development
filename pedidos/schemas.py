from __future__ import annotations

from datetime import datetime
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


class LineaPedido(BaseModel):
    sku: str
    cantidad: int = Field(gt=0)
    precio_unitario: float = Field(ge=0)
    descuento_pct: float = Field(ge=0, le=100)
    subtotal: float = Field(ge=0)


class Pendiente(BaseModel):
    motivo: str
    texto: str
    opciones: list[str] = Field(default_factory=list)


class Sustitucion(BaseModel):
    sku_solicitado: str
    sku_entregado: str
    cantidad: int = Field(gt=0)


class PedidoResponse(BaseModel):
    estado: str
    lineas: list[LineaPedido]
    total: float = Field(ge=0)
    fecha_entrega: str | None
    sustituciones: list[Sustitucion]
    pendientes: list[Pendiente]
    motivos_revision: list[str]
    confirmacion: str
    latencia_ms: float | None = Field(default=None, ge=0)
