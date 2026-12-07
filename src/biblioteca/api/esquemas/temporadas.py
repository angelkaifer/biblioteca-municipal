"""Esquemas de las temporadas: rutas de retos, premios, progreso del socio y sellos."""

from __future__ import annotations

from datetime import date
from typing import Any, Callable

from pydantic import Field

from ...dominio import limites
from ...dominio.obras import TIPOS_OBRA
from ...dominio.temporadas import (
    MAX_CANTIDAD,
    MAX_PUNTOS_FINAL,
    MAX_PUNTOS_PREMIO,
    MAX_RETOS,
    MAX_RUTAS,
    PremioRuta,
    Progreso,
    Reto,
    Ruta,
    Sello,
    Temporada,
    TipoReto,
)
from .comunes import Esquema, nombres

# Nombre de una sección por su código (para explicar los retos de sección); None si no existe.
NombreSeccion = Callable[[str], str | None]


class TipoRetoSalida(Esquema):
    """Tipo de reto que el programa sabe comprobar."""

    tipo: nombres(TipoReto)  # type: ignore[valid-type]
    etiqueta: str
    parametro: str | None = Field(description='Dato que pone la biblioteca: "tipo_obra", "seccion", "anio" o nada')


class TiposRetoSalida(Esquema):
    """Catálogo de tipos de reto y valores posibles de sus parámetros."""

    tipos: list[TipoRetoSalida]
    tipos_obra: list[str] = Field(description="Valores del parámetro tipo_obra")

    @classmethod
    def crear(cls) -> TiposRetoSalida:
        """El catálogo completo."""
        return cls(
            tipos=[TipoRetoSalida(tipo=t.name, etiqueta=t.etiqueta, parametro=t.parametro) for t in TipoReto],
            tipos_obra=list(TIPOS_OBRA),
        )


# ------------------------------------------------------------ entrada
class RetoEntrada(Esquema):
    """Un reto de la ruta."""

    titulo: str = Field(min_length=1, max_length=limites.TITULO_RETO, examples=["Un clásico"])
    tipo: nombres(TipoReto)  # type: ignore[valid-type]
    cantidad: int = Field(1, ge=1, le=MAX_CANTIDAD)
    parametro: str | None = Field(None, max_length=limites.PARAMETRO_RETO, examples=["1950"])

    def a_dominio(self) -> Reto:
        """Reto del dominio."""
        return Reto(self.titulo, TipoReto[self.tipo], self.cantidad, self.parametro)


class RutaEntrada(Esquema):
    """Ruta de un tramo de edad."""

    nombre: str = Field(min_length=1, max_length=limites.NOMBRE_RUTA, examples=["Ruta general"])
    retos: list[RetoEntrada] = Field(min_length=1, max_length=MAX_RETOS)
    edad_minima: int = Field(0, ge=0, le=120)
    edad_maxima: int | None = Field(None, ge=0, le=120, description="Incluida; vacío = sin límite")

    def a_dominio(self) -> Ruta:
        """Ruta del dominio."""
        return Ruta(self.nombre, tuple(r.a_dominio() for r in self.retos), self.edad_minima, self.edad_maxima)


class PremioEntrada(Esquema):
    """Casilla del recorrido."""

    retos: int = Field(ge=1, le=MAX_RETOS, description="Retos cumplidos para alcanzarla")
    descripcion: str = Field(min_length=1, max_length=limites.DESCRIPCION_PREMIO, examples=["Marcapáginas"])
    puntos: int = Field(0, ge=0, le=MAX_PUNTOS_PREMIO)

    def a_dominio(self) -> PremioRuta:
        """Premio del dominio."""
        return PremioRuta(self.retos, self.descripcion, self.puntos)


class TemporadaCambio(Esquema):
    """Cambio de una temporada (solo los campos enviados). Rutas y premios se envían enteros."""

    nombre: str | None = Field(None, min_length=1, max_length=limites.NOMBRE_TEMPORADA)
    inicio: date | None = None
    fin: date | None = None
    rutas: list[RutaEntrada] | None = Field(None, min_length=1, max_length=MAX_RUTAS)
    premios: list[PremioEntrada] | None = Field(None, max_length=MAX_RETOS)
    puntos_final: int | None = Field(None, ge=0, le=MAX_PUNTOS_FINAL)

    def a_cambios(self) -> dict[str, Any]:
        """Cambios para ServicioTemporadas.modificar / crear."""
        cambios: dict[str, object] = self.model_dump(exclude_none=True, exclude={"rutas", "premios"})
        if self.rutas is not None:
            cambios["rutas"] = [r.a_dominio() for r in self.rutas]
        if self.premios is not None:
            cambios["premios"] = [p.a_dominio() for p in self.premios]
        return cambios


class TemporadaCrear(TemporadaCambio):
    """Temporada nueva. Sin premios, los de fábrica."""

    nombre: str = Field(min_length=1, max_length=limites.NOMBRE_TEMPORADA, examples=["Ruta lectora de invierno 2027"])
    inicio: date
    fin: date
    rutas: list[RutaEntrada] = Field(min_length=1, max_length=MAX_RUTAS)
    puntos_final: int = Field(50, ge=0, le=MAX_PUNTOS_FINAL)


# ------------------------------------------------------------ salida
class RetoSalida(RetoEntrada):
    """Reto con la frase para el socio."""

    explicacion: str = Field(examples=["Llévate 1 obra publicada antes de 1950"])

    @classmethod
    def desde(cls, reto: Reto, nombre_seccion: NombreSeccion) -> RetoSalida:
        """Construye la salida de un reto."""
        seccion = nombre_seccion(reto.parametro or "") if reto.tipo is TipoReto.SECCION else None
        return cls(
            titulo=reto.titulo,
            tipo=reto.tipo.name,
            cantidad=reto.cantidad,
            parametro=reto.parametro,
            explicacion=reto.explicacion(seccion),
        )


class RutaSalida(Esquema):
    """Ruta con sus retos."""

    nombre: str
    edad_minima: int
    edad_maxima: int | None
    retos: list[RetoSalida]

    @classmethod
    def desde(cls, ruta: Ruta, nombre_seccion: NombreSeccion) -> RutaSalida:
        """Construye la salida de una ruta."""
        return cls(
            nombre=ruta.nombre,
            edad_minima=ruta.edad_minima,
            edad_maxima=ruta.edad_maxima,
            retos=[RetoSalida.desde(r, nombre_seccion) for r in ruta.retos],
        )


class PremioSalida(PremioEntrada):
    """Casilla del recorrido."""

    @classmethod
    def desde(cls, premio: PremioRuta) -> PremioSalida:
        """Construye la salida de un premio."""
        return cls(retos=premio.retos, descripcion=premio.descripcion, puntos=premio.puntos)


class TemporadaSalida(Esquema):
    """Temporada con sus rutas y premios."""

    id: int
    nombre: str
    inicio: date
    fin: date
    puntos_final: int = Field(description="Puntos por completar la ruta (además del sello y el certificado)")
    rutas: list[RutaSalida]
    premios: list[PremioSalida] = Field(description="Casillas antes de completar la ruta")
    empezada: bool = Field(description="True si ya empezó: sus reglas no cambian")
    terminada: bool

    @classmethod
    def desde(cls, temporada: Temporada, hoy: date, nombre_seccion: NombreSeccion) -> TemporadaSalida:
        """Construye la salida de una temporada."""
        return cls(
            id=temporada.id,
            nombre=temporada.nombre,
            inicio=temporada.inicio,
            fin=temporada.fin,
            puntos_final=temporada.puntos_final,
            rutas=[RutaSalida.desde(r, nombre_seccion) for r in temporada.rutas],
            premios=[PremioSalida.desde(p) for p in temporada.premios],
            empezada=temporada.inicio <= hoy,
            terminada=temporada.fin < hoy,
        )


class RetoProgreso(RetoSalida):
    """Reto con lo que lleva hecho el socio."""

    hecho: int = Field(description="Lo que lleva (sin pasar de la cantidad)")
    cumplido: bool


class PremioProgreso(PremioSalida):
    """Casilla con si ya la alcanzó."""

    alcanzado: bool


class SelloSalida(Esquema):
    """Sello de una temporada completada."""

    temporada: int = Field(description="Id de la temporada")
    nombre: str = Field(examples=["Ruta lectora de invierno 2027"])
    fecha: date = Field(description="Día en que la completó")

    @classmethod
    def desde(cls, sello: Sello) -> SelloSalida:
        """Construye la salida de un sello."""
        return cls(temporada=sello.temporada.id, nombre=sello.temporada.nombre, fecha=sello.fecha)


class ProgresoSalida(Esquema):
    """Cómo va el socio en su ruta de la temporada."""

    temporada: int
    nombre: str
    inicio: date
    fin: date
    ruta: str = Field(description="Nombre de su ruta")
    retos: list[RetoProgreso]
    premios: list[PremioProgreso]
    cumplidos: int
    completada: bool
    puntos_final: int
    sello: SelloSalida | None = Field(description="Sello de la temporada si ya la completó (para el certificado)")

    @classmethod
    def desde(cls, progreso: Progreso, sello: Sello | None, nombre_seccion: NombreSeccion) -> ProgresoSalida:
        """Construye la salida de un progreso."""
        t = progreso.temporada
        retos = [
            RetoProgreso(**RetoSalida.desde(e.reto, nombre_seccion).model_dump(), hecho=e.hecho, cumplido=e.cumplido)
            for e in progreso.retos
        ]
        premios = [
            PremioProgreso(**PremioSalida.desde(p).model_dump(), alcanzado=p.retos <= progreso.cumplidos)
            for p in progreso.premios
        ]
        return cls(
            temporada=t.id,
            nombre=t.nombre,
            inicio=t.inicio,
            fin=t.fin,
            ruta=progreso.ruta.nombre,
            retos=retos,
            premios=premios,
            cumplidos=progreso.cumplidos,
            completada=progreso.completada,
            puntos_final=t.puntos_final,
            sello=None if sello is None else SelloSalida.desde(sello),
        )


class MiTemporadaSalida(Esquema):
    """Ruta del socio en la temporada vigente (si hay) y todos sus sellos de temporada."""

    progreso: ProgresoSalida | None = Field(description="Vacío si hoy no hay temporada o ninguna ruta es para su edad")
    sellos: list[SelloSalida] = Field(description="Del más antiguo al más reciente")
