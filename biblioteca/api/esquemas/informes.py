"""Esquemas de los informes del personal."""

from __future__ import annotations

from datetime import date

from ...dominio.socios import Socio
from .comunes import Dinero, Esquema


class DeudorSalida(Esquema):
    """Socio con deuda."""

    socio_id: int
    nombre_completo: str
    multas_pendientes: Dinero

    @classmethod
    def desde(cls, socio: Socio) -> DeudorSalida:
        """Línea del informe de deudores."""
        return cls(socio_id=socio.id, nombre_completo=socio.nombre_completo, multas_pendientes=socio.multas_pendientes)


class BibliotecaSalida(Esquema):
    """Datos públicos de la biblioteca para las cabeceras de las pantallas."""

    nombre: str
    municipio: str
    hoy: date


class ResumenSalida(Esquema):
    """Cargos generados (pagados o no), cobrados y pendientes."""

    cargos: Dinero
    cobrado: Dinero
    pendiente: Dinero
