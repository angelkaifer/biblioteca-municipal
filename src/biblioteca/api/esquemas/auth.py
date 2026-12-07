"""Esquemas de sesión y cuenta."""

from __future__ import annotations

from datetime import datetime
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
    nombre: str | None = Field(None, description="Nombre de la persona del personal (None en las de socio)")
    debe_cambiar_contrasena: bool = Field(
        False, description="Tiene una contraseña provisional: hasta cambiarla solo puede ver su sesión y cambiarla"
    )

    @classmethod
    def desde(cls, cuenta: Cuenta) -> CuentaSalida:
        """Construye la salida de una cuenta."""
        return cls(
            id=cuenta.id,
            email=cuenta.email,
            rol=cuenta.rol.name,
            socio_id=None if cuenta.socio is None else cuenta.socio.id,
            nombre=cuenta.nombre,
            debe_cambiar_contrasena=cuenta.debe_cambiar_contrasena,
        )


class CambioContrasena(Esquema):
    """Cambio de contraseña: la actual y la nueva."""

    actual: SecretStr
    nueva: SecretStr = Field(min_length=limites.CONTRASENA_MINIMA, max_length=limites.CONTRASENA_MAXIMA)


class Activacion(Esquema):
    """Activar la cuenta (o recuperar la contraseña) con el código de acceso del mostrador."""

    numero_carnet: str = Field(min_length=1, max_length=12, examples=["000001"])
    codigo: SecretStr = Field(min_length=8, max_length=20, description="Código entregado en el mostrador")
    contrasena: SecretStr = Field(min_length=limites.CONTRASENA_MINIMA, max_length=limites.CONTRASENA_MAXIMA)
    email: str | None = Field(
        None, max_length=limites.EMAIL, description="Email de acceso. Por defecto, el de la cuenta o el de contacto"
    )


class CodigoAccesoSalida(Esquema):
    """Código de acceso recién creado. Solo se muestra esta vez: entrégalo al socio."""

    codigo: str = Field(examples=["K7M2-Q9XD"])
    caduca: datetime
    numero_carnet: str
    email_enviado: bool = Field(False, description="Si además se envió al email del socio")
    error_email: str | None = Field(None, description="Por qué no se pudo enviar el email (el código vale igual)")


class CodigoAccesoEntrada(Esquema):
    """Opciones al crear un código de acceso."""

    enviar_email: bool = Field(False, description="Enviarlo también al email del socio")
