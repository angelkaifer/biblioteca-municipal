"""Esquemas de protección de datos: plazos, texto informativo, anonimizar y resultado de los plazos."""

from __future__ import annotations

from datetime import date
from typing import Any

from pydantic import Field

from ...aplicacion.privacidad import EstadoPrivacidad, ResultadoPlazos
from ...dominio import limites
from ...dominio.privacidad import (
    MAX_ANIOS_CADUCADO,
    MAX_MESES_ANONIMIZAR,
    MAX_MESES_AUDITORIA,
    MAX_MESES_HISTORIAL,
    MIN_MESES_AUDITORIA,
    MIN_MESES_HISTORIAL,
    TEXTO_INFORMATIVO_POR_DEFECTO,
    AjustesPrivacidad,
)
from .comunes import Esquema
from .socios import SocioResumen


class InformacionSalida(Esquema):
    """Información al socio sobre el tratamiento de sus datos (art. 13 RGPD). Pública."""

    biblioteca: str
    texto: str
    contacto_dpd: str | None

    @classmethod
    def desde(cls, biblioteca: str, ajustes: AjustesPrivacidad) -> InformacionSalida:
        """Información a partir de los ajustes."""
        return cls(biblioteca=biblioteca, texto=ajustes.texto, contacto_dpd=ajustes.contacto_dpd)


class AjustesPrivacidadSalida(Esquema):
    """Plazos de conservación y textos."""

    meses_anonimizar_baja: int
    meses_historial: int | None = Field(description="null = el historial no caduca")
    anios_carnet_caducado: int | None = Field(description="null = no se da de baja por carnet caducado")
    texto_informativo: str | None = Field(description="null = se usa el texto por defecto")
    texto_por_defecto: str
    contacto_dpd: str | None
    meses_auditoria: int = Field(description="Meses que se guarda el registro de auditoría")
    ultima_ejecucion: date | None

    @classmethod
    def desde(cls, ajustes: AjustesPrivacidad) -> AjustesPrivacidadSalida:
        """Esquema a partir de los ajustes."""
        return cls(
            meses_anonimizar_baja=ajustes.meses_anonimizar_baja,
            meses_historial=ajustes.meses_historial,
            anios_carnet_caducado=ajustes.anios_carnet_caducado,
            texto_informativo=ajustes.texto_informativo,
            texto_por_defecto=TEXTO_INFORMATIVO_POR_DEFECTO,
            contacto_dpd=ajustes.contacto_dpd,
            meses_auditoria=ajustes.meses_auditoria,
            ultima_ejecucion=ajustes.ultima_ejecucion,
        )


class AjustesPrivacidadCambio(Esquema):
    """Cambios de plazos o textos. Solo se tocan los campos enviados; null en los opcionales los quita."""

    meses_anonimizar_baja: int | None = Field(None, ge=0, le=MAX_MESES_ANONIMIZAR)
    meses_historial: int | None = Field(None, ge=MIN_MESES_HISTORIAL, le=MAX_MESES_HISTORIAL)
    anios_carnet_caducado: int | None = Field(None, ge=1, le=MAX_ANIOS_CADUCADO)
    texto_informativo: str | None = Field(None, max_length=limites.TEXTO_PRIVACIDAD)
    contacto_dpd: str | None = Field(None, max_length=limites.CONTACTO_DPD)
    meses_auditoria: int | None = Field(None, ge=MIN_MESES_AUDITORIA, le=MAX_MESES_AUDITORIA)

    def a_cambios(self) -> dict[str, Any]:
        """Cambios enviados (un texto vacío vale como null)."""
        cambios = self.model_dump(exclude_unset=True)
        for campo in ("texto_informativo", "contacto_dpd"):
            if campo in cambios and not (cambios[campo] or "").strip():
                cambios[campo] = None
        return cambios


class SocioAnonimizado(Esquema):
    """Socio anonimizado recientemente o pendiente de anonimizar."""

    id: int
    nombre_completo: str
    baja_el: date | None
    anonimizado_el: date | None
    deuda: bool


class PrivacidadSalida(Esquema):
    """Pantalla Privacidad: ajustes, lo hecho en 30 días y lo pendiente."""

    ajustes: AjustesPrivacidadSalida
    anonimizados_recientes: list[SocioAnonimizado]
    pendientes: list[SocioAnonimizado] = Field(description="Bajas que ya tocaba anonimizar (p. ej. con deuda)")
    sin_tutor: list[SocioResumen] = Field(description="Menores de 14 años sin tutor registrado")
    meses_notificaciones: int = Field(description="Meses que se guarda el registro de avisos (se cambia en Mensajes)")

    @classmethod
    def desde(cls, estado: EstadoPrivacidad) -> PrivacidadSalida:
        """Esquema a partir del estado."""

        def fila(s: Any) -> SocioAnonimizado:
            return SocioAnonimizado(
                id=s.id,
                nombre_completo=s.nombre_completo,
                baja_el=s.baja_el,
                anonimizado_el=s.anonimizado_el,
                deuda=s.tiene_multas,
            )

        return cls(
            ajustes=AjustesPrivacidadSalida.desde(estado.ajustes),
            anonimizados_recientes=[fila(s) for s in estado.anonimizados_recientes],
            pendientes=[fila(s) for s in estado.pendientes],
            sin_tutor=[SocioResumen.desde(s) for s in estado.sin_tutor],
            meses_notificaciones=estado.meses_notificaciones,
        )


class ResultadoPlazosSalida(Esquema):
    """Lo que hizo una aplicación de los plazos."""

    fecha: date
    bajas_por_caducidad: int
    anonimizados: int
    con_deuda: int
    prestamos_desligados: int
    codigos_borrados: int
    apuntes_borrados: int

    @classmethod
    def desde(cls, resultado: ResultadoPlazos) -> ResultadoPlazosSalida:
        """Esquema a partir del resultado."""
        return cls(
            fecha=resultado.fecha,
            bajas_por_caducidad=resultado.bajas_por_caducidad,
            anonimizados=resultado.anonimizados,
            con_deuda=resultado.con_deuda,
            prestamos_desligados=resultado.prestamos_desligados,
            codigos_borrados=resultado.codigos_borrados,
            apuntes_borrados=resultado.apuntes_borrados,
        )


class AnonimizarEntrada(Esquema):
    """Confirmación: el número de carnet del socio, escrito a mano (es irreversible)."""

    numero_carnet: str = Field(max_length=10, examples=["000042"])
