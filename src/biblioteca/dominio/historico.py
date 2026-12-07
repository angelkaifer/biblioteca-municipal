"""Histórico de préstamos inmutable, iterable y ordenable por retraso.

Es una foto: la Biblioteca crea uno nuevo en cada consulta, así nadie puede
añadir, quitar ni reordenar préstamos desde fuera.
"""

from __future__ import annotations

from datetime import date
from typing import Iterable, Iterator

from .prestamos import Prestamo
from .utilidades import fecha_o_hoy
from .validaciones import validar_tipo


class Historico:
    """Colección de solo lectura de préstamos, en orden de creación.

    Admite ``for``, ``len()``, índices, ``in`` y comparación con otro histórico o con una tupla.

    Args:
        prestamos: Préstamos que forman el histórico.

    Raises:
        TypeError: Si algún elemento no es un ``Prestamo``.
    """

    __slots__ = ("_prestamos",)  # Sin __dict__: no se pueden colgar atributos nuevos.
    _prestamos: tuple[Prestamo, ...]

    def __init__(self, prestamos: Iterable[Prestamo] = ()) -> None:
        # Tupla propia: el original puede seguir cambiando sin afectarnos.
        prestamos = tuple(validar_tipo(p, Prestamo, "Cada préstamo") for p in prestamos)
        object.__setattr__(self, "_prestamos", prestamos)

    # Inmutabilidad: cualquier asignación posterior falla.
    def __setattr__(self, nombre: str, valor: object) -> None:
        raise AttributeError("El histórico es inmutable")

    def __delattr__(self, nombre: str) -> None:
        raise AttributeError("El histórico es inmutable")

    # --- protocolo de colección ---
    def __iter__(self) -> Iterator[Prestamo]:
        return iter(self._prestamos)

    def __len__(self) -> int:
        return len(self._prestamos)

    def __getitem__(self, indice: int) -> Prestamo:
        return self._prestamos[indice]  # Un slice devuelve tupla: también inmutable.

    def __contains__(self, prestamo: object) -> bool:
        return prestamo in self._prestamos

    # Igualdad con otro histórico o con una tupla, para comparar fotos del estado.
    def __eq__(self, otro: object) -> bool:
        if isinstance(otro, Historico):
            return self._prestamos == otro._prestamos
        if isinstance(otro, tuple):
            return self._prestamos == otro
        return NotImplemented

    def __hash__(self) -> int:
        return hash(self._prestamos)

    # --- consultas ---
    def ordenado_por_retraso(self, fecha: date | None = None) -> tuple[Prestamo, ...]:
        """Ordena los préstamos de más a menos días de retraso.

        Los cerrados cuentan su retraso final; los abiertos, el que llevan a ``fecha``.
        Con el mismo retraso se respeta el orden de creación (``sorted`` es estable).

        Args:
            fecha: Fecha de referencia para los abiertos; ``None`` = hoy.

        Returns:
            Los préstamos ordenados.

        Raises:
            TypeError: Si la fecha no es ``date``.
        """
        fecha = fecha_o_hoy(fecha)
        return tuple(sorted(self._prestamos, key=lambda p: p.retraso(fecha), reverse=True))

    def con_retraso(self, fecha: date | None = None) -> tuple[Prestamo, ...]:
        """Filtra los préstamos con algún día de retraso, de más a menos.

        Args:
            fecha: Fecha de referencia para los abiertos; ``None`` = hoy.

        Returns:
            Solo los préstamos con retraso mayor que 0.

        Raises:
            TypeError: Si la fecha no es ``date``.
        """
        fecha = fecha_o_hoy(fecha)
        return tuple(p for p in self.ordenado_por_retraso(fecha) if p.retraso(fecha) > 0)

    def __repr__(self) -> str:
        return f"Historico({len(self)} préstamos)"
