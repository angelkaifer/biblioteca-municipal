"""Esquemas de las actividades: ficha, plazas, inscripciones, asistencia y valoraciones.

Las horas que llegan sin zona (p. ej. de un formulario, "2026-12-11T18:00") se entienden en
hora de Madrid; con zona, se respetan. Las de salida van siempre con zona.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Any, ClassVar

from pydantic import AfterValidator, Field

from ...aplicacion.actividades import Opinion, Plazas, ResumenCategoria
from ...dominio import limites
from ...dominio.actividades import (
    MAX_AFORO,
    MAX_EDAD_MINIMA,
    MAX_HORAS_CIERRE,
    MAX_PUNTOS_ASISTENCIA,
    Actividad,
    EstadoActividad,
    EstadoInscripcion,
    Inscripcion,
    Valoracion,
)
from ...dominio.utilidades import ZONA_HORARIA
from .comunes import Esquema, nombres


def _en_madrid(instante: datetime) -> datetime:
    """Sin zona horaria = hora de Madrid."""
    return instante.replace(tzinfo=ZONA_HORARIA) if instante.tzinfo is None else instante


Instante = Annotated[datetime, AfterValidator(_en_madrid), Field(examples=["2026-12-11T18:00"])]


class _Ficha(Esquema):
    """Campos opcionales de la ficha (comunes al alta)."""

    descripcion: str | None = Field(None, max_length=limites.DESCRIPCION_ACTIVIDAD)
    publico: str = Field(
        "Todos los públicos",
        min_length=1,
        max_length=limites.PUBLICO_ACTIVIDAD,
        examples=["Adultos", "Familias con niños de 4 a 8 años"],
    )
    edad_minima: int = Field(0, ge=0, le=MAX_EDAD_MINIMA, description="Edad mínima para apuntarse (0 = cualquiera)")
    accesibilidad: str | None = Field(
        None, max_length=limites.ACCESIBILIDAD, examples=["Sala accesible en silla de ruedas; bucle magnético"]
    )
    aforo: int | None = Field(None, ge=1, le=MAX_AFORO, description="Plazas; vacío = sin límite")
    con_inscripcion: bool = Field(True, description="False = no hace falta apuntarse, basta con venir")
    horas_cierre: int = Field(2, ge=0, le=MAX_HORAS_CIERRE, description="Horas antes del comienzo en que se cierran")
    puntos_asistencia: int = Field(20, ge=0, le=MAX_PUNTOS_ASISTENCIA, description="Puntos del plan por asistir")


class ActividadCrear(_Ficha):
    """Alta de una actividad."""

    titulo: str = Field(min_length=1, max_length=limites.TITULO_ACTIVIDAD, examples=["Club de lectura: Nada"])
    categoria: str = Field(min_length=1, max_length=limites.CATEGORIA_ACTIVIDAD, examples=["Club de lectura"])
    inicio: Instante
    fin: Instante
    lugar: str = Field(min_length=1, max_length=limites.LUGAR, examples=["Sala polivalente"])

    def a_datos(self) -> dict[str, Any]:
        """Argumentos para ServicioActividades.crear."""
        return self.model_dump()


class ActividadCambio(Esquema):
    """Cambios en la ficha: solo los campos enviados (``aforo: null`` quita el límite)."""

    titulo: str | None = Field(None, min_length=1, max_length=limites.TITULO_ACTIVIDAD)
    categoria: str | None = Field(None, min_length=1, max_length=limites.CATEGORIA_ACTIVIDAD)
    inicio: Instante | None = None
    fin: Instante | None = None
    lugar: str | None = Field(None, min_length=1, max_length=limites.LUGAR)
    descripcion: str | None = Field(None, max_length=limites.DESCRIPCION_ACTIVIDAD)
    publico: str | None = Field(None, min_length=1, max_length=limites.PUBLICO_ACTIVIDAD)
    edad_minima: int | None = Field(None, ge=0, le=MAX_EDAD_MINIMA)
    accesibilidad: str | None = Field(None, max_length=limites.ACCESIBILIDAD)
    aforo: int | None = Field(None, ge=1, le=MAX_AFORO)
    con_inscripcion: bool | None = None
    horas_cierre: int | None = Field(None, ge=0, le=MAX_HORAS_CIERRE)
    puntos_asistencia: int | None = Field(None, ge=0, le=MAX_PUNTOS_ASISTENCIA)

    # Estos admiten null para vaciarlos; en el resto, null es "no lo cambies".
    ANULABLES: ClassVar[frozenset[str]] = frozenset({"descripcion", "accesibilidad", "aforo"})

    def a_cambios(self) -> dict[str, Any]:
        """Cambios para ServicioActividades.modificar."""
        return {
            campo: valor
            for campo, valor in self.model_dump(exclude_unset=True).items()
            if valor is not None or campo in self.ANULABLES
        }


class NuevaSesion(Esquema):
    """Horario de una copia de la actividad."""

    inicio: Instante
    fin: Instante


class Cancelacion(Esquema):
    """Motivo de la cancelación, que se envía a los apuntados."""

    motivo: str = Field(
        min_length=1, max_length=limites.MOTIVO_CANCELACION, examples=["La autora no puede venir por enfermedad"]
    )


class PlazasSalida(Esquema):
    """Ocupación."""

    aforo: int | None
    ocupadas: int
    libres: int | None = Field(description="Vacío si no hay límite")
    en_espera: int

    @classmethod
    def desde(cls, plazas: Plazas) -> PlazasSalida:
        """Convierte la ocupación."""
        return cls(aforo=plazas.aforo, ocupadas=plazas.ocupadas, libres=plazas.libres, en_espera=plazas.en_espera)


class ActividadSalida(Esquema):
    """Ficha pública de una actividad: sin datos de quién se apunta."""

    id: int
    titulo: str
    categoria: str
    descripcion: str | None
    inicio: datetime
    fin: datetime
    dia: date = Field(description="Día en Madrid")
    lugar: str
    publico: str
    edad_minima: int
    accesibilidad: str | None
    con_inscripcion: bool
    horas_cierre: int
    cierre_inscripcion: datetime
    puntos_asistencia: int
    estado: nombres(EstadoActividad)  # type: ignore[valid-type]
    motivo_cancelacion: str | None
    empezada: bool = Field(description="Si ya ha empezado (ya no se puede dar de baja nadie)")
    terminada: bool = Field(description="Si ya ha terminado")
    inscripcion_abierta: bool = Field(description="Si ahora mismo se puede apuntar alguien")
    motivo_cerrada: str | None = Field(description="Por qué no se puede apuntar, si no se puede")
    plazas: PlazasSalida
    valoraciones: int
    media: Decimal | None = Field(description="Media de estrellas; solo a partir de 3 valoraciones", examples=["4.3"])

    @classmethod
    def desde(cls, actividad: Actividad, plazas: Plazas, opinion: Opinion, ahora: datetime) -> ActividadSalida:
        """Convierte una actividad con su ocupación y su valoración."""
        motivo = actividad.motivo_para_no_inscribir(ahora)
        a = actividad
        return cls(
            id=a.id,
            titulo=a.titulo,
            categoria=a.categoria,
            descripcion=a.descripcion,
            inicio=a.inicio.astimezone(ZONA_HORARIA),
            fin=a.fin.astimezone(ZONA_HORARIA),
            dia=a.dia,
            lugar=a.lugar,
            publico=a.publico,
            edad_minima=a.edad_minima,
            accesibilidad=a.accesibilidad,
            con_inscripcion=a.con_inscripcion,
            horas_cierre=a.horas_cierre,
            cierre_inscripcion=a.cierre_inscripcion.astimezone(ZONA_HORARIA),
            puntos_asistencia=a.puntos_asistencia,
            estado=a.estado.name,
            motivo_cancelacion=a.motivo_cancelacion,
            empezada=a.empezada(ahora),
            terminada=a.terminada(ahora),
            inscripcion_abierta=motivo is None,
            motivo_cerrada=motivo,
            plazas=PlazasSalida.desde(plazas),
            valoraciones=opinion.valoraciones,
            media=opinion.media if opinion.publica else None,
        )


class InscripcionCrear(Esquema):
    """A quién se apunta (el socio, a sí mismo; el personal, a cualquiera)."""

    socio_id: int = Field(ge=1)


class InscripcionSalida(Esquema):
    """Un socio en una actividad (lista para el personal)."""

    id: int
    actividad_id: int
    socio_id: int
    socio_nombre: str
    estado: nombres(EstadoInscripcion)  # type: ignore[valid-type]
    creada: datetime
    plaza_desde: datetime | None
    desde_espera: bool
    baja_el: datetime | None
    asistio: bool | None = Field(description="Vacío = sin marcar")
    puesto_espera: int | None = Field(description="Puesto en la lista de espera (1 = el siguiente)")

    @classmethod
    def desde(cls, i: Inscripcion, puesto: int | None = None) -> InscripcionSalida:
        """Convierte una inscripción."""
        return cls(
            id=i.id,
            actividad_id=i.actividad.id,
            socio_id=i.socio.id,
            socio_nombre=i.socio.nombre_completo,
            estado=i.estado.name,
            creada=i.creada,
            plaza_desde=i.plaza_desde,
            desde_espera=i.desde_espera,
            baja_el=i.baja_el,
            asistio=i.asistio,
            puesto_espera=puesto,
        )


class Asistencia(Esquema):
    """Si vino. Quien viene sin apuntarse entra si queda sitio."""

    asistio: bool


class ValoracionCrear(Esquema):
    """Valoración de quien asistió."""

    socio_id: int = Field(ge=1)
    estrellas: int = Field(ge=1, le=5)
    comentario: str | None = Field(
        None, max_length=limites.COMENTARIO_VALORACION, description="Solo lo lee el personal"
    )


class ValoracionSalida(Esquema):
    """Valoración con comentario (solo personal)."""

    socio_id: int
    socio_nombre: str
    estrellas: int
    comentario: str | None
    fecha: date

    @classmethod
    def desde(cls, v: Valoracion) -> ValoracionSalida:
        """Convierte una valoración."""
        return cls(
            socio_id=v.socio.id,
            socio_nombre=v.socio.nombre_completo,
            estrellas=v.estrellas,
            comentario=v.comentario,
            fecha=v.fecha,
        )


class MiActividadSalida(Esquema):
    """Una actividad vista por el socio apuntado."""

    actividad: ActividadSalida
    estado: nombres(EstadoInscripcion)  # type: ignore[valid-type]
    puesto_espera: int | None
    asistio: bool | None
    inasistencia: bool = Field(description="Tenía plaza y no consta que viniera (solo informa)")
    puede_valorar: bool
    ultimo_dia_para_valorar: date
    estrellas: int | None = Field(description="Su valoración, si ya la dejó")


class ResumenCategoriaSalida(Esquema):
    """Balance de una categoría (actividades ya celebradas)."""

    categoria: str
    actividades: int
    inscritos: int
    asistentes: int
    valoraciones: int
    media: Decimal | None

    @classmethod
    def desde(cls, r: ResumenCategoria) -> ResumenCategoriaSalida:
        """Convierte una fila del resumen (el personal ve la media aunque haya pocas valoraciones)."""
        return cls(
            categoria=r.categoria,
            actividades=r.actividades,
            inscritos=r.inscritos,
            asistentes=r.asistentes,
            valoraciones=r.opinion.valoraciones,
            media=r.opinion.media,
        )
