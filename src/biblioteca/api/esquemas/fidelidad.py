"""Esquemas del plan de fidelidad: reglas, niveles y puntuación del socio."""

from __future__ import annotations

from datetime import date
from typing import Any

from pydantic import Field

from ...dominio.condiciones import MAX_DIAS_EXTRA_RECOGER
from ...dominio.fidelidad import (
    MAX_NIVELES,
    MAX_NOMBRE_NIVEL,
    MAX_PRESTAMOS_EXTRA,
    MAX_RENOVACIONES_EXTRA,
    AjustesFidelidad,
    Beneficios,
    MotivoPuntos,
    MovimientoPuntos,
    NivelFidelidad,
    Puntuacion,
)
from .comunes import Esquema, nombres


class NivelEntrada(Esquema):
    """Un nivel del plan con sus beneficios."""

    nombre: str = Field(min_length=1, max_length=MAX_NOMBRE_NIVEL, examples=["Gran lector"])
    desde: int = Field(ge=0, description="Puntuación desde la que se alcanza")
    prestamos_extra: int = Field(0, ge=0, le=MAX_PRESTAMOS_EXTRA)
    renovaciones_extra: int = Field(0, ge=0, le=MAX_RENOVACIONES_EXTRA)
    dias_extra_recoger: int = Field(0, ge=0, le=MAX_DIAS_EXTRA_RECOGER)

    def a_dominio(self) -> NivelFidelidad:
        """Nivel del dominio."""
        return NivelFidelidad(
            self.nombre, self.desde, Beneficios(self.prestamos_extra, self.renovaciones_extra, self.dias_extra_recoger)
        )


class NivelSalida(NivelEntrada):
    """Nivel con sus beneficios explicados en frases."""

    beneficios: list[str] = Field(description="Beneficios en frases cortas (vacío = las condiciones de siempre)")

    @classmethod
    def desde_nivel(cls, nivel: NivelFidelidad) -> NivelSalida:
        """Construye la salida de un nivel."""
        b = nivel.beneficios
        return cls(
            nombre=nivel.nombre,
            desde=nivel.desde,
            prestamos_extra=b.prestamos_extra,
            renovaciones_extra=b.renovaciones_extra,
            dias_extra_recoger=b.dias_extra_recoger,
            beneficios=list(b.textos()),
        )


class AjustesFidelidadSalida(Esquema):
    """Reglas del plan: cómo se ganan los puntos y qué da cada nivel."""

    puntos_por_anio: int = Field(description="Puntos por cada año completo como socio")
    tope_anios: int = Field(description="Años de antigüedad que cuentan como mucho")
    puntos_devolucion: int = Field(description="Puntos por devolver a tiempo y sin cargo")
    puntos_reserva: int = Field(description="Puntos por recoger una copia de la lista de espera")
    puntos_valoracion: int = Field(description="Puntos por valorar una actividad a la que se asistió")
    tope_semanal: int = Field(description="Puntos de uso que cuentan como mucho en una semana")
    meses_uso: int = Field(description="Meses hacia atrás que cuentan para los puntos de uso")
    anios_por_sello: int = Field(description="Cada cuántos años se gana un sello")
    niveles: list[NivelSalida]

    @classmethod
    def desde(cls, ajustes: AjustesFidelidad) -> AjustesFidelidadSalida:
        """Construye la salida de las reglas."""
        return cls(
            puntos_por_anio=ajustes.puntos_por_anio,
            tope_anios=ajustes.tope_anios,
            puntos_devolucion=ajustes.puntos_devolucion,
            puntos_reserva=ajustes.puntos_reserva,
            puntos_valoracion=ajustes.puntos_valoracion,
            tope_semanal=ajustes.tope_semanal,
            meses_uso=ajustes.meses_uso,
            anios_por_sello=ajustes.anios_por_sello,
            niveles=[NivelSalida.desde_nivel(n) for n in ajustes.niveles],
        )


class AjustesFidelidadCambio(Esquema):
    """Cambio de las reglas (solo los campos enviados). Los niveles se envían todos juntos."""

    puntos_por_anio: int | None = Field(None, ge=0, le=100)
    tope_anios: int | None = Field(None, ge=0, le=50)
    puntos_devolucion: int | None = Field(None, ge=0, le=100)
    puntos_reserva: int | None = Field(None, ge=0, le=100)
    puntos_valoracion: int | None = Field(None, ge=0, le=100)
    tope_semanal: int | None = Field(None, ge=1, le=1000)
    meses_uso: int | None = Field(None, ge=1, le=36)
    anios_por_sello: int | None = Field(None, ge=1, le=25)
    niveles: list[NivelEntrada] | None = Field(None, min_length=1, max_length=MAX_NIVELES)

    def a_cambios(self) -> dict[str, Any]:
        """Cambios para Biblioteca.cambiar_fidelidad."""
        cambios: dict[str, object] = self.model_dump(exclude_none=True, exclude={"niveles"})
        if self.niveles is not None:
            cambios["niveles"] = [n.a_dominio() for n in self.niveles]
        return cambios


class MovimientoSalida(Esquema):
    """Apunte de puntos de uso."""

    fecha: date
    motivo: nombres(MotivoPuntos)  # type: ignore[valid-type]
    detalle: str = Field(examples=["Devolución a tiempo: «Platero y yo»"])
    puntos: int

    @classmethod
    def desde(cls, movimiento: MovimientoPuntos) -> MovimientoSalida:
        """Construye la salida de un apunte."""
        return cls(
            fecha=movimiento.fecha, motivo=movimiento.motivo.name, detalle=movimiento.detalle, puntos=movimiento.puntos
        )


class PuntuacionSalida(Esquema):
    """Nivel del socio hoy: antigüedad más uso reciente."""

    fecha: date
    anios: int = Field(description="Años completos como socio")
    puntos_antiguedad: int
    puntos_uso: int = Field(description="Puntos de uso del periodo, con el tope semanal aplicado")
    total: int
    uso_desde: date = Field(description="Primer día que cuenta para los puntos de uso")
    nivel: NivelSalida
    siguiente: NivelSalida | None = Field(description="Nivel siguiente; vacío si está en el más alto")
    faltan: int | None = Field(description="Puntos que faltan para el siguiente nivel")
    sellos: list[int] = Field(description="Años de antigüedad con sello ganado, p. ej. [5, 10]")
    movimientos: list[MovimientoSalida] = Field(
        description="Apuntes del periodo de uso, del más reciente al más antiguo"
    )

    @classmethod
    def desde(cls, puntuacion: Puntuacion, movimientos: tuple[MovimientoPuntos, ...]) -> PuntuacionSalida:
        """Construye la salida de una puntuación."""
        p = puntuacion
        return cls(
            fecha=p.fecha,
            anios=p.anios,
            puntos_antiguedad=p.puntos_antiguedad,
            puntos_uso=p.puntos_uso,
            total=p.total,
            uso_desde=p.uso_desde,
            nivel=NivelSalida.desde_nivel(p.nivel),
            siguiente=None if p.siguiente is None else NivelSalida.desde_nivel(p.siguiente),
            faltan=p.faltan,
            sellos=list(p.sellos),
            movimientos=[MovimientoSalida.desde(m) for m in reversed(movimientos)],
        )
