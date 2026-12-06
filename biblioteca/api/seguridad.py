"""Contraseñas (hash argon2) y tokens de sesión (JWT firmado con HS256).

- El hash lo calcula pwdlib con argon2, el algoritmo que recomienda OWASP.
- El token lleva el id de la cuenta y su rol, y caduca. Va firmado: si alguien lo
  altera, la firma deja de cuadrar y se rechaza.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import jwt
from pwdlib import PasswordHash
from pwdlib.hashers.argon2 import Argon2Hasher

from ..dominio.cuentas import Cuenta

ALGORITMO = "HS256"


class CifradorArgon2:
    """Cifrador de contraseñas con argon2 (cumple aplicacion.cuentas.Cifrador).

    Args:
        **parametros: Coste de argon2 (time_cost, memory_cost...). Por defecto, los
            recomendados por pwdlib; las pruebas usan un coste bajo para ir rápido.
    """

    def __init__(self, **parametros: int) -> None:
        self._hash = PasswordHash((Argon2Hasher(**parametros),))

    def cifrar(self, contrasena: str) -> str:
        """Ver Cifrador.cifrar."""
        return self._hash.hash(contrasena)

    def verificar(self, contrasena: str, hash_guardado: str) -> bool:
        """Ver Cifrador.verificar."""
        try:
            return self._hash.verify(contrasena, hash_guardado)
        except Exception:  # Hash corrupto o de otro algoritmo: no da acceso.
            return False


def crear_token(cuenta: Cuenta, secreto: str, minutos: int, ahora: datetime | None = None) -> str:
    """Crea el token de sesión de una cuenta.

    Args:
        cuenta: Cuenta guardada (con id).
        secreto: Clave de firma.
        minutos: Validez del token.
        ahora: Instante de emisión. Por defecto, ahora (UTC).

    Returns:
        El token JWT.
    """
    emitido = ahora or datetime.now(timezone.utc)
    datos = {"sub": str(cuenta.id), "rol": cuenta.rol.name, "iat": emitido,
             "exp": emitido + timedelta(minutes=minutos)}
    return jwt.encode(datos, secreto, algorithm=ALGORITMO)


def leer_token(token: str, secreto: str) -> int | None:
    """Comprueba firma y caducidad de un token y devuelve el id de su cuenta.

    Args:
        token: Token JWT.
        secreto: Clave de firma.

    Returns:
        El id de la cuenta, o None si el token no es válido o ha caducado.
    """
    try:
        datos = jwt.decode(token, secreto, algorithms=[ALGORITMO], options={"require": ["sub", "exp"]})
        return int(datos["sub"])
    except (jwt.InvalidTokenError, ValueError):
        return None
