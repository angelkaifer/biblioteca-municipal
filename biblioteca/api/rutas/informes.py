"""Informes del personal y estado del servicio."""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text

from ...dominio.utilidades import hoy
from ..ajustes import Ajustes
from ..dependencias import Bib, Bibliotecario, LimitePublico
from ..esquemas.comunes import errores
from ..esquemas.informes import BibliotecaSalida, DeudorSalida, ResumenSalida
from ..esquemas.operacion import PrestadoSalida

informes = APIRouter(prefix="/informes", tags=["Informes y salud"])
salud = APIRouter(tags=["Informes y salud"])


@informes.get("/prestados", response_model=list[PrestadoSalida], responses=errores(401, 403))
def prestados(biblioteca: Bib, _: Bibliotecario) -> list[PrestadoSalida]:
    """Copias prestadas ahora, primero las que vencen antes."""
    return [PrestadoSalida.desde(p) for p in biblioteca.prestados_por_vencimiento()]


@informes.get("/deudores", response_model=list[DeudorSalida], responses=errores(401, 403))
def deudores(biblioteca: Bib, _: Bibliotecario) -> list[DeudorSalida]:
    """Socios con deuda, de mayor a menor."""
    return [DeudorSalida.desde(s) for s in biblioteca.deudores()]


@informes.get("/resumen", response_model=ResumenSalida, responses=errores(401, 403))
def resumen(biblioteca: Bib, _: Bibliotecario) -> ResumenSalida:
    """Cargos generados, cobrados y pendientes de cobro."""
    cargos, cobrado = biblioteca.resumen_cargos()
    return ResumenSalida(cargos=cargos, cobrado=cobrado, pendiente=cargos - cobrado)


@salud.get("/biblioteca", response_model=BibliotecaSalida, dependencies=[LimitePublico])
def datos_biblioteca(request: Request) -> BibliotecaSalida:
    """Nombre y municipio de la biblioteca y la fecha de hoy en su zona horaria."""
    ajustes: Ajustes = request.app.state.ajustes
    return BibliotecaSalida(nombre=ajustes.nombre, municipio=ajustes.municipio, hoy=hoy())


@salud.get("/salud")
def comprobar_salud(request: Request) -> JSONResponse:
    """¿Responde la aplicación y la base de datos? 200 si todo bien, 503 si no hay base de datos."""
    try:
        with request.app.state.motor.connect() as conexion:
            conexion.execute(text("SELECT 1"))
    except Exception:
        return JSONResponse({"estado": "degradado", "base_de_datos": "sin conexión"}, status_code=503)
    return JSONResponse({"estado": "ok", "base_de_datos": "ok"})
