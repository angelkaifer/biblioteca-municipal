"""Esquemas de sesión y cuenta."""

from __future__ import annotations

from typing import Literal

from pydantic import Field, SecretStr

from ...dominio import limites
from ...dominio.cuentas import Cuenta, Rol
from .comunes import Esquema, nombres


class TokenSalida(Esquema):
    """Token de sesión (formato OAuth2)."""

    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expira_en: int = Field(description="Segundos de validez")


class CuentaSalida(Esquema):
    """Cuenta de la sesión."""

    id: int
    email: str
    rol: nombres(Rol)  # type: ignore[valid-type]
    socio_id: int | None

    @classmethod
    def desde(cls, cuenta: Cuenta) -> CuentaSalida:
        """Construye la salida de una cuenta."""
        return cls(id=cuenta.id, email=cuenta.email, rol=cuenta.rol.name,
                   socio_id=None if cuenta.socio is None else cuenta.socio.id)


class CambioContrasena(Esquema):
    """Cambio de contraseña: la actual y la nueva."""

    actual: SecretStr
    nueva: SecretStr = Field(min_length=limites.CONTRASENA_MINIMA, max_length=limites.CONTRASENA_MAXIMA)
