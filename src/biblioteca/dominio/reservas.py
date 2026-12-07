"""Turno de la lista de espera: una copia apartada para un socio y los plazos para decidir.

Cuando queda libre una copia de una obra con lista de espera, nunca se presta sola: se le
aparta al primero de la cola con un ``AvisoReserva`` y se le avisa. Tiene unos días para
aceptarla (desde el portal o en el mostrador); al aceptar, otros días para recogerla. El
préstamo empieza cuando el mostrador se la entrega, no antes: así no gasta días de préstamo
con el libro en la estantería. Si deja pasar un plazo, el aviso caduca y la copia pasa al
siguiente. Los plazos son datos de cada biblioteca (``AjustesReservas``).
"""

from __future__ import annotations

from datetime import date, timedelta

from .ejemplares import Ejemplar
from .entidad import Editable
from .errores import ReglaIncumplida
from .socios import Socio
from .utilidades import fecha_o_hoy
from .validaciones import validar_entero, validar_fecha, validar_opcional, validar_tipo

# Tope de cada plazo: más de dos semanas bloquea demasiado la cola.
MAX_DIAS_PLAZO = 14


class AjustesReservas(Editable):
    """Plazos de la lista de espera de una biblioteca.

    Raises:
        TypeError: Al asignar, si algún valor no es un entero.
        ValueError: Al asignar, si algún plazo no está entre 1 y 14 días.
    """

    CAMPOS_EDITABLES = frozenset({"dias_para_aceptar", "dias_para_recoger"})

    def __init__(self, dias_para_aceptar: int = 3, dias_para_recoger: int = 3) -> None:
        self.dias_para_aceptar = dias_para_aceptar
        self.dias_para_recoger = dias_para_recoger

    @property
    def dias_para_aceptar(self) -> int:
        """Días para aceptar la copia, contando el día en que le toca (3: hoy, mañana y pasado).

        Raises:
            TypeError: Si se asigna algo que no es un entero.
            ValueError: Si no está entre 1 y 14.
        """
        return self._dias_para_aceptar

    @dias_para_aceptar.setter
    def dias_para_aceptar(self, valor: int) -> None:
        self._dias_para_aceptar = validar_entero(valor, "Los días para aceptar", minimo=1, maximo=MAX_DIAS_PLAZO)

    @property
    def dias_para_recoger(self) -> int:
        """Días para recogerla tras aceptar, sin contar el día de la aceptación.

        Raises:
            TypeError: Si se asigna algo que no es un entero.
            ValueError: Si no está entre 1 y 14.
        """
        return self._dias_para_recoger

    @dias_para_recoger.setter
    def dias_para_recoger(self, valor: int) -> None:
        self._dias_para_recoger = validar_entero(valor, "Los días para recoger", minimo=1, maximo=MAX_DIAS_PLAZO)


class AvisoReserva:
    """Copia apartada para un socio al llegarle el turno. Inmutable.

    Tiene dos fases: por decidir (hasta ``fecha_limite`` para aceptar) y aceptada (hasta
    ``fecha_limite`` para recogerla). Aceptar devuelve un aviso nuevo; no es un préstamo.

    Args:
        ejemplar: Copia apartada.
        socio: Socio al que le toca.
        fecha: Día en que le toca: es el primero del plazo para aceptar.
        dias_para_aceptar: Días para aceptar, contando ``fecha``.

    Raises:
        TypeError: Si algún argumento no es del tipo esperado.
        ValueError: Si los días no son al menos 1.
    """

    __slots__ = ("_ejemplar", "_socio", "_fecha", "_fecha_limite", "_aceptado_el")

    def __init__(self, ejemplar: Ejemplar, socio: Socio, fecha: date, *, dias_para_aceptar: int) -> None:
        self._ejemplar = validar_tipo(ejemplar, Ejemplar, "El ejemplar")
        self._socio = validar_tipo(socio, Socio, "El socio")
        self._fecha = fecha_o_hoy(fecha)
        dias = validar_entero(dias_para_aceptar, "Los días para aceptar", minimo=1)
        # El día en que le toca cuenta: con 3 días, el último es pasado mañana.
        self._fecha_limite = self._fecha + timedelta(days=dias - 1)
        self._aceptado_el: date | None = None

    @classmethod
    def restaurar(
        cls, ejemplar: Ejemplar, socio: Socio, fecha: date, *, fecha_limite: date, aceptado_el: date | None = None
    ) -> AvisoReserva:
        """Reconstruye un aviso guardado, con los plazos que se le dieron entonces.

        Args:
            ejemplar: Copia apartada.
            socio: Socio del aviso.
            fecha: Día en que le tocó.
            fecha_limite: Último día para aceptar o, si ya aceptó, para recoger.
            aceptado_el: Día en que aceptó, o None si aún no ha decidido.

        Returns:
            El aviso reconstruido.

        Raises:
            TypeError: Si algún dato no es del tipo esperado.
            ValueError: Si las fechas no siguen el orden aviso <= aceptación <= límite.
        """
        aviso = cls(ejemplar, socio, fecha, dias_para_aceptar=1)
        fecha_limite = validar_fecha(fecha_limite, "La fecha límite")
        aceptado_el = validar_opcional(aceptado_el, validar_fecha, "La aceptación")
        if fecha_limite < aviso._fecha or (aceptado_el is not None and not aviso._fecha <= aceptado_el <= fecha_limite):
            raise ValueError("Las fechas del aviso deben ir en orden: aviso, aceptación y fecha límite")
        aviso._fecha_limite, aviso._aceptado_el = fecha_limite, aceptado_el
        return aviso

    @property
    def ejemplar(self) -> Ejemplar:
        """Copia apartada."""
        return self._ejemplar

    @property
    def socio(self) -> Socio:
        """Socio al que le toca."""
        return self._socio

    @property
    def fecha(self) -> date:
        """Día en que le tocó: el primero del plazo para aceptar."""
        return self._fecha

    @property
    def fecha_limite(self) -> date:
        """Último día del plazo en curso (aceptar o recoger). Al día siguiente caduca."""
        return self._fecha_limite

    @property
    def aceptado_el(self) -> date | None:
        """Día en que el socio aceptó, o None si aún no ha decidido."""
        return self._aceptado_el

    @property
    def aceptado(self) -> bool:
        """Indica si el socio ya dijo que la quiere (le falta recogerla)."""
        return self._aceptado_el is not None

    def caducado(self, fecha: date | None = None) -> bool:
        """Indica si ya pasó el plazo en curso.

        Args:
            fecha: Día de referencia. Por defecto, hoy en Madrid.

        Returns:
            True si `fecha` es posterior a la fecha límite.

        Raises:
            TypeError: Si `fecha` no es una fecha.
        """
        return fecha_o_hoy(fecha) > self._fecha_limite

    def dias_restantes(self, fecha: date | None = None) -> int:
        """Días que le quedan del plazo en curso, contando `fecha` (0 si ya caducó).

        Args:
            fecha: Día de referencia. Por defecto, hoy en Madrid.

        Returns:
            Días, contando hoy: el último día del plazo devuelve 1.

        Raises:
            TypeError: Si `fecha` no es una fecha.
        """
        return max(0, (self._fecha_limite - fecha_o_hoy(fecha)).days + 1)

    def aceptar(self, fecha: date, dias_para_recoger: int) -> AvisoReserva:
        """El socio dice que la quiere: empieza el plazo para recogerla.

        Args:
            fecha: Día de la aceptación.
            dias_para_recoger: Días para recogerla, sin contar el de hoy.

        Returns:
            Un aviso nuevo, aceptado, con la fecha límite para recoger.

        Raises:
            TypeError: Si algún argumento no es del tipo esperado.
            ValueError: Si ya estaba aceptado, la fecha es anterior al aviso, ya caducó
                o los días no son al menos 1.
        """
        fecha = validar_fecha(fecha, "La fecha de aceptación")
        dias = validar_entero(dias_para_recoger, "Los días para recoger", minimo=1)
        if self.aceptado:
            raise ReglaIncumplida(f"Ya aceptó {self._ejemplar}: puede recogerlo hasta el {self._fecha_limite:%d/%m/%Y}")
        if fecha < self._fecha:
            raise ReglaIncumplida("La aceptación no puede ser anterior al aviso")
        if self.caducado(fecha):
            raise ReglaIncumplida(f"El plazo para aceptar {self._ejemplar} acabó el {self._fecha_limite:%d/%m/%Y}")
        return AvisoReserva.restaurar(
            self._ejemplar, self._socio, self._fecha, fecha_limite=fecha + timedelta(days=dias), aceptado_el=fecha
        )

    def __str__(self) -> str:
        if self.aceptado:
            return (
                f"{self._ejemplar} apartado para {self._socio.nombre_completo}: aceptado el "
                f"{self._aceptado_el:%d/%m/%Y}, puede recogerlo hasta el {self._fecha_limite:%d/%m/%Y}"
            )
        return (
            f"{self._ejemplar} apartado para {self._socio.nombre_completo}: tiene hasta el "
            f"{self._fecha_limite:%d/%m/%Y} para aceptarlo"
        )
