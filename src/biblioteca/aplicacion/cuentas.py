"""Cuentas de acceso: alta, autenticación, códigos de acceso y cambio de contraseña.

El algoritmo de hash llega desde fuera (puerto Cifrador): la aplicación no sabe si es
argon2 o bcrypt, y las pruebas pueden usar uno rápido.

Los socios no reciben una contraseña del personal: el mostrador les da un código de acceso
de un solo uso y ellos ponen su contraseña (ver `dar_codigo_acceso` y `activar_con_codigo`).
"""

from __future__ import annotations

import secrets
from datetime import datetime
from typing import Protocol
from weakref import WeakKeyDictionary

from ..dominio import limites
from ..dominio.cuentas import CodigoAcceso, Cuenta, Rol
from ..dominio.errores import Duplicado, NoEncontrado, ReglaIncumplida
from ..dominio.socios import EstadoSocio, Socio
from ..dominio.utilidades import ahora_utc
from ..dominio.validaciones import validar_email, validar_opcional, validar_tipo
from .puertos import UnidadDeTrabajo

# Sin 0/O ni 1/I, que se confunden al leerlos en papel: 32 símbolos, 8 por código (32^8 ≈ 1,1 billones).
ALFABETO_CODIGO = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
LONGITUD_CODIGO = 8
CODIGO_NO_VALIDO = "El número de carnet o el código de acceso no son válidos"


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


def nuevo_codigo() -> str:
    """Genera un código de acceso al azar (generador criptográfico).

    Returns:
        El código, en dos grupos de 4 para leerlo mejor (p. ej. "K7M2-Q9XD").
    """
    codigo = "".join(secrets.choice(ALFABETO_CODIGO) for _ in range(LONGITUD_CODIGO))
    return f"{codigo[:4]}-{codigo[4:]}"


def normalizar_codigo(valor: object) -> str | None:
    """Limpia un código tecleado: mayúsculas, sin espacios ni guiones.

    Args:
        valor: Lo que escribió el socio.

    Returns:
        El código limpio, o None si no puede ser un código (así no se gasta un hash en él).
    """
    if not isinstance(valor, str):
        return None
    limpio = valor.upper().replace("-", "").replace(" ", "")
    if len(limpio) != LONGITUD_CODIGO or any(c not in ALFABETO_CODIGO for c in limpio):
        return None
    return limpio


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

    def _nueva(
        self,
        email: str,
        contrasena: str,
        rol: Rol,
        socio: Socio | None,
        nombre: str | None = None,
        provisional: bool = False,
    ) -> Cuenta:
        """Valida, comprueba que el email está libre y guarda la cuenta."""
        email = self.email_libre(email)
        contrasena = validar_contrasena(contrasena)
        cuenta = Cuenta(email, self._cifrador.cifrar(contrasena), rol, socio, nombre)
        if provisional:
            cuenta.poner_contrasena(cuenta.hash_contrasena, provisional=True)
        with self._uow:
            self._uow.cuentas.agregar(cuenta)
        return cuenta

    def email_libre(self, email: str, cuenta: Cuenta | None = None) -> str:
        """Valida un email de acceso y comprueba que no es de otra cuenta.

        Args:
            email: Email propuesto.
            cuenta: Cuenta que lo va a llevar (su propio email no cuenta como repetido), o None.

        Returns:
            El email en minúsculas.

        Raises:
            TypeError: Si no es texto.
            ValueError: Si no tiene forma de email.
            Duplicado: Si ya es de otra cuenta.
        """
        email = validar_email(email, "El email", limites.EMAIL)
        otra = self._uow.cuentas.por_email(email)
        if otra is not None and otra is not cuenta:
            raise Duplicado(f"Ya hay una cuenta con el email {email}")
        return email

    def crear_personal(
        self,
        email: str,
        contrasena: str,
        rol: Rol = Rol.BIBLIOTECARIO,
        nombre: str | None = None,
        *,
        provisional: bool = False,
    ) -> Cuenta:
        """Crea una cuenta del personal.

        Args:
            email: Email de acceso.
            contrasena: Contraseña inicial.
            rol: BIBLIOTECARIO o ADMINISTRADOR.
            nombre: Nombre de la persona. Por defecto, lo que va antes de la @ del email.
            provisional: True si la contraseña la ha puesto otra persona (hay que cambiarla al entrar).

        Returns:
            La cuenta creada.

        Raises:
            TypeError: Si algún argumento no es del tipo esperado.
            ValueError: Si el email, el nombre o la contraseña no son válidos, o el rol es SOCIO.
            Duplicado: Si ya hay una cuenta con ese email.
        """
        if not validar_tipo(rol, Rol, "El rol").es_personal:
            raise ValueError("Las cuentas de socio se crean con crear_cuenta_socio o con un código de acceso")
        return self._nueva(email, contrasena, rol, None, nombre, provisional)

    def crear_cuenta_socio(self, socio: Socio, contrasena: str, email: str | None = None) -> Cuenta:
        """Crea la cuenta de un socio ya inscrito.

        Args:
            socio: Socio registrado.
            contrasena: Contraseña inicial.
            email: Email de acceso. Por defecto, el de sus avisos (el de su tutor si es menor de 14
                y el tutor tiene email; puede no ser único: p. ej. dos hermanos con el de su madre).

        Returns:
            La cuenta creada.

        Raises:
            TypeError: Si algún argumento no es del tipo esperado.
            NoEncontrado: Si el socio no está registrado.
            ValueError: Si el email o la contraseña no son válidos.
            Duplicado: Si el socio ya tiene cuenta o el email ya está en uso.
            ReglaIncumplida: Si el socio está de baja.
        """
        self._comprobar_socio_activo(socio)
        if self._uow.cuentas.de_socio(socio.id_guardado) is not None:
            raise Duplicado(f"{socio.nombre_completo} ya tiene cuenta")
        email = validar_opcional(email, validar_tipo, str, "El email") or socio.email_avisos()
        return self._nueva(email, contrasena, Rol.SOCIO, socio)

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
            # Cierra las sesiones: si alguien tenía una robada, deja de valer.
            cuenta.poner_contrasena(self._cifrador.cifrar(nueva))

    def dar_codigo_acceso(
        self, socio: Socio, por: Cuenta | None = None, ahora: datetime | None = None
    ) -> tuple[str, CodigoAcceso]:
        """Crea un código de acceso para un socio y anula los que tuviera sin usar.

        Args:
            socio: Socio registrado y no dado de baja.
            por: Cuenta del personal que lo entrega (queda anotada), o None.
            ahora: Instante de creación. Por defecto, el reloj.

        Returns:
            El código en claro (solo se puede mostrar ahora) y el código guardado.

        Raises:
            TypeError: Si algún argumento no es del tipo esperado.
            NoEncontrado: Si el socio no está registrado.
            ReglaIncumplida: Si el socio está de baja.
        """
        self._comprobar_socio_activo(socio)
        claro = nuevo_codigo()
        limpio = claro.replace("-", "")  # Ya en mayúsculas: solo sobra el guion.
        codigo = CodigoAcceso(socio, self._cifrador.cifrar(limpio), ahora or ahora_utc(), creado_por=por)
        with self._uow:
            for anterior in self._uow.codigos_acceso.abiertos_de(socio.id_guardado):
                anterior.anular()
            self._uow.codigos_acceso.agregar(codigo)
        return claro, codigo

    def activar_con_codigo(
        self, numero_carnet: str, codigo: str, contrasena: str, email: str | None = None, ahora: datetime | None = None
    ) -> Cuenta:
        """Crea la cuenta del socio, o le pone contraseña nueva, con un código de acceso.

        Args:
            numero_carnet: Número de carnet (p. ej. "000001"; los ceros de delante son opcionales).
            codigo: Código de acceso entregado en el mostrador (mayúsculas y guion opcionales).
            contrasena: Contraseña nueva.
            email: Email de acceso. Por defecto, el de la cuenta si ya tiene, o el de sus avisos.
            ahora: Instante del uso. Por defecto, el reloj.

        Returns:
            La cuenta, activa y con las sesiones anteriores cerradas.

        Raises:
            TypeError: Si la contraseña o el email no son texto.
            ValueError: Si la contraseña o el email no son válidos.
            ReglaIncumplida: Si el carnet o el código no son válidos (sin decir cuál, para no dar
                pistas), o si el código ha caducado o ya se usó.
            Duplicado: Si el email ya es de otra cuenta.
        """
        contrasena = validar_contrasena(contrasena)
        email = validar_opcional(email, validar_email, "El email", limites.EMAIL)
        ahora = ahora or ahora_utc()
        socio = self._socio_por_carnet(numero_carnet)
        limpio = normalizar_codigo(codigo)
        vigente = None
        if socio is not None and socio.estado is not EstadoSocio.BAJA and limpio is not None:
            vigente = next(
                (
                    c
                    for c in self._uow.codigos_acceso.abiertos_de(socio.id_guardado)
                    if c.vigente(ahora) and self._cifrador.verificar(limpio, c.hash_codigo)
                ),
                None,
            )
        if vigente is None or socio is None:
            # Gasta al menos un hash también cuando el carnet no existe: así el tiempo de
            # respuesta no dice si un número de carnet es de alguien.
            self._cifrador.verificar("codigo-de-relleno", _senuelo(self._cifrador))
            raise ReglaIncumplida(CODIGO_NO_VALIDO)
        cuenta = self._uow.cuentas.de_socio(socio.id_guardado)
        destino = self.email_libre(email or (cuenta.email if cuenta is not None else socio.email_avisos()), cuenta)
        with self._uow:
            vigente.usar(ahora)
            if cuenta is None:
                cuenta = Cuenta(destino, self._cifrador.cifrar(contrasena), Rol.SOCIO, socio)
                self._uow.cuentas.agregar(cuenta)
            else:
                cuenta.email = destino
                cuenta.poner_contrasena(self._cifrador.cifrar(contrasena))
                cuenta.activar()
        return cuenta

    def _socio_por_carnet(self, numero_carnet: object) -> Socio | None:
        """Socio de un número de carnet tecleado, o None si no puede existir."""
        if not isinstance(numero_carnet, str) or not numero_carnet.strip().isdigit():
            return None
        numero = int(numero_carnet.strip())
        return self._uow.socios.obtener(numero) if 0 < numero < 10**9 else None

    def _comprobar_socio_activo(self, socio: Socio) -> None:
        """Comprueba que el socio está registrado y no está de baja."""
        validar_tipo(socio, Socio, "El socio")
        if socio.id is None or self._uow.socios.obtener(socio.id) is not socio:
            raise NoEncontrado(f"{socio.nombre_completo} no está registrado como socio")
        if socio.estado is EstadoSocio.BAJA:
            raise ReglaIncumplida(f"{socio.nombre_completo} figura de baja como socio")
