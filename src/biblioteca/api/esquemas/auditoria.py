"""Esquemas del registro de auditoría."""

from __future__ import annotations

from datetime import datetime

from pydantic import Field

from ...dominio.auditoria import ApunteAuditoria
from ...dominio.cuentas import Rol
from .comunes import Esquema, nombres


class ApunteSalida(Esquema):
    """Una operación que intentó cambiar algo."""

    instante: datetime
    metodo: str = Field(examples=["POST"])
    ruta: str = Field(examples=["/api/v1/socios/{id_socio}/anonimizar"])
    objeto: str = Field(examples=["id_socio=5"])
    estado: int = Field(description="Código HTTP: 2xx = hecho; 4xx = rechazado")
    hecho: bool
    cuenta_id: int | None
    rol: nombres(Rol) | None  # type: ignore[valid-type]
    quien: str | None = Field(
        description="Nombre del personal o «Socio nº …»; null si no había sesión o la cuenta ya no existe"
    )
    ip: str | None

    @classmethod
    def desde(cls, apunte: ApunteAuditoria, nombres_cuentas: dict[int, str]) -> ApunteSalida:
        """Esquema a partir del apunte y los nombres de las cuentas."""
        return cls(
            instante=apunte.instante,
            metodo=apunte.metodo,
            ruta=apunte.ruta,
            objeto=apunte.objeto,
            estado=apunte.estado,
            hecho=apunte.hecho,
            cuenta_id=apunte.cuenta_id,
            rol=None if apunte.rol is None else apunte.rol.name,
            quien=None if apunte.cuenta_id is None else nombres_cuentas.get(apunte.cuenta_id),
            ip=apunte.ip,
        )
