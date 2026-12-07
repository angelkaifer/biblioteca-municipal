"""Comprobaciones comunes a los servicios que trabajan sobre la misma unidad de trabajo."""

from __future__ import annotations

from ..dominio.errores import NoEncontrado
from ..dominio.socios import Socio
from ..dominio.validaciones import validar_tipo
from .puertos import UnidadDeTrabajo


def socio_registrado(uow: UnidadDeTrabajo, socio: Socio) -> Socio:
    """Comprueba que el socio es el registrado con su id (el mismo objeto).

    Args:
        uow: Unidad de trabajo.
        socio: Socio.

    Returns:
        El socio.

    Raises:
        TypeError: Si no es un Socio.
        NoEncontrado: Si no está registrado.
    """
    validar_tipo(socio, Socio, "El socio")
    if socio.id is None or uow.socios.obtener(socio.id) is not socio:
        raise NoEncontrado(f"El socio {socio.nombre_completo} no está registrado")
    return socio
