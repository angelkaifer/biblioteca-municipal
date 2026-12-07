"""Registro de auditoría: quién cambió qué y cuándo (solo administradores)."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from ...aplicacion.auditoria import ServicioAuditoria
from ...aplicacion.paginacion import LIMITE_MAXIMO, LIMITE_POR_DEFECTO
from ...dominio.auditoria import FiltroAuditoria
from ...dominio.utilidades import ZONA_HORARIA
from ..dependencias import Administrador, UoW
from ..esquemas.auditoria import ApunteSalida
from ..esquemas.comunes import PaginaSalida, errores

router = APIRouter(prefix="/auditoria", tags=["Auditoría"])


def servicio_auditoria(uow: UoW) -> ServicioAuditoria:
    """Consulta del registro sobre la unidad de trabajo de la petición."""
    return ServicioAuditoria(uow)


def _inicio(dia: date | None) -> datetime | None:
    """Primer instante de un día de la biblioteca."""
    return None if dia is None else datetime.combine(dia, time(), ZONA_HORARIA)


@router.get("", response_model=PaginaSalida[ApunteSalida], responses=errores(401, 403, 422))
def listar(
    servicio: Annotated[ServicioAuditoria, Depends(servicio_auditoria)],
    _: Administrador,
    cuenta: Annotated[int | None, Query(ge=1, description="Solo las de esta cuenta")] = None,
    ruta: Annotated[str | None, Query(min_length=1, max_length=200,
                                      description="Texto de la ruta (p. ej. anonimizar o /personal)")] = None,
    desde_dia: Annotated[date | None, Query(description="Desde este día (incluido)")] = None,
    hasta_dia: Annotated[date | None, Query(description="Hasta este día (incluido)")] = None,
    solo_hechos: bool = False,
    limite: Annotated[int, Query(ge=1, le=LIMITE_MAXIMO)] = LIMITE_POR_DEFECTO,
    desde: Annotated[int, Query(ge=0)] = 0,
) -> PaginaSalida[ApunteSalida]:
    """Apuntes del registro, el más reciente primero. Los días son de la zona horaria de la biblioteca."""
    filtro = FiltroAuditoria(cuenta, ruta, _inicio(desde_dia),
                             _inicio(None if hasta_dia is None else hasta_dia + timedelta(days=1)), solo_hechos)
    pagina = servicio.pagina(filtro, desde, limite)
    nombres = servicio.nombres(pagina.elementos)
    return PaginaSalida.desde_pagina(pagina, lambda a: ApunteSalida.desde(a, nombres))
