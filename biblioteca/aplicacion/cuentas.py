"""Cuentas de acceso: alta, autenticación y cambio de contraseña.

El algoritmo de hash llega desde fuera (puerto Cifrador): la aplicación no sabe si es
argon2 o bcrypt, y las pruebas pueden usar uno rápido.
"""

from __future__ import annotations

from typing import Protocol
from weakref import WeakKeyDictionary

from ..dominio import limites
from ..dominio.cuentas import Cuenta, Rol
from ..dominio.errores import Duplicado, NoEncontrado, ReglaIncumplida
from ..dominio.socios import EstadoSocio, Socio
from ..dominio.validaciones import validar_email, validar_opcional, validar_tipo
from .puertos import UnidadDeTrabajo
from .servicio import Biblioteca


class Cifrador(Protocol):
    """Calcula y comprueba hashes de contraseñas."""

    def cifrar(self, contrasena: str) -> str:
        """Calcula el hash de una contraseña.

        Args:
            contrasena: Contraseña en claro.

        Returns:
            El hash, con el algoritmo y la sal incluidos.
        """
        ...

    def verificar(self, contrasena: str, hash_guardado: str) -> bool:
        """Comprueba una contraseña contra su hash.

        Args:
            contrasena: Contraseña en claro.
            hash_guardado: Hash guardado.

        Returns:
            True si coinciden.
        """
        ...


# Hash de referencia por cifrador, para gastar el mismo tiempo cuando el email no existe:
# así nadie averigua qué emails tienen cuenta midiendo cuánto tarda la respuesta.
# Se calcula una vez por cifrador (no en cada petición: argon2 es lento a propósito).
_SENUELOS: WeakKeyDictionary[Cifrador, str] = WeakKeyDictionary()


def _senuelo(cifrador: Cifrador) -> str:
    """Hash de relleno del cifrador, calculado la primera vez que se pide."""
    if cifrador not in _SENUELOS:
        _SENUELOS[cifrador] = cifrador.cifrar("contrasena-de-relleno")
    return _SENUELOS[cifrador]


def validar_contrasena(valor: object) -> str:
    """Comprueba una contraseña nueva. No se recortan espacios: son parte de la contraseña.

    Args:
        valor: Contraseña propuesta.

    Returns:
        La contraseña.

    Raises:
        TypeError: Si no es texto.
        ValueError: Si es más corta que limites.CONTRASENA_MINIMA o más larga que
            limites.CONTRASENA_MAXIMA.
    """
    contrasena = validar_tipo(valor, str, "La contraseña")
    if not limites.CONTRASENA_MINIMA <= len(contrasena) <= limites.CONTRASENA_MAXIMA:
        raise ValueError(
            f"La contraseña debe tener entre {limites.CONTRASENA_MINIMA} y {limites.CONTRASENA_MAXIMA} caracteres"
        )
    return contrasena


class ServicioCuentas:
    """Alta y autenticación de cuentas.

    Args:
        uow: Almacén de datos; el mismo que usa la Biblioteca.
        cifrador: Algoritmo de hash de contraseñas.

    Raises:
        TypeError: Si `uow` no es una unidad de trabajo.
    """

    def __init__(self, uow: UnidadDeTrabajo, cifrador: Cifrador) -> None:
        self._uow = validar_tipo(uow, UnidadDeTrabajo, "La unidad de trabajo")
        self._cifrador = cifrador

    def _nueva(self, email: str, contrasena: str, rol: Rol, socio: Socio | None) -> Cuenta:
        """Valida, comprueba que el email está libre y guarda la cuenta."""
        email = validar_email(email, "El email", limites.EMAIL)
        contrasena = validar_contrasena(contrasena)
        if self._uow.cuentas.por_email(email) is not None:
            raise Duplicado(f"Ya hay una cuenta con el email {email}")
        cuenta = Cuenta(email, self._cifrador.cifrar(contrasena), rol, socio)
        with self._uow:
            self._uow.cuentas.agregar(cuenta)
        return cuenta

    def crear_bibliotecario(self, email: str, contrasena: str) -> Cuenta:
        """Crea una cuenta de bibliotecario.

        Args:
            email: Email de acceso.
            contrasena: Contraseña inicial.

        Returns:
            La cuenta creada.

        Raises:
            TypeError: Si algún argumento no es texto.
            ValueError: Si el email o la contraseña no son válidos.
            Duplicado: Si ya hay una cuenta con ese email.
        """
        return self._nueva(email, contrasena, Rol.BIBLIOTECARIO, None)

    def crear_cuenta_socio(self, socio: Socio, contrasena: str, email: str | None = None) -> Cuenta:
        """Crea la cuenta de un socio ya inscrito.

        Args:
            socio: Socio registrado.
            contrasena: Contraseña inicial.
            email: Email de acceso. Por defecto, el de su contacto (puede no ser único:
                p. ej. un menor con el email de su madre).

        Returns:
            La cuenta creada.

        Raises:
            TypeError: Si algún argumento no es del tipo esperado.
            NoEncontrado: Si el socio no está registrado.
            ValueError: Si el email o la contraseña no son válidos.
            Duplicado: Si el socio ya tiene cuenta o el email ya está en uso.
            ReglaIncumplida: Si el socio está de baja.
        """
        validar_tipo(socio, Socio, "El socio")
        if socio.id is None or self._uow.socios.obtener(socio.id) is not socio:
            raise NoEncontrado(f"{socio.nombre_completo} no está registrado como socio")
        if socio.estado is EstadoSocio.BAJA:
            raise ReglaIncumplida(f"{socio.nombre_completo} figura de baja como socio")
        if self._uow.cuentas.de_socio(socio.id) is not None:
            raise Duplicado(f"{socio.nombre_completo} ya tiene cuenta")
        email = validar_opcional(email, validar_tipo, str, "El email") or socio.contacto.email
        return self._nueva(email, contrasena, Rol.SOCIO, socio)

    def inscribir_socio(self, biblioteca: Biblioteca, socio: Socio, contrasena: str,
                        email: str | None = None) -> Cuenta:
        """Inscribe al socio y crea su cuenta en una sola transacción: o ambas cosas o ninguna.

        Args:
            biblioteca: Biblioteca que trabaja sobre el mismo almacén.
            socio: Socio nuevo.
            contrasena: Contraseña inicial.
            email: Email de acceso. Por defecto, el de su contacto.

        Returns:
            La cuenta creada (con su socio ya inscrito).

        Raises:
            TypeError: Si algún argumento no es del tipo esperado.
            ValueError: Si algún dato no es válido.
            Duplicado: Si ya hay un socio con su documento o una cuenta con ese email.
        """
        validar_contrasena(contrasena)  # Antes de inscribir: un error aquí no deja nada a medias.
        with self._uow:
            biblioteca.registrar_socio(socio)
            return self.crear_cuenta_socio(socio, contrasena, email)

    def autenticar(self, email: str, contrasena: str) -> Cuenta | None:
        """Comprueba email y contraseña.

        Args:
            email: Email de acceso.
            contrasena: Contraseña en claro.

        Returns:
            La cuenta si los datos son correctos y está activa; None en cualquier otro caso
            (sin decir qué falló, para no dar pistas).
        """
        if not isinstance(email, str) or not isinstance(contrasena, str):
            return None
        cuenta = self._uow.cuentas.por_email(email.strip().lower())
        if cuenta is None:
            self._cifrador.verificar(contrasena, _senuelo(self._cifrador))
            return None
        if not self._cifrador.verificar(contrasena, cuenta.hash_contrasena) or not cuenta.activa:
            return None
        return cuenta

    def obtener(self, id_cuenta: int) -> Cuenta:
        """Busca una cuenta por id.

        Args:
            id_cuenta: Id de la cuenta.

        Returns:
            La cuenta.

        Raises:
            NoEncontrado: Si no existe.
        """
        cuenta = self._uow.cuentas.obtener(id_cuenta)
        if cuenta is None:
            raise NoEncontrado(f"No existe la cuenta con id {id_cuenta}")
        return cuenta

    def cambiar_contrasena(self, cuenta: Cuenta, actual: str, nueva: str) -> None:
        """Cambia la contraseña comprobando antes la actual.

        Args:
            cuenta: Cuenta guardada.
            actual: Contraseña actual.
            nueva: Contraseña nueva.

        Raises:
            TypeError: Si la nueva no es texto.
            ValueError: Si la nueva no es válida.
            ReglaIncumplida: Si la actual no es correcta.
        """
        nueva = validar_contrasena(nueva)
        if not isinstance(actual, str) or not self._cifrador.verificar(actual, cuenta.hash_contrasena):
            raise ReglaIncumplida("La contraseña actual no es correcta")
        with self._uow:
            cuenta.hash_contrasena = self._cifrador.cifrar(nueva)
