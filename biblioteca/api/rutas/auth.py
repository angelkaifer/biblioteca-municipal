"""Sesión: entrar con email y contraseña, ver la cuenta y cambiar la contraseña."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request, status
from fastapi.security import OAuth2PasswordRequestForm

from ..dependencias import CuentaActual, Cuentas
from ..errores import no_autenticado
from ..esquemas.auth import CambioContrasena, CuentaSalida, TokenSalida
from ..esquemas.comunes import errores
from ..seguridad import crear_token

router = APIRouter(prefix="/auth", tags=["Sesión"])


@router.post("/token", response_model=TokenSalida, responses=errores(401, 422))
def entrar(cuentas: Cuentas, request: Request,
           formulario: Annotated[OAuth2PasswordRequestForm, Depends()]) -> TokenSalida:
    """Entrar: formulario OAuth2 con ``username`` (el email) y ``password``."""
    cuenta = cuentas.autenticar(formulario.username, formulario.password)
    if cuenta is None:
        raise no_autenticado("Email o contraseña incorrectos")
    ajustes = request.app.state.ajustes
    token = crear_token(cuenta, ajustes.jwt_secreto.get_secret_value(), ajustes.token_minutos)
    return TokenSalida(access_token=token, expira_en=ajustes.token_minutos * 60)


@router.get("/yo", response_model=CuentaSalida, responses=errores(401))
def quien_soy(cuenta: CuentaActual) -> CuentaSalida:
    """Cuenta de la sesión: quién soy y con qué rol."""
    return CuentaSalida.desde(cuenta)


@router.post("/contrasena", status_code=status.HTTP_204_NO_CONTENT, responses=errores(401, 409, 422))
def cambiar_contrasena(datos: CambioContrasena, cuenta: CuentaActual, cuentas: Cuentas) -> None:
    """Cambiar la propia contraseña (hay que dar la actual)."""
    cuentas.cambiar_contrasena(cuenta, datos.actual.get_secret_value(), datos.nueva.get_secret_value())
