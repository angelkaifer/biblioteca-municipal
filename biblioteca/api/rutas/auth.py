"""Sesión: entrar, activar la cuenta con un código de acceso, ver la cuenta y cambiar la contraseña.

Entrar y activar tienen límite de intentos fallidos (por cuenta o carnet y por IP): tras
demasiados fallos responden 429 durante un rato, sin decir si el email o el carnet existen.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.security import OAuth2PasswordRequestForm

from ...dominio.cuentas import Cuenta
from ...dominio.errores import ReglaIncumplida
from ..auditoria import anotar_cuenta
from ..dependencias import Cuentas, CuentaSesion
from ..errores import ErrorApi, no_autenticado
from ..esquemas.auth import Activacion, CambioContrasena, CuentaSalida, TokenSalida
from ..esquemas.comunes import errores
from ..limitador import LimitadorIntentos
from ..seguridad import crear_token

router = APIRouter(prefix="/auth", tags=["Sesión"])

Claves = tuple[tuple[LimitadorIntentos, str], ...]


def _token(request: Request, cuenta: Cuenta) -> TokenSalida:
    """Token de sesión de una cuenta con la validez de los ajustes."""
    ajustes = request.app.state.ajustes
    token = crear_token(cuenta, ajustes.jwt_secreto.get_secret_value(), ajustes.token_minutos)
    return TokenSalida(access_token=token, expira_en=ajustes.token_minutos * 60)


def _claves(request: Request, quien: str) -> Claves:
    """Las dos claves de un intento: la cuenta (o carnet) y la IP, con su limitador."""
    ip = request.client.host if request.client else "desconocida"
    estado = request.app.state
    return (estado.intentos_cuenta, quien.strip().lower()), (estado.intentos_ip, ip)


def _exigir_intentos(claves: Claves) -> None:
    """429 si alguna clave ha agotado sus intentos.

    Raises:
        ErrorApi: 429 con Retry-After.
    """
    espera = max(limitador.espera(clave) for limitador, clave in claves)
    if espera:
        raise ErrorApi(429, "DEMASIADOS_INTENTOS", "Demasiados intentos fallidos; espera un poco y vuelve a probar",
                       {"Retry-After": str(espera)})


def _anotar_fallo(claves: Claves) -> None:
    """Anota el fallo en cada clave."""
    for limitador, clave in claves:
        limitador.fallo(clave)


@router.post("/token", response_model=TokenSalida, responses=errores(401, 422, 429))
def entrar(cuentas: Cuentas, request: Request,
           formulario: Annotated[OAuth2PasswordRequestForm, Depends()]) -> TokenSalida:
    """Entrar: formulario OAuth2 con ``username`` (el email) y ``password``."""
    claves = _claves(request, "email:" + formulario.username)
    _exigir_intentos(claves)
    cuenta = cuentas.autenticar(formulario.username, formulario.password)
    if cuenta is None:
        _anotar_fallo(claves)
        raise no_autenticado("Email o contraseña incorrectos")
    claves[0][0].olvidar(claves[0][1])
    anotar_cuenta(request, cuenta)
    return _token(request, cuenta)


@router.post("/activar", response_model=TokenSalida, responses=errores(409, 422, 429))
def activar(datos: Activacion, cuentas: Cuentas, request: Request) -> TokenSalida:
    """Crear la cuenta de socio, o poner contraseña nueva, con el código de acceso del mostrador.

    Cierra las sesiones que hubiera abiertas y devuelve una sesión nueva.
    """
    claves = _claves(request, "carnet:" + datos.numero_carnet.lstrip("0"))
    _exigir_intentos(claves)
    try:
        cuenta = cuentas.activar_con_codigo(datos.numero_carnet, datos.codigo.get_secret_value(),
                                            datos.contrasena.get_secret_value(), datos.email)
    except ReglaIncumplida:
        _anotar_fallo(claves)
        raise
    claves[0][0].olvidar(claves[0][1])
    anotar_cuenta(request, cuenta)
    return _token(request, cuenta)


@router.get("/yo", response_model=CuentaSalida, responses=errores(401))
def quien_soy(cuenta: CuentaSesion) -> CuentaSalida:
    """Cuenta de la sesión: quién soy y con qué rol."""
    return CuentaSalida.desde(cuenta)


@router.post("/contrasena", response_model=TokenSalida, responses=errores(401, 409, 422))
def cambiar_contrasena(datos: CambioContrasena, cuenta: CuentaSesion, cuentas: Cuentas,
                       request: Request) -> TokenSalida:
    """Cambiar la propia contraseña (hay que dar la actual, también si es provisional).

    Cierra todas las sesiones de la cuenta y devuelve una nueva para seguir sin volver a entrar.
    """
    cuentas.cambiar_contrasena(cuenta, datos.actual.get_secret_value(), datos.nueva.get_secret_value())
    return _token(request, cuenta)
