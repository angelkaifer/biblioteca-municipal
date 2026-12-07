"""Consulta del registro de auditoría (los apuntes los escribe la capa de transporte)."""

from __future__ import annotations

from ..dominio.auditoria import ApunteAuditoria, FiltroAuditoria
from ..dominio.validaciones import validar_tipo
from .paginacion import LIMITE_POR_DEFECTO, Pagina, validar_pagina
from .puertos import UnidadDeTrabajo


class ServicioAuditoria:
    """Lectura del registro de auditoría.

    Args:
        uow: Almacén de datos.

    Raises:
        TypeError: Si `uow` no es una unidad de trabajo.
    """

    def __init__(self, uow: UnidadDeTrabajo) -> None:
        self._uow = validar_tipo(uow, UnidadDeTrabajo, "La unidad de trabajo")

    def pagina(
        self, filtro: FiltroAuditoria | None = None, desde: int = 0, limite: int = LIMITE_POR_DEFECTO
    ) -> Pagina[ApunteAuditoria]:
        """Una página de apuntes, el más reciente primero.

        Args:
            filtro: Qué apuntes. Por defecto, todos.
            desde: Cuántos saltar.
            limite: Tamaño de la página.

        Returns:
            La página.

        Raises:
            TypeError: Si el filtro no es un FiltroAuditoria o `desde`/`limite` no son enteros.
            ValueError: Si `desde` o `limite` están fuera de rango.
        """
        filtro = validar_tipo(filtro or FiltroAuditoria(), FiltroAuditoria, "El filtro")
        desde, limite = validar_pagina(desde, limite)
        return Pagina(
            self._uow.auditoria.listar(filtro, desde, limite), self._uow.auditoria.contar(filtro), desde, limite
        )

    def nombres(self, apuntes: tuple[ApunteAuditoria, ...]) -> dict[int, str]:
        """Cómo llamar a cada cuenta de unos apuntes: el nombre del personal o «Socio nº …».

        Args:
            apuntes: Apuntes de una página.

        Returns:
            Id de cuenta -> nombre. Las cuentas que ya no existen (p. ej. de un socio anonimizado)
            no aparecen.
        """
        nombres: dict[int, str] = {}
        for id_cuenta in {a.cuenta_id for a in apuntes if a.cuenta_id is not None}:
            cuenta = self._uow.cuentas.obtener(id_cuenta)
            if cuenta is not None:
                socio = cuenta.socio
                nombres[id_cuenta] = (
                    f"Socio nº {socio.numero_carnet}" if socio is not None else cuenta.nombre or cuenta.email
                )
        return nombres
