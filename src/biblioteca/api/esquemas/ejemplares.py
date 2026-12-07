"""Esquemas de ejemplares (copias físicas)."""

from __future__ import annotations

from datetime import date
from typing import Any, Callable

from pydantic import Field

from ...aplicacion.servicio import SituacionEjemplar
from ...dominio import limites
from ...dominio.ejemplares import Ejemplar, EstadoFisico
from ...dominio.prestamos import Prestamo
from ...dominio.secciones import Seccion
from .comunes import Dinero, Esquema, nombres
from .operacion import AvisoSalida, PrestadoSalida
from .secciones import SeccionResumen


class EjemplarCrear(Esquema):
    """Alta de una copia de una obra ya catalogada."""

    codigo_barras: str = Field(max_length=limites.CODIGO_BARRAS, examples=["QJ-0003"])
    obra_id: int
    seccion: str = Field(max_length=limites.CODIGO_SECCION, examples=["N"], description="Código de una sección activa")
    signatura: str = Field(max_length=limites.SIGNATURA, examples=["CER qui"])
    estado_fisico: nombres(EstadoFisico) = "BUENO"  # type: ignore[valid-type]
    solo_sala: bool = False
    valor_reposicion: Dinero | None = Field(None, description="Por defecto, el del tipo de obra")


class EjemplarCambios(Esquema):
    """Cambios de una copia: solo se envía lo que cambia. Moverla es enviar otra `seccion`."""

    seccion: str | None = Field(None, max_length=limites.CODIGO_SECCION, description="Código de una sección activa")
    signatura: str | None = Field(None, max_length=limites.SIGNATURA)
    estado_fisico: nombres(EstadoFisico) | None = None  # type: ignore[valid-type]
    solo_sala: bool | None = None
    valor_reposicion: Dinero | None = None

    def a_cambios(self, secciones: Callable[[str], Seccion]) -> dict[str, Any]:
        """Cambios enviados, con tipos del dominio.

        Args:
            secciones: Busca una sección por código (lanza NoEncontrado si no existe).

        Returns:
            Campo -> valor nuevo.
        """
        cambios = self.model_dump(exclude_unset=True)
        if cambios.get("seccion") is not None:
            cambios["seccion"] = secciones(cambios["seccion"])
        if cambios.get("estado_fisico") is not None:
            cambios["estado_fisico"] = EstadoFisico[cambios["estado_fisico"]]
        return cambios


class EjemplarPublico(Esquema):
    """Lo que ve cualquiera en el catálogo (quiosco, web): dónde está y si está libre."""

    codigo_barras: str
    obra_id: int
    ubicacion: str = Field(description="Código de la sección y signatura, como en el tejuelo")
    seccion: SeccionResumen
    signatura: str
    solo_sala: bool
    situacion: nombres(SituacionEjemplar)  # type: ignore[valid-type]
    situacion_texto: str = Field(description="La situación explicada para mostrar en pantalla")

    @classmethod
    def desde(cls, ejemplar: Ejemplar, situacion: SituacionEjemplar) -> EjemplarPublico:
        """Construye la vista pública de una copia.

        Args:
            ejemplar: Copia del dominio.
            situacion: Su situación calculada por la Biblioteca.

        Returns:
            El esquema.
        """
        return cls(**_publicos(ejemplar, situacion))


class EjemplarSalida(EjemplarPublico):
    """Ficha completa de una copia, para el personal: con quién la tiene o para quién está apartada."""

    titulo: str
    estado_fisico: nombres(EstadoFisico)  # type: ignore[valid-type]
    valor_reposicion: Dinero
    fecha_alta: date
    de_baja: bool
    prestamo: PrestadoSalida | None = Field(None, description="Préstamo abierto, si está prestada")
    aviso: AvisoSalida | None = Field(None, description="Aviso pendiente, si está apartada")

    @classmethod
    def desde(
        cls,
        ejemplar: Ejemplar,
        situacion: SituacionEjemplar,
        prestamo: Prestamo | None = None,
        aviso: AvisoSalida | None = None,
    ) -> EjemplarSalida:
        """Construye la ficha completa de una copia.

        Args:
            ejemplar: Copia del dominio.
            situacion: Su situación calculada por la Biblioteca.
            prestamo: Su préstamo abierto, si lo tiene.
            aviso: Su aviso pendiente, ya convertido, si lo tiene.

        Returns:
            El esquema.
        """
        return cls(
            **_publicos(ejemplar, situacion),
            titulo=ejemplar.obra.titulo,
            estado_fisico=ejemplar.estado_fisico.name,
            valor_reposicion=ejemplar.valor_reposicion,
            fecha_alta=ejemplar.fecha_alta,
            de_baja=ejemplar.de_baja,
            prestamo=None if prestamo is None else PrestadoSalida.desde(prestamo),
            aviso=aviso,
        )


def _publicos(ejemplar: Ejemplar, situacion: SituacionEjemplar) -> dict[str, Any]:
    """Campos comunes a la vista pública y a la ficha completa."""
    return {
        "codigo_barras": ejemplar.codigo_barras,
        "obra_id": ejemplar.obra.id,
        "ubicacion": ejemplar.ubicacion,
        "seccion": SeccionResumen.desde(ejemplar.seccion),
        "signatura": ejemplar.signatura,
        "solo_sala": ejemplar.solo_sala,
        "situacion": situacion.name,
        "situacion_texto": situacion.value,
    }
