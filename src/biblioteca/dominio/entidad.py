"""Piezas comunes de las entidades: id asignado por el almacén y edición atómica.

El id no lo inventa la clase: lo asigna el repositorio al guardar la entidad (en una base
de datos, la clave autoincremental). Hasta entonces vale None.
"""

from __future__ import annotations

from typing import Any, ClassVar

from .validaciones import validar_entero


class EntidadConId:
    """Base de las entidades con id asignado por el repositorio.

    Las subclases deben llamar a ``super().__init__()`` o fijar ``self._id = None``.
    """

    _id: int | None = None

    @property
    def id(self) -> int | None:
        """Identificador asignado al guardar, o None si aún no se ha guardado. Solo lectura."""
        return self._id

    @property
    def id_guardado(self) -> int:
        """Identificador de una entidad que ya está guardada.

        Para el código que solo trabaja con entidades leídas del almacén: evita arrastrar ``None``.

        Returns:
            El id asignado por el repositorio.

        Raises:
            ValueError: Si la entidad aún no se ha guardado.
        """
        if self._id is None:
            raise ValueError(f"{type(self).__name__} aún no se ha guardado: no tiene id")
        return self._id

    def asignar_id(self, valor: int) -> None:
        """Fija el identificador. Lo llama el repositorio al guardar, una sola vez.

        Args:
            valor: Identificador, 1 o más.

        Raises:
            TypeError: Si `valor` no es un entero.
            ValueError: Si es menor de 1 o la entidad ya tenía id.
        """
        valor = validar_entero(valor, "El id", minimo=1)
        if self._id is not None:
            raise ValueError(f"{type(self).__name__} ya tiene el id {self._id}")
        self._id = valor

    def quitar_id(self) -> None:
        """Vuelve a "sin guardar". Lo llama el almacén al deshacer la transacción del alta,
        para que el objeto pueda guardarse otra vez."""
        self._id = None

    def _prefijo_id(self) -> str:
        """Prefijo "[id] " para mostrar la entidad, vacío si aún no tiene id."""
        return "" if self._id is None else f"[{self._id}] "


class Editable:
    """Base de las entidades que se corrigen campo a campo (p. ej. desde un formulario).

    Cada subclase declara en CAMPOS_EDITABLES qué propiedades pueden cambiarse así. Lo
    que es identidad (ISBN, código de barras, documento) o solo cambia con reglas
    (estado del socio, multas) no está en la lista.
    """

    CAMPOS_EDITABLES: ClassVar[frozenset[str]] = frozenset()

    def editar(self, **cambios: Any) -> None:
        """Cambia varios campos a la vez. Atómico: si uno no es válido, no cambia ninguno.

        Args:
            **cambios: Nombre de la propiedad y valor nuevo.

        Raises:
            TypeError: Si algún valor no es del tipo esperado.
            ValueError: Si no hay cambios, algún campo no es editable o algún valor no es válido.
        """
        if not cambios:
            raise ValueError("No se ha indicado ningún cambio")
        prohibidos = sorted(set(cambios) - self.CAMPOS_EDITABLES)
        if prohibidos:
            raise ValueError(f"No se puede cambiar: {', '.join(prohibidos)}")
        # Cada propiedad valida al asignar; si una falla se vuelve a los valores anteriores.
        antes = {campo: getattr(self, campo) for campo in cambios}
        try:
            for campo, valor in cambios.items():
                setattr(self, campo, valor)
        except Exception:
            for campo, valor in antes.items():
                setattr(self, campo, valor)
            raise
