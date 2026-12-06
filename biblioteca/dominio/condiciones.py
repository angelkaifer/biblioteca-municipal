"""Condiciones de préstamo de cada socio y la política que las decide.

La Biblioteca no lee el límite de préstamos del tipo de socio directamente: pregunta a una
política "¿qué condiciones tiene este socio hoy?". Hoy la política es la de siempre (por
tipo de socio); un plan de membresía podrá sustituirla o envolverla para sumar beneficios
sin cambiar préstamos, reservas ni la API.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Protocol, runtime_checkable

from .socios import Socio
from .validaciones import validar_entero, validar_texto

# Avisos de reserva: margen razonable para pagar o devolver sin bloquear la cola.
DIAS_PARA_RECOGER = 3


@dataclass(frozen=True, slots=True)
class Condiciones:
    """Lo que un socio puede hacer hoy. Objeto de valor: se calcula, no se guarda.

    Args:
        limite_prestamos: Préstamos abiertos a la vez.
        renovaciones: Renovaciones por préstamo. Hoy 0 o 1: el préstamo guarda si se renovó,
            no cuántas veces (admitir más exige guardar un contador).
        dias_para_recoger: Días que se guarda una copia apartada para el socio.
        motivo: De dónde salen, para explicar un rechazo (p. ej. "socio adulto").

    Raises:
        TypeError: Si algún dato no es del tipo esperado.
        ValueError: Si algún número está fuera de rango o el motivo está vacío.
    """

    limite_prestamos: int
    renovaciones: int
    dias_para_recoger: int
    motivo: str

    def __post_init__(self) -> None:
        validar_entero(self.limite_prestamos, "El límite de préstamos", minimo=0)
        validar_entero(self.renovaciones, "Las renovaciones", minimo=0, maximo=1)
        validar_entero(self.dias_para_recoger, "Los días para recoger", minimo=1)
        object.__setattr__(self, "motivo", validar_texto(self.motivo, "El motivo"))


@runtime_checkable
class PoliticaSocio(Protocol):
    """Decide las condiciones de un socio en una fecha."""

    def condiciones(self, socio: Socio, fecha: date) -> Condiciones:
        """Condiciones del socio ese día.

        Args:
            socio: Socio.
            fecha: Día de la operación (la edad, y en el futuro el nivel, dependen de ella).

        Returns:
            Sus condiciones.
        """
        ...


class PoliticaPorTipo:
    """La regla de siempre: el límite depende del tipo de socio (por edad); una renovación."""

    def condiciones(self, socio: Socio, fecha: date) -> Condiciones:
        """Ver PoliticaSocio.condiciones."""
        tipo = socio.tipo(fecha)
        return Condiciones(limite_prestamos=tipo.limite_prestamos, renovaciones=1,
                           dias_para_recoger=DIAS_PARA_RECOGER, motivo=f"socio {tipo.etiqueta.lower()}")
