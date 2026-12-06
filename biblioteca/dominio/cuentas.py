"""Cuentas de acceso: quién puede entrar en la aplicación y con qué rol.

La cuenta guarda el hash de la contraseña, nunca la contraseña: calcularlo y comprobarlo
es trabajo de la aplicación (que recibe el algoritmo desde fuera), no del dominio.
"""

from __future__ import annotations

from enum import Enum

from . import limites
from .entidad import EntidadConId
from .socios import Socio
from .validaciones import validar_email, validar_opcional, validar_texto, validar_tipo


class Rol(Enum):
    """Qué puede hacer una cuenta."""

    SOCIO = "socio"  # Consulta y gestiona solo lo suyo.
    BIBLIOTECARIO = "bibliotecario"  # Gestiona todo.


class Cuenta(EntidadConId):
    """Cuenta de acceso con email, hash de contraseña y rol.

    Una cuenta de socio va siempre ligada a su socio; una de bibliotecario, a ninguno.

    Args:
        email: Email con el que se entra; se guarda en minúsculas.
        hash_contrasena: Hash de la contraseña (nunca la contraseña).
        rol: Rol de la cuenta.
        socio: Socio al que pertenece. Obligatorio para el rol SOCIO, prohibido para
            BIBLIOTECARIO.

    Raises:
        TypeError: Si algún argumento no es del tipo esperado.
        ValueError: Si el email no es válido, el hash está vacío o el socio no encaja con el rol.
    """

    def __init__(self, email: str, hash_contrasena: str, rol: Rol, socio: Socio | None = None) -> None:
        self.email = email
        self.hash_contrasena = hash_contrasena
        self._rol = validar_tipo(rol, Rol, "El rol")
        self._socio = validar_opcional(socio, validar_tipo, Socio, "El socio")
        # Rol y socio son la identidad de la cuenta: de solo lectura y coherentes entre sí.
        if (self._rol is Rol.SOCIO) != (self._socio is not None):
            raise ValueError("Una cuenta de socio necesita su socio y una de bibliotecario no lleva ninguno")
        self._activa = True
        self._id = None  # Lo asigna el repositorio al guardarla (ver EntidadConId).

    @classmethod
    def restaurar(cls, email: str, hash_contrasena: str, rol: Rol, socio: Socio | None, *,
                  activa: bool) -> Cuenta:
        """Reconstruye una cuenta guardada.

        Args:
            email: Email.
            hash_contrasena: Hash guardado.
            rol: Rol.
            socio: Socio de la cuenta, o None.
            activa: Si la cuenta puede entrar.

        Returns:
            La cuenta, sin id (lo asigna el repositorio).

        Raises:
            TypeError: Si algún argumento no es del tipo esperado.
            ValueError: Si algún dato no es válido.
        """
        cuenta = cls(email, hash_contrasena, rol, socio)
        cuenta._activa = validar_tipo(activa, bool, "Activa")
        return cuenta

    @property
    def email(self) -> str:
        """Email de acceso, en minúsculas.

        Raises:
            TypeError: Si se asigna algo que no es texto.
            ValueError: Si se asigna un email sin forma válida.
        """
        return self._email

    @email.setter
    def email(self, valor: str) -> None:
        self._email = validar_email(valor, "El email", limites.EMAIL)

    @property
    def hash_contrasena(self) -> str:
        """Hash de la contraseña.

        Raises:
            TypeError: Si se asigna algo que no es texto.
            ValueError: Si se asigna un texto vacío o demasiado largo.
        """
        return self._hash_contrasena

    @hash_contrasena.setter
    def hash_contrasena(self, valor: str) -> None:
        self._hash_contrasena = validar_texto(valor, "El hash de la contraseña", limites.HASH_CONTRASENA)

    @property
    def rol(self) -> Rol:
        """Rol de la cuenta. Solo lectura."""
        return self._rol

    @property
    def socio(self) -> Socio | None:
        """Socio de la cuenta, o None si es de bibliotecario. Solo lectura."""
        return self._socio

    @property
    def activa(self) -> bool:
        """True si la cuenta puede entrar. Solo lectura: ver `desactivar` y `activar`."""
        return self._activa

    def desactivar(self) -> None:
        """Impide entrar con esta cuenta (los datos se conservan)."""
        self._activa = False

    def activar(self) -> None:
        """Vuelve a permitir entrar con esta cuenta."""
        self._activa = True

    def es_de(self, socio: Socio) -> bool:
        """Indica si la cuenta pertenece a ese socio.

        Args:
            socio: Socio a comprobar.

        Returns:
            True si es la cuenta de ese mismo socio.
        """
        return self._socio is not None and self._socio.id == socio.id

    def __str__(self) -> str:
        return f"{self._prefijo_id()}{self._email} ({self._rol.value})"
