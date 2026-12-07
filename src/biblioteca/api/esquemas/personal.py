"""Esquemas de la gestión del personal."""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from ...dominio import limites
from ...dominio.cuentas import Cuenta, Rol
from .comunes import Esquema

RolPersonal = Literal["BIBLIOTECARIO", "ADMINISTRADOR"]


class PersonalSalida(Esquema):
    """Cuenta de una persona del personal."""

    id: int
    nombre: str
    email: str
    rol: RolPersonal
    activa: bool
    debe_cambiar_contrasena: bool = Field(description="Aún no ha cambiado la contraseña provisional")

    @classmethod
    def desde(cls, cuenta: Cuenta) -> PersonalSalida:
        """Construye la salida de una cuenta del personal."""
        return cls(
            id=cuenta.id,
            nombre=cuenta.nombre,
            email=cuenta.email,
            rol=cuenta.rol.name,
            activa=cuenta.activa,
            debe_cambiar_contrasena=cuenta.debe_cambiar_contrasena,
        )


class PersonalCrear(Esquema):
    """Alta de una persona del personal."""

    nombre: str = Field(min_length=1, max_length=limites.NOMBRE_PERSONA, examples=["Marta Gil"])
    email: str = Field(max_length=limites.EMAIL, examples=["marta@biblioteca.es"])
    rol: RolPersonal = "BIBLIOTECARIO"

    def rol_dominio(self) -> Rol:
        """Rol del dominio."""
        return Rol[self.rol]


class PersonalCambios(Esquema):
    """Cambios en una cuenta del personal; lo que no se envía se deja como está."""

    nombre: str | None = Field(None, min_length=1, max_length=limites.NOMBRE_PERSONA)
    email: str | None = Field(None, max_length=limites.EMAIL)
    rol: RolPersonal | None = None


class ContrasenaProvisionalSalida(Esquema):
    """Contraseña provisional recién creada. Solo se muestra esta vez: entrégala en persona."""

    contrasena: str = Field(examples=["K7M2-Q9XD-4HTA"])
    cuenta: PersonalSalida
