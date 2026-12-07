"""Secciones de la biblioteca: consulta pública y gestión por el personal."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query, status

from ...aplicacion.servicio import Biblioteca
from ...dominio.secciones import Seccion
from ..dependencias import (
    Bib,
    Bibliotecario,
    CuentaOpcional,
    LimitePublico,
    bibliotecario,
    cuenta_actual,
    cuenta_de_sesion,
)
from ..esquemas.comunes import errores
from ..esquemas.secciones import SeccionCambios, SeccionCrear, SeccionSalida

router = APIRouter(prefix="/secciones", tags=["Catálogo"])


def _salida(biblioteca: Biblioteca, seccion: Seccion) -> SeccionSalida:
    """Salida para el personal, con el número de copias."""
    return SeccionSalida.desde(seccion, biblioteca.copias_por_seccion().get(seccion.codigo, 0))


@router.get("", response_model=list[SeccionSalida], dependencies=[LimitePublico], responses=errores(401, 403))
def listar_secciones(
    biblioteca: Bib,
    cuenta: CuentaOpcional,
    todas: Annotated[bool, Query(description="Incluir las retiradas y el número de copias (solo personal)")] = False,
) -> list[SeccionSalida]:
    """Secciones activas en su orden: para el quiosco y los desplegables. El personal puede pedirlas todas."""
    if not todas:
        return [SeccionSalida.desde(s) for s in biblioteca.secciones()]
    bibliotecario(cuenta_actual(cuenta_de_sesion(cuenta)))
    copias = biblioteca.copias_por_seccion()
    return [SeccionSalida.desde(s, copias.get(s.codigo, 0)) for s in biblioteca.secciones(incluir_retiradas=True)]


@router.post("", response_model=SeccionSalida, status_code=status.HTTP_201_CREATED,
             responses=errores(401, 403, 409, 422))
def crear_seccion(datos: SeccionCrear, biblioteca: Bib, _: Bibliotecario) -> SeccionSalida:
    """Dar de alta una sección. Un código que ya existe da 409."""
    seccion = datos.a_dominio()
    biblioteca.agregar_seccion(seccion)
    return SeccionSalida.desde(seccion, 0)


@router.patch("/{codigo}", response_model=SeccionSalida, responses=errores(401, 403, 404, 422))
def cambiar_seccion(codigo: str, datos: SeccionCambios, biblioteca: Bib, _: Bibliotecario) -> SeccionSalida:
    """Cambiar nombre, planta, lugar u orden. Todas sus copias lo muestran al momento."""
    seccion = biblioteca.modificar_seccion(biblioteca.obtener_seccion(codigo), **datos.a_cambios())
    return _salida(biblioteca, seccion)


@router.post("/{codigo}/retirar", response_model=SeccionSalida, responses=errores(401, 403, 404, 409))
def retirar_seccion(codigo: str, biblioteca: Bib, _: Bibliotecario) -> SeccionSalida:
    """Retirar una sección sin copias (409 si aún tiene). No se borra."""
    return _salida(biblioteca, biblioteca.retirar_seccion(biblioteca.obtener_seccion(codigo)))


@router.post("/{codigo}/reactivar", response_model=SeccionSalida, responses=errores(401, 403, 404, 409))
def reactivar_seccion(codigo: str, biblioteca: Bib, _: Bibliotecario) -> SeccionSalida:
    """Volver a activar una sección retirada."""
    return _salida(biblioteca, biblioteca.reactivar_seccion(biblioteca.obtener_seccion(codigo)))
