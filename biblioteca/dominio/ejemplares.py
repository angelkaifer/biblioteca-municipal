"""Ejemplar: cada copia física de una obra. Es lo que se presta, se daña o se pierde.

Si un ejemplar está prestado o apartado lo sabe la Biblioteca (una sola fuente de verdad);
el ejemplar solo guarda lo que es suyo: estado físico, sección, signatura y valor.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from enum import Enum

from . import limites
from .entidad import Editable
from .obras import Obra
from .secciones import Seccion
from .utilidades import fecha_o_hoy, redondear
from .validaciones import validar_decimal, validar_entero, validar_texto, validar_tipo


class EstadoFisico(Enum):
    """Ordenados de mejor a peor: el valor sirve para comparar (un ejemplar no mejora al usarse)."""

    NUEVO = 4
    BUENO = 3
    DESGASTADO = 2
    DANADO = 1

    @property
    def etiqueta(self) -> str:
        """Nombre del estado para mostrar al usuario (p. ej. "Dañado")."""
        return {4: "Nuevo", 3: "Bueno", 2: "Desgastado", 1: "Dañado"}[self.value]


class Ejemplar(Editable):
    """Copia física de una obra, identificada por su código de barras.

    Args:
        codigo_barras: Código pegado en la copia; se guarda en mayúsculas.
        obra: Obra de la que es copia.
        seccion: Sección de la biblioteca en la que se coloca.
        signatura: Parte propia de la copia en el tejuelo (p. ej. "CER qui": autor y título).
        estado_fisico: Estado de conservación. Por defecto, BUENO.
        solo_sala: True si solo se consulta en sala y no se presta.
        fecha_alta: Día de alta en el catálogo. Por defecto, hoy.
        valor_reposicion: Coste de reponer la copia. Por defecto, el del tipo de obra.

    Raises:
        TypeError: Si algún argumento no es del tipo esperado.
        ValueError: Si el código o la signatura están vacíos, la signatura es demasiado
            larga o el valor de reposición es menor de 0,01 €.
    """

    CAMPOS_EDITABLES = frozenset({"seccion", "signatura", "estado_fisico", "solo_sala", "valor_reposicion"})

    def __init__(
        self,
        codigo_barras: str,
        obra: Obra,
        seccion: Seccion,
        signatura: str,
        *,
        estado_fisico: EstadoFisico = EstadoFisico.BUENO,
        solo_sala: bool = False,
        fecha_alta: date | None = None,
        valor_reposicion: Decimal | None = None,
    ) -> None:
        # Código y obra son la identidad del ejemplar: de solo lectura.
        self._codigo_barras = validar_texto(codigo_barras, "El código de barras", limites.CODIGO_BARRAS).upper()
        self._obra = validar_tipo(obra, Obra, "La obra")
        self.seccion = seccion
        self.signatura = signatura
        self.estado_fisico = estado_fisico
        self.solo_sala = solo_sala
        self._fecha_alta = fecha_o_hoy(fecha_alta)
        # None = valor por defecto del tipo de obra.
        self.valor_reposicion = obra.valor_reposicion_por_defecto if valor_reposicion is None else valor_reposicion
        self._de_baja = False

    @property
    def codigo_barras(self) -> str:
        """Código de barras, en mayúsculas. Solo lectura."""
        return self._codigo_barras

    @property
    def obra(self) -> Obra:
        """Obra de la que es copia. Solo lectura."""
        return self._obra

    @property
    def seccion(self) -> Seccion:
        """Sección en la que se coloca. Que esté activa lo comprueba la Biblioteca al darla
        de alta o moverla (una copia antigua puede seguir en una sección ya retirada).

        Raises:
            TypeError: Si se asigna algo que no es una Seccion.
        """
        return self._seccion

    @seccion.setter
    def seccion(self, valor: Seccion) -> None:
        self._seccion = validar_tipo(valor, Seccion, "La sección")

    @property
    def signatura(self) -> str:
        """Parte propia de la copia en el tejuelo (p. ej. "CER qui").

        Raises:
            TypeError: Si se asigna algo que no es texto.
            ValueError: Si se asigna un texto vacío o demasiado largo.
        """
        return self._signatura

    @signatura.setter
    def signatura(self, valor: str) -> None:
        self._signatura = validar_texto(valor, "La signatura", limites.SIGNATURA)

    @property
    def ubicacion(self) -> str:
        """Dónde buscarla: código de la sección y signatura (p. ej. "N CER qui"). Se calcula."""
        return f"{self._seccion.codigo} {self._signatura}"

    @property
    def estado_fisico(self) -> EstadoFisico:
        """Estado de conservación de la copia.

        Raises:
            TypeError: Si se asigna algo que no es un EstadoFisico.
        """
        return self._estado_fisico

    @estado_fisico.setter
    def estado_fisico(self, valor: EstadoFisico) -> None:
        self._estado_fisico = validar_tipo(valor, EstadoFisico, "El estado físico")

    @property
    def solo_sala(self) -> bool:
        """True si la copia solo se consulta en sala.

        Raises:
            TypeError: Si se asigna algo que no es bool.
        """
        return self._solo_sala

    @solo_sala.setter
    def solo_sala(self, valor: bool) -> None:
        self._solo_sala = validar_tipo(valor, bool, "Solo sala")

    @property
    def fecha_alta(self) -> date:
        """Día de alta en el catálogo. Solo lectura."""
        return self._fecha_alta

    @property
    def valor_reposicion(self) -> Decimal:
        """Coste de reponer esta copia. Es el tope de la multa de cada préstamo.

        Raises:
            TypeError: Si se asigna algo que no es un número.
            ValueError: Si se asigna un valor menor de 0,01 €.
        """
        return self._valor_reposicion

    @valor_reposicion.setter
    def valor_reposicion(self, valor: Decimal) -> None:
        # Mayor que 0: un tope de 0 € anularía cualquier multa.
        self._valor_reposicion = redondear(
            validar_decimal(valor, "El valor de reposición", minimo=Decimal("0.01"))
        )

    @property
    def de_baja(self) -> bool:
        """True si la copia se ha perdido o retirado. Solo lectura: ver `dar_de_baja`."""
        return self._de_baja

    def dar_de_baja(self) -> None:
        """Perdido o retirado. Irreversible: sigue en el histórico, pero ya no se presta."""
        self._de_baja = True

    def motivo_no_prestable(self) -> str | None:
        """Explica por qué esta copia no puede salir de la biblioteca.

        Returns:
            El motivo (baja, solo sala o dañada), o None si puede prestarse.
        """
        if self._de_baja:
            return f"El ejemplar {self.codigo_barras} está dado de baja"
        if self._solo_sala:
            return f"El ejemplar {self.codigo_barras} es solo para consulta en sala"
        if self._estado_fisico is EstadoFisico.DANADO:
            return f"El ejemplar {self.codigo_barras} está dañado"
        return None

    @property
    def prestable(self) -> bool:
        """True si la copia puede prestarse (ver `motivo_no_prestable`)."""
        return self.motivo_no_prestable() is None

    # Tarifa por tipo de obra (polimorfismo), tope por ejemplar.
    def calcular_multa(self, dias_retraso: int) -> Decimal:
        """Calcula la multa por devolver esta copia con retraso.

        Args:
            dias_retraso: Días de retraso, 0 o más.

        Returns:
            Tarifa diaria de la obra por los días, con tope en el valor de reposición.

        Raises:
            TypeError: Si `dias_retraso` no es un entero.
            ValueError: Si `dias_retraso` es negativo.
        """
        dias_retraso = validar_entero(dias_retraso, "Los días de retraso", minimo=0)
        return redondear(min(self._obra.multa_diaria * dias_retraso, self._valor_reposicion))

    def __str__(self) -> str:
        return f"{self.obra.titulo} [{self.codigo_barras}]"

    def __repr__(self) -> str:
        return f"Ejemplar({self.codigo_barras!r}, obra={self.obra.titulo!r})"
