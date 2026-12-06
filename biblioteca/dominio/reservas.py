"""Aviso de reserva: un ejemplar apartado para un socio que todavía no puede llevárselo.

Cuando se devuelve un ejemplar de una obra con lista de espera y el primero de la cola
no puede llevárselo (multas, límite, carnet...), no pierde el turno: la Biblioteca le
aparta esa copia y le deja este aviso. Decide si lo resuelve y acepta, o si renuncia.
Si no decide antes de la fecha límite, el aviso caduca.
"""

from __future__ import annotations

from datetime import date, timedelta

from . import limites
from .condiciones import DIAS_PARA_RECOGER
from .ejemplares import Ejemplar
from .socios import Socio
from .utilidades import fecha_o_hoy
from .validaciones import validar_entero, validar_fecha, validar_texto, validar_tipo


class AvisoReserva:
    """Ejemplar apartado para un socio, pendiente de su decisión. Inmutable.

    Args:
        ejemplar: Copia apartada.
        socio: Socio al que se le aparta.
        fecha: Día en que se aparta; el plazo para decidir cuenta desde aquí.
        motivo: Por qué no pudo llevárselo al quedar libre.
        dias_para_decidir: Días que se le guarda (los fija la política del socio).

    Raises:
        TypeError: Si algún argumento no es del tipo esperado.
        ValueError: Si el motivo está vacío o los días no son al menos 1.
    """

    __slots__ = ("_ejemplar", "_socio", "_fecha", "_fecha_limite", "_motivo")

    def __init__(self, ejemplar: Ejemplar, socio: Socio, fecha: date, motivo: str, *,
                 dias_para_decidir: int = DIAS_PARA_RECOGER) -> None:
        self._ejemplar = validar_tipo(ejemplar, Ejemplar, "El ejemplar")
        self._socio = validar_tipo(socio, Socio, "El socio")
        self._fecha = fecha_o_hoy(fecha)
        dias = validar_entero(dias_para_decidir, "Los días para decidir", minimo=1)
        self._fecha_limite = self._fecha + timedelta(days=dias)
        self._motivo = validar_texto(motivo, "El motivo", limites.MOTIVO)

    @classmethod
    def restaurar(cls, ejemplar: Ejemplar, socio: Socio, fecha: date, motivo: str, *,
                  fecha_limite: date) -> AvisoReserva:
        """Reconstruye un aviso guardado, con la fecha límite que se le dio entonces.

        Args:
            ejemplar: Copia apartada.
            socio: Socio del aviso.
            fecha: Día en que se apartó.
            motivo: Por qué no pudo llevársela.
            fecha_limite: Último día para aceptar.

        Returns:
            El aviso reconstruido.

        Raises:
            TypeError: Si algún dato no es del tipo esperado.
            ValueError: Si el motivo está vacío o la fecha límite es anterior al aviso.
        """
        aviso = cls(ejemplar, socio, fecha, motivo)
        fecha_limite = validar_fecha(fecha_limite, "La fecha límite")
        if fecha_limite < aviso._fecha:
            raise ValueError("La fecha límite no puede ser anterior al aviso")
        aviso._fecha_limite = fecha_limite
        return aviso

    @property
    def ejemplar(self) -> Ejemplar:
        """Copia apartada."""
        return self._ejemplar

    @property
    def socio(self) -> Socio:
        """Socio que debe decidir."""
        return self._socio

    @property
    def fecha(self) -> date:
        """Día en que se apartó la copia."""
        return self._fecha

    @property
    def fecha_limite(self) -> date:
        """Último día para aceptar. Al día siguiente el aviso caduca."""
        return self._fecha_limite

    @property
    def motivo(self) -> str:
        """Por qué no pudo llevárselo cuando quedó libre."""
        return self._motivo

    def caducado(self, fecha: date | None = None) -> bool:
        """Indica si ya pasó el plazo para aceptar.

        Args:
            fecha: Día de referencia. Por defecto, hoy en Madrid.

        Returns:
            True si `fecha` es posterior a la fecha límite.

        Raises:
            TypeError: Si `fecha` no es una fecha.
        """
        return fecha_o_hoy(fecha) > self._fecha_limite

    def __str__(self) -> str:
        return (
            f"Aviso para {self._socio.nombre_completo}: {self._ejemplar} está apartado "
            f"hasta el {self._fecha_limite:%d/%m/%Y}. No se presta aún porque: {self._motivo}. "
            f"Resuélvelo y acepta, o renuncia."
        )
