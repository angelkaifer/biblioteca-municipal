"""Pago: recibo de una multa pagada. Inmutable: un recibo no se edita, se anula con otro."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from . import limites
from .socios import Socio
from .utilidades import formatear_euros, redondear
from .validaciones import validar_decimal, validar_fecha, validar_texto, validar_tipo


@dataclass(frozen=True, slots=True)
class Pago:
    """Recibo del pago de una multa.

    Args:
        socio: Socio que paga.
        importe: Cantidad pagada; mínimo 0,01 €, se redondea a céntimos.
        fecha: Día del pago.
        concepto: Descripción del pago (p. ej. "Pago de multas").

    Raises:
        TypeError: Si algún campo no es del tipo esperado.
        ValueError: Si el importe es menor de 0,01 € o el concepto está vacío.
    """

    socio: Socio
    importe: Decimal
    fecha: date
    concepto: str

    def __post_init__(self) -> None:
        validar_tipo(self.socio, Socio, "El socio")
        importe = validar_decimal(self.importe, "El importe", minimo=Decimal("0.01"))
        object.__setattr__(self, "importe", redondear(importe))
        validar_fecha(self.fecha, "La fecha")
        object.__setattr__(self, "concepto", validar_texto(self.concepto, "El concepto", limites.CONCEPTO))

    def __str__(self) -> str:
        """Devuelve el recibo en una línea.

        Returns:
            Texto "fecha · socio · importe · concepto".
        """
        return (
            f"{self.fecha:%d/%m/%Y} · {self.socio.nombre_completo} · {formatear_euros(self.importe)} · {self.concepto}"
        )
