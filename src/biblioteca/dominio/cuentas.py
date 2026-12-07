"""Cuentas de acceso: quién puede entrar en la aplicación y con qué rol.

La cuenta guarda el hash de la contraseña, nunca la contraseña: calcularlo y comprobarlo
es trabajo de la aplicación (que recibe el algoritmo desde fuera), no del dominio. Igual
con los códigos de acceso que el mostrador entrega a los socios.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from enum import Enum

from . import limites
from .entidad import EntidadConId
from .errores import ReglaIncumplida
from .socios import Socio
from .validaciones import (
    validar_email,
    validar_entero,
    validar_instante,
    validar_opcional,
    validar_texto,
    validar_tipo,
)


class Rol(Enum):
    """Qué puede hacer una cuenta."""

    SOCIO = "socio"  # Consulta y gestiona solo lo suyo.
    BIBLIOTECARIO = "bibliotecario"  # Gestiona la biblioteca (mostrador, catálogo, socios, ajustes).
    ADMINISTRADOR = "administrador"  # Lo mismo y, además, las cuentas del personal.

    @property
    def es_personal(self) -> bool:
        """True para los roles del personal de la biblioteca."""
        return self is not Rol.SOCIO


def nombre_desde_email(email: str) -> str:
    """Nombre provisional de una cuenta del personal: lo que va antes de la @ de su email.

    Args:
        email: Email válido.

    Returns:
        La parte local del email (p. ej. "marta" para "marta@biblioteca.es").
    """
    return email.split("@", 1)[0]


class Cuenta(EntidadConId):
    """Cuenta de acceso con email, hash de contraseña y rol.

    Una cuenta de socio va siempre ligada a su socio y no lleva nombre (es el del socio); una del
    personal no lleva socio y sí un nombre para reconocerla en la lista del personal.

    Args:
        email: Email con el que se entra; se guarda en minúsculas.
        hash_contrasena: Hash de la contraseña (nunca la contraseña).
        rol: Rol de la cuenta.
        socio: Socio al que pertenece. Obligatorio para el rol SOCIO, prohibido para el personal.
        nombre: Nombre de la persona del personal. Por defecto, lo que va antes de la @ del email.
            Prohibido en las cuentas de socio.

    Raises:
        TypeError: Si algún argumento no es del tipo esperado.
        ValueError: Si el email no es válido, el hash está vacío, el nombre no es válido o el socio
            no encaja con el rol.
    """

    def __init__(
        self, email: str, hash_contrasena: str, rol: Rol, socio: Socio | None = None, nombre: str | None = None
    ) -> None:
        self.email = email
        self.hash_contrasena = hash_contrasena
        self._rol = validar_tipo(rol, Rol, "El rol")
        self._socio = validar_opcional(socio, validar_tipo, Socio, "El socio")
        # Rol y socio son la identidad de la cuenta: coherentes entre sí (ver `cambiar_rol`).
        if (self._rol is Rol.SOCIO) != (self._socio is not None):
            raise ValueError("Una cuenta de socio necesita su socio y una del personal no lleva ninguno")
        if self._rol is Rol.SOCIO:
            if nombre is not None:
                raise ValueError("Una cuenta de socio no lleva nombre propio: es el del socio")
            self._nombre: str | None = None
        else:
            self.nombre = nombre_desde_email(self._email) if nombre is None else nombre
        self._activa = True
        self._version_sesion = 1
        self._debe_cambiar_contrasena = False
        self._id = None  # Lo asigna el repositorio al guardarla (ver EntidadConId).

    @classmethod
    def restaurar(
        cls,
        email: str,
        hash_contrasena: str,
        rol: Rol,
        socio: Socio | None,
        *,
        activa: bool,
        version_sesion: int = 1,
        nombre: str | None = None,
        debe_cambiar_contrasena: bool = False,
    ) -> Cuenta:
        """Reconstruye una cuenta guardada.

        Args:
            email: Email.
            hash_contrasena: Hash guardado.
            rol: Rol.
            socio: Socio de la cuenta, o None.
            activa: Si la cuenta puede entrar.
            version_sesion: Versión de sesión guardada (ver `version_sesion`).
            nombre: Nombre guardado (solo personal).
            debe_cambiar_contrasena: Si tiene una contraseña provisional.

        Returns:
            La cuenta, sin id (lo asigna el repositorio).

        Raises:
            TypeError: Si algún argumento no es del tipo esperado.
            ValueError: Si algún dato no es válido.
        """
        cuenta = cls(email, hash_contrasena, rol, socio, nombre)
        cuenta._activa = validar_tipo(activa, bool, "Activa")
        cuenta._version_sesion = validar_entero(version_sesion, "La versión de sesión", minimo=1)
        cuenta._debe_cambiar_contrasena = validar_tipo(debe_cambiar_contrasena, bool, "Debe cambiar la contraseña")
        return cuenta

    @property
    def nombre(self) -> str | None:
        """Nombre de la persona del personal; None en las cuentas de socio.

        Raises:
            TypeError: Si se asigna algo que no es texto.
            ValueError: Si se asigna un texto vacío o demasiado largo, o a una cuenta de socio.
        """
        return self._nombre

    @nombre.setter
    def nombre(self, valor: str) -> None:
        if self._rol is Rol.SOCIO:
            raise ValueError("Una cuenta de socio no lleva nombre propio: es el del socio")
        self._nombre = validar_texto(valor, "El nombre", limites.NOMBRE_PERSONA)

    @property
    def es_personal(self) -> bool:
        """True si la cuenta es del personal (bibliotecario o administrador)."""
        return self._rol.es_personal

    @property
    def debe_cambiar_contrasena(self) -> bool:
        """True si entró con una contraseña provisional: hasta cambiarla solo puede hacer eso."""
        return self._debe_cambiar_contrasena

    def cambiar_rol(self, rol: Rol) -> None:
        """Cambia el rol de una cuenta del personal (bibliotecario ↔ administrador).

        Args:
            rol: Rol nuevo, del personal.

        Raises:
            TypeError: Si no es un Rol.
            ReglaIncumplida: Si la cuenta es de socio o el rol nuevo es SOCIO.
        """
        rol = validar_tipo(rol, Rol, "El rol")
        if not self.es_personal or not rol.es_personal:
            raise ReglaIncumplida("Solo se cambia el rol entre cuentas del personal")
        self._rol = rol

    def poner_contrasena(self, hash_contrasena: str, *, provisional: bool = False) -> None:
        """Pone una contraseña nueva y cierra todas las sesiones abiertas.

        Args:
            hash_contrasena: Hash de la contraseña nueva.
            provisional: True si la ha dado otra persona: hay que cambiarla al entrar.

        Raises:
            TypeError: Si el hash no es texto o `provisional` no es bool.
            ValueError: Si el hash está vacío o es demasiado largo.
        """
        self.hash_contrasena = hash_contrasena
        self._debe_cambiar_contrasena = validar_tipo(provisional, bool, "Provisional")
        self.cerrar_sesiones()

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

    @property
    def version_sesion(self) -> int:
        """Número que llevan dentro los tokens de sesión. Solo lectura: ver `cerrar_sesiones`.

        Un token con otra versión ya no vale: así se cierran a la vez todas las sesiones
        abiertas (p. ej. al cambiar la contraseña) sin guardar una lista de tokens.
        """
        return self._version_sesion

    def cerrar_sesiones(self) -> None:
        """Invalida todos los tokens emitidos hasta ahora para esta cuenta."""
        self._version_sesion += 1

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


class CodigoAcceso(EntidadConId):
    """Código de un solo uso que el mostrador entrega a un socio para crear o recuperar su contraseña.

    Así el personal nunca conoce la contraseña del socio. Se guarda solo su hash; el código en
    claro se muestra una vez. Caduca y sirve una sola vez; dar uno nuevo anula los anteriores.

    Args:
        socio: Socio al que da acceso.
        hash_codigo: Hash del código (nunca el código).
        creado: Instante de creación, con zona horaria.
        horas: Horas de validez.
        creado_por: Cuenta del personal que lo entrega, o None (p. ej. desde la consola).

    Raises:
        TypeError: Si algún argumento no es del tipo esperado.
        ValueError: Si el hash está vacío, el instante no lleva zona horaria o las horas no son
            al menos 1.
    """

    HORAS_VALIDEZ = 72

    def __init__(
        self,
        socio: Socio,
        hash_codigo: str,
        creado: datetime,
        horas: int = HORAS_VALIDEZ,
        creado_por: Cuenta | None = None,
    ) -> None:
        self._socio = validar_tipo(socio, Socio, "El socio")
        self._hash = validar_texto(hash_codigo, "El hash del código", limites.HASH_CONTRASENA)
        self._creado = validar_instante(creado, "La creación")
        self._caduca = self._creado + timedelta(hours=validar_entero(horas, "Las horas de validez", minimo=1))
        self._creado_por = validar_opcional(creado_por, validar_tipo, Cuenta, "Quien lo crea")
        self._usado: datetime | None = None
        self._anulado = False
        self._id = None

    @classmethod
    def restaurar(
        cls,
        socio: Socio,
        hash_codigo: str,
        creado: datetime,
        caduca: datetime,
        creado_por: Cuenta | None,
        *,
        usado: datetime | None,
        anulado: bool,
    ) -> CodigoAcceso:
        """Reconstruye un código guardado.

        Args:
            socio: Socio.
            hash_codigo: Hash guardado.
            creado: Instante de creación.
            caduca: Instante de caducidad.
            creado_por: Cuenta que lo entregó, o None.
            usado: Cuándo se usó, o None.
            anulado: Si se anuló al dar otro.

        Returns:
            El código, sin id (lo asigna el repositorio).

        Raises:
            TypeError: Si algún dato no es del tipo esperado.
            ValueError: Si algún dato no es válido.
        """
        codigo = cls(socio, hash_codigo, creado, 1, creado_por)
        codigo._caduca = validar_instante(caduca, "La caducidad")
        if codigo._caduca <= codigo._creado:
            raise ValueError("La caducidad debe ser posterior a la creación")
        codigo._usado = validar_opcional(usado, validar_instante, "El uso")
        codigo._anulado = validar_tipo(anulado, bool, "Anulado")
        return codigo

    @property
    def socio(self) -> Socio:
        """Socio al que da acceso."""
        return self._socio

    @property
    def hash_codigo(self) -> str:
        """Hash del código."""
        return self._hash

    @property
    def creado(self) -> datetime:
        """Instante de creación (UTC)."""
        return self._creado

    @property
    def caduca(self) -> datetime:
        """Instante a partir del cual ya no vale (UTC)."""
        return self._caduca

    @property
    def creado_por(self) -> Cuenta | None:
        """Cuenta del personal que lo entregó, o None."""
        return self._creado_por

    @property
    def usado(self) -> datetime | None:
        """Cuándo se usó, o None."""
        return self._usado

    @property
    def anulado(self) -> bool:
        """True si se anuló al entregar otro."""
        return self._anulado

    def vigente(self, ahora: datetime) -> bool:
        """Indica si todavía se puede usar.

        Args:
            ahora: Instante de la consulta, con zona horaria.

        Returns:
            True si no se ha usado, ni anulado, ni ha caducado.
        """
        return self._usado is None and not self._anulado and validar_instante(ahora, "Ahora") < self._caduca

    def usar(self, ahora: datetime) -> None:
        """Marca el código como usado.

        Args:
            ahora: Instante del uso, con zona horaria.

        Raises:
            ReglaIncumplida: Si ya no está vigente.
        """
        if not self.vigente(ahora):
            raise ReglaIncumplida("El código de acceso ya no es válido")
        self._usado = validar_instante(ahora, "Ahora")

    def anular(self) -> None:
        """Lo deja sin efecto (al entregar otro). Anular uno ya usado o anulado no cambia nada."""
        if self._usado is None:
            self._anulado = True

    def __str__(self) -> str:
        return f"{self._prefijo_id()}código de acceso de {self._socio.nombre_completo} hasta {self._caduca:%d/%m/%Y %H:%M} UTC"
