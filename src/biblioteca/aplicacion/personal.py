"""Personal de la biblioteca: altas, cambios, bajas y contraseñas provisionales.

Solo un administrador gestiona al personal. Nadie conoce la contraseña de otro: el alta y el
restablecimiento generan una contraseña provisional al azar que se enseña una vez y que la
persona debe cambiar al entrar (hasta entonces no puede hacer otra cosa).

Siempre queda al menos un administrador activo, porque solo un administrador activo puede quitar
el rol o desactivar una cuenta y nadie puede hacérselo a sí mismo: quien lo hace sigue siéndolo.
Si aun así nadie puede entrar (p. ej. olvidó la contraseña), queda la consola del servidor.
"""

from __future__ import annotations

import secrets

from ..dominio import limites
from ..dominio.cuentas import Cuenta, Rol
from ..dominio.errores import NoEncontrado, ReglaIncumplida
from ..dominio.validaciones import validar_opcional, validar_texto, validar_tipo
from .cuentas import ALFABETO_CODIGO, Cifrador, ServicioCuentas
from .puertos import UnidadDeTrabajo

# 3 grupos de 4 del alfabeto sin símbolos confusos: 32^12 ≈ 1,2·10^18 combinaciones y 14 caracteres
# (cumple la longitud mínima de una contraseña).
GRUPOS_PROVISIONAL = 3


def contrasena_provisional() -> str:
    """Genera una contraseña provisional al azar (generador criptográfico).

    Returns:
        La contraseña, en grupos de 4 separados por guiones (p. ej. "K7M2-Q9XD-4HTA").
    """
    return "-".join("".join(secrets.choice(ALFABETO_CODIGO) for _ in range(4)) for _ in range(GRUPOS_PROVISIONAL))


class ServicioPersonal:
    """Gestión de las cuentas del personal por un administrador.

    Args:
        uow: Almacén de datos.
        cifrador: Algoritmo de hash de contraseñas.

    Raises:
        TypeError: Si `uow` no es una unidad de trabajo.
    """

    def __init__(self, uow: UnidadDeTrabajo, cifrador: Cifrador) -> None:
        self._uow = validar_tipo(uow, UnidadDeTrabajo, "La unidad de trabajo")
        self._cifrador = cifrador
        self._cuentas = ServicioCuentas(uow, cifrador)

    def listar(self) -> tuple[Cuenta, ...]:
        """Cuentas del personal, activas e inactivas.

        Returns:
            Las cuentas, ordenadas por nombre.
        """
        return tuple(sorted(self._uow.cuentas.del_personal(), key=lambda c: (c.nombre or "").casefold()))

    def dar_de_alta(self, por: Cuenta, nombre: str, email: str, rol: Rol = Rol.BIBLIOTECARIO) -> tuple[str, Cuenta]:
        """Crea la cuenta de una persona del personal con una contraseña provisional.

        Args:
            por: Administrador que la crea.
            nombre: Nombre de la persona.
            email: Email de acceso.
            rol: BIBLIOTECARIO o ADMINISTRADOR.

        Returns:
            La contraseña provisional en claro (solo se puede mostrar ahora) y la cuenta.

        Raises:
            TypeError: Si algún argumento no es del tipo esperado.
            ValueError: Si el nombre o el email no son válidos, o el rol es SOCIO.
            ReglaIncumplida: Si `por` no es un administrador activo.
            Duplicado: Si el email ya es de otra cuenta.
        """
        self._exigir_administrador(por)
        nombre = validar_texto(nombre, "El nombre", limites.NOMBRE_PERSONA)
        provisional = contrasena_provisional()
        cuenta = self._cuentas.crear_personal(email, provisional, rol, nombre, provisional=True)
        return provisional, cuenta

    def cambiar(
        self,
        por: Cuenta,
        id_cuenta: int,
        *,
        nombre: str | None = None,
        email: str | None = None,
        rol: Rol | None = None,
    ) -> Cuenta:
        """Cambia el nombre, el email o el rol de una cuenta del personal.

        Args:
            por: Administrador que hace el cambio.
            id_cuenta: Cuenta a cambiar.
            nombre: Nombre nuevo, o None para dejarlo.
            email: Email nuevo, o None para dejarlo.
            rol: Rol nuevo del personal, o None para dejarlo.

        Returns:
            La cuenta cambiada.

        Raises:
            TypeError: Si algún argumento no es del tipo esperado.
            ValueError: Si el nombre o el email no son válidos.
            NoEncontrado: Si no existe una cuenta del personal con ese id.
            ReglaIncumplida: Si `por` no es administrador o si cambia su propio rol.
            Duplicado: Si el email ya es de otra cuenta.
        """
        self._exigir_administrador(por)
        cuenta = self._del_personal(id_cuenta)
        rol = validar_opcional(rol, validar_tipo, Rol, "El rol")
        if rol is not None and rol is not cuenta.rol and cuenta is por:
            raise ReglaIncumplida("No puedes cambiar tu propio rol: pídeselo a otro administrador")
        if email is not None:
            email = self._cuentas.email_libre(email, cuenta)
        with self._uow:
            if nombre is not None:
                cuenta.nombre = nombre
            if email is not None:
                cuenta.email = email
            if rol is not None:
                cuenta.cambiar_rol(rol)
        return cuenta

    def desactivar(self, por: Cuenta, id_cuenta: int) -> Cuenta:
        """Da de baja a una persona del personal: ya no puede entrar y se cierran sus sesiones.

        La cuenta se conserva (su nombre sigue en lo que hizo); se puede reactivar.

        Args:
            por: Administrador que la desactiva.
            id_cuenta: Cuenta a desactivar.

        Returns:
            La cuenta, desactivada.

        Raises:
            NoEncontrado: Si no existe una cuenta del personal con ese id.
            ReglaIncumplida: Si `por` no es administrador o si se desactiva a sí mismo.
        """
        self._exigir_administrador(por)
        cuenta = self._del_personal(id_cuenta)
        if cuenta is por:
            raise ReglaIncumplida("No puedes desactivar tu propia cuenta")
        with self._uow:
            cuenta.desactivar()
            cuenta.cerrar_sesiones()
        return cuenta

    def reactivar(self, por: Cuenta, id_cuenta: int) -> tuple[str, Cuenta]:
        """Vuelve a dar acceso a una cuenta desactivada, con una contraseña provisional nueva.

        Args:
            por: Administrador que la reactiva.
            id_cuenta: Cuenta a reactivar.

        Returns:
            La contraseña provisional en claro y la cuenta.

        Raises:
            NoEncontrado: Si no existe una cuenta del personal con ese id.
            ReglaIncumplida: Si `por` no es administrador o la cuenta ya está activa.
        """
        self._exigir_administrador(por)
        cuenta = self._del_personal(id_cuenta)
        if cuenta.activa:
            raise ReglaIncumplida(f"La cuenta de {cuenta.nombre} ya está activa")
        provisional = contrasena_provisional()
        with self._uow:
            cuenta.activar()
            cuenta.poner_contrasena(self._cifrador.cifrar(provisional), provisional=True)
        return provisional, cuenta

    def restablecer_contrasena(self, por: Cuenta | None, id_cuenta: int) -> tuple[str, Cuenta]:
        """Pone una contraseña provisional nueva (olvido) y cierra las sesiones de la cuenta.

        Args:
            por: Administrador que la restablece, o None desde la consola del servidor.
            id_cuenta: Cuenta del personal.

        Returns:
            La contraseña provisional en claro y la cuenta.

        Raises:
            NoEncontrado: Si no existe una cuenta del personal con ese id.
            ReglaIncumplida: Si `por` no es administrador, si es la propia cuenta (para eso está
                cambiar la contraseña) o si la cuenta está desactivada (hay que reactivarla).
        """
        if por is not None:
            self._exigir_administrador(por)
        cuenta = self._del_personal(id_cuenta)
        if cuenta is por:
            raise ReglaIncumplida("Para tu propia contraseña usa «Cambiar contraseña»")
        if not cuenta.activa:
            raise ReglaIncumplida(f"La cuenta de {cuenta.nombre} está desactivada: reactívala")
        provisional = contrasena_provisional()
        with self._uow:
            cuenta.poner_contrasena(self._cifrador.cifrar(provisional), provisional=True)
        return provisional, cuenta

    def _del_personal(self, id_cuenta: int) -> Cuenta:
        """Cuenta del personal por id."""
        cuenta = self._uow.cuentas.obtener(id_cuenta)
        if cuenta is None or not cuenta.es_personal:
            raise NoEncontrado(f"No existe la cuenta del personal con id {id_cuenta}")
        return cuenta

    @staticmethod
    def _exigir_administrador(por: Cuenta) -> None:
        """Solo un administrador activo gestiona al personal."""
        validar_tipo(por, Cuenta, "Quien hace el cambio")
        if por.rol is not Rol.ADMINISTRADOR or not por.activa:
            raise ReglaIncumplida("Solo un administrador puede gestionar al personal")
