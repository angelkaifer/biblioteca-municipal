"""Condiciones de préstamo de cada socio y la política que las decide.

La Biblioteca no lee el límite de préstamos del tipo de socio directamente: pregunta a una
política "¿qué condiciones tiene este socio hoy?". La base es la de siempre (por tipo de
socio); el plan de fidelidad la envuelve para sumar los beneficios de su nivel
(ver fidelidad.PoliticaFidelidad) sin cambiar préstamos, reservas ni la API.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Protocol, runtime_checkable

from .prestamos import MAX_RENOVACIONES
from .socios import Socio
from .validaciones import validar_entero, validar_texto

# Tope de días extra para recoger: el plazo total sigue siendo corto para no frenar la cola.
MAX_DIAS_EXTRA_RECOGER = 7


@dataclass(frozen=True, slots=True)
class Condiciones:
    """Lo que un socio puede hacer hoy. Objeto de valor: se calcula, no se guarda.

    Args:
        limite_prestamos: Préstamos abiertos a la vez.
        renovaciones: Renovaciones por préstamo (0 a 5).
        motivo: De dónde salen, para explicar un rechazo (p. ej. "socio adulto").
        dias_extra_recoger: Días que se suman al plazo para recoger una copia apartada
            tras aceptarla (0 a 7).
        nivel: Nivel del plan de fidelidad cuyos beneficios incluyen, o None si no incluyen ninguno.

    Raises:
        TypeError: Si algún dato no es del tipo esperado.
        ValueError: Si algún número está fuera de rango o el motivo está vacío.
    """

    limite_prestamos: int
    renovaciones: int
    motivo: str
    dias_extra_recoger: int = 0
    nivel: str | None = None

    def __post_init__(self) -> None:
        validar_entero(self.limite_prestamos, "El límite de préstamos", minimo=0)
        validar_entero(self.renovaciones, "Las renovaciones", minimo=0, maximo=MAX_RENOVACIONES)
        validar_entero(self.dias_extra_recoger, "Los días extra para recoger", minimo=0, maximo=MAX_DIAS_EXTRA_RECOGER)
        if self.nivel is not None:
            object.__setattr__(self, "nivel", validar_texto(self.nivel, "El nivel"))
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
        return Condiciones(
            limite_prestamos=tipo.limite_prestamos, renovaciones=1, motivo=f"socio {tipo.etiqueta.lower()}"
        )
