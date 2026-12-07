"""Registro de auditoría: quién cambió qué y cuándo.

Cada apunte es una operación que cambia algo (alta, cambio, baja, cobro, ajuste...) con la cuenta
que la hizo, la ruta de la API, el objeto (los parámetros de la ruta), el resultado y la IP.
Nunca guarda lo enviado (podría llevar datos personales o contraseñas): para saber el detalle se
mira el objeto. Los apuntes no se cambian; se borran solos al pasar el plazo de conservación.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from . import limites
from .cuentas import Rol
from .validaciones import validar_entero, validar_instante, validar_opcional, validar_texto, validar_tipo

METODOS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


@dataclass(frozen=True, slots=True)
class ApunteAuditoria:
    """Una operación que cambió algo.

    Args:
        instante: Cuándo (con zona horaria; se guarda en UTC).
        metodo: POST, PUT, PATCH o DELETE.
        ruta: Plantilla de la ruta de la API (dice la operación sin datos concretos).
        objeto: Parámetros de la ruta (p. ej. "id_socio=5"), o "" si no lleva.
        estado: Código HTTP de la respuesta (2xx = hecho; 4xx = rechazado).
        cuenta_id: Cuenta que la hizo, o None (sin sesión: entrar, activar, catálogo público).
        rol: Rol de esa cuenta, o None.
        ip: IP desde la que llegó, o None.

    Raises:
        TypeError: Si algún dato no es del tipo esperado.
        ValueError: Si el instante no tiene zona, el método no cambia nada, algún texto es
            demasiado largo o el estado no es un código HTTP.
    """

    instante: datetime
    metodo: str
    ruta: str
    objeto: str
    estado: int
    cuenta_id: int | None = None
    rol: Rol | None = None
    ip: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "instante", validar_instante(self.instante, "El instante"))
        if validar_tipo(self.metodo, str, "El método") not in METODOS:
            raise ValueError(f"El método debe ser uno de {', '.join(sorted(METODOS))}")
        validar_texto(self.ruta, "La ruta", limites.RUTA_AUDITORIA)
        if len(validar_tipo(self.objeto, str, "El objeto")) > limites.OBJETO_AUDITORIA:
            raise ValueError(f"El objeto no puede pasar de {limites.OBJETO_AUDITORIA} caracteres")
        validar_entero(self.estado, "El estado", minimo=100, maximo=599)
        validar_opcional(self.cuenta_id, validar_entero, "La cuenta", minimo=1)
        validar_opcional(self.rol, validar_tipo, Rol, "El rol")
        if (self.cuenta_id is None) != (self.rol is None):
            raise ValueError("La cuenta y su rol van juntos")
        validar_opcional(self.ip, validar_texto, "La IP", limites.IP)

    @property
    def hecho(self) -> bool:
        """True si la operación se hizo (respuesta 2xx)."""
        return 200 <= self.estado < 300


@dataclass(frozen=True, slots=True)
class FiltroAuditoria:
    """Qué apuntes buscar; lo que es None no filtra.

    Args:
        cuenta_id: Solo los de esa cuenta.
        ruta: Solo los que tienen este texto en la ruta (p. ej. "anonimizar" o "/personal").
        desde: Solo desde este instante (incluido).
        hasta: Solo antes de este instante.
        solo_hechos: Solo los que se hicieron (2xx), sin los rechazados.

    Raises:
        TypeError: Si algún dato no es del tipo esperado.
        ValueError: Si un instante no tiene zona.
    """

    cuenta_id: int | None = None
    ruta: str | None = None
    desde: datetime | None = None
    hasta: datetime | None = None
    solo_hechos: bool = False

    def __post_init__(self) -> None:
        validar_opcional(self.cuenta_id, validar_entero, "La cuenta", minimo=1)
        validar_opcional(self.ruta, validar_texto, "La ruta", limites.RUTA_AUDITORIA)
        validar_opcional(self.desde, validar_instante, "Desde")
        validar_opcional(self.hasta, validar_instante, "Hasta")
        validar_tipo(self.solo_hechos, bool, "Solo hechos")
