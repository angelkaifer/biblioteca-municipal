"""Esquemas de obras: alta por tipo (unión discriminada), cambios y salida."""

from __future__ import annotations

from datetime import date
from typing import Annotated, Any, Literal

from pydantic import Field

from ...dominio import limites
from ...dominio.ejemplares import Ejemplar
from ...dominio.idiomas import IDIOMAS
from ...dominio.obras import Audiovisual, Contribucion, FormatoAudiovisual, Libro, Obra, Revista, RolAutoria
from .comunes import Dinero, Esquema, nombres
from .secciones import SeccionResumen


class ContribucionEsquema(Esquema):
    """Persona y papel en la obra."""

    nombre: str = Field(max_length=limites.NOMBRE_PERSONA, examples=["Miguel de Cervantes"])
    rol: nombres(RolAutoria) = "AUTOR"  # type: ignore[valid-type]

    def a_dominio(self) -> Contribucion:
        """Contribución del dominio."""
        return Contribucion(self.nombre, RolAutoria[self.rol])


class _ObraComun(Esquema):
    """Datos comunes a todos los tipos de obra."""

    titulo: str = Field(max_length=limites.TITULO)
    subtitulo: str | None = Field(None, max_length=limites.TITULO)
    idioma: str = Field("es", min_length=2, max_length=2)
    editorial: str | None = Field(None, max_length=limites.EDITORIAL)
    contribuciones: list[ContribucionEsquema] = []
    materias: list[Annotated[str, Field(max_length=limites.MATERIA)]] = []

    def _comunes(self) -> dict[str, Any]:
        """Argumentos comunes para el constructor del dominio."""
        return {
            "subtitulo": self.subtitulo,
            "idioma": self.idioma,
            "editorial": self.editorial,
            "contribuciones": [c.a_dominio() for c in self.contribuciones],
            "materias": self.materias,
        }


class LibroCrear(_ObraComun):
    """Alta de un libro."""

    tipo: Literal["libro"]
    anio: int
    isbn: str = Field(examples=["978-84-376-0494-7"])
    paginas: int
    edicion: int | None = None

    def a_dominio(self) -> Libro:
        """Libro del dominio (valida ISBN, año, páginas...)."""
        return Libro(self.titulo, self.anio, self.isbn, paginas=self.paginas, edicion=self.edicion, **self._comunes())


class RevistaCrear(_ObraComun):
    """Alta de un número de revista."""

    tipo: Literal["revista"]
    issn: str = Field(examples=["0210-1440"])
    numero: int
    fecha_publicacion: date

    def a_dominio(self) -> Revista:
        """Revista del dominio."""
        return Revista(self.titulo, self.issn, self.numero, self.fecha_publicacion, **self._comunes())


class AudiovisualCrear(_ObraComun):
    """Alta de una película o documental."""

    tipo: Literal["audiovisual"]
    anio: int
    ean: str
    formato: nombres(FormatoAudiovisual)  # type: ignore[valid-type]
    duracion_min: int
    edad_minima: int = 0

    def a_dominio(self) -> Audiovisual:
        """Audiovisual del dominio."""
        return Audiovisual(
            self.titulo,
            self.anio,
            self.ean,
            formato=FormatoAudiovisual[self.formato],
            duracion_min=self.duracion_min,
            edad_minima=self.edad_minima,
            **self._comunes(),
        )


# El campo "tipo" decide qué esquema se aplica y, con él, qué datos son obligatorios.
ObraCrear = Annotated[LibroCrear | RevistaCrear | AudiovisualCrear, Field(discriminator="tipo")]


class ObraCambios(Esquema):
    """Corrección de una obra: solo se envía lo que cambia. Lo que no aplica a su tipo da 422."""

    titulo: str | None = Field(None, max_length=limites.TITULO)
    subtitulo: str | None = Field(None, max_length=limites.TITULO)
    anio: int | None = None
    idioma: str | None = Field(None, min_length=2, max_length=2)
    editorial: str | None = Field(None, max_length=limites.EDITORIAL)
    contribuciones: list[ContribucionEsquema] | None = None
    materias: list[Annotated[str, Field(max_length=limites.MATERIA)]] | None = None
    paginas: int | None = None
    edicion: int | None = None
    formato: nombres(FormatoAudiovisual) | None = None  # type: ignore[valid-type]
    duracion_min: int | None = None
    edad_minima: int | None = None

    def a_cambios(self) -> dict[str, Any]:
        """Cambios enviados, ya con tipos del dominio (lo no enviado no se toca)."""
        cambios = self.model_dump(exclude_unset=True)
        if "contribuciones" in cambios:
            cambios["contribuciones"] = [c.a_dominio() for c in self.contribuciones or ()]
        if cambios.get("formato") is not None:
            cambios["formato"] = FormatoAudiovisual[cambios["formato"]]
        return cambios


class Disponibilidad(Esquema):
    """Cuántas copias hay y cuántas se pueden llevar ahora (sin contar las de baja)."""

    disponibles: int
    total: int


def _identidad(obra: Obra) -> dict[str, Any]:
    """Lo que identifica una obra al buscarla: común a la ficha y a la copia local del quiosco."""
    return {
        "id": obra.id,
        "tipo": obra.tipo.lower(),
        "titulo": obra.titulo,
        "subtitulo": obra.subtitulo,
        "anio": obra.anio,
        "materias": sorted(obra.materias),
        "contribuciones": [ContribucionEsquema(nombre=c.nombre, rol=c.rol.name) for c in obra.contribuciones],
    }


class ObraSalida(Esquema):
    """Obra del catálogo con los datos de su tipo. No contiene datos de personas usuarias."""

    id: int
    tipo: Literal["libro", "revista", "audiovisual"]
    titulo: str
    subtitulo: str | None
    anio: int
    idioma: str
    editorial: str | None
    contribuciones: list[ContribucionEsquema]
    materias: list[str]
    isbn: str | None = None
    paginas: int | None = None
    edicion: int | None = None
    issn: str | None = None
    numero: int | None = None
    fecha_publicacion: date | None = None
    ean: str | None = None
    formato: str | None = None
    duracion_min: int | None = None
    edad_minima: int
    plazo_prestamo_dias: int
    multa_diaria: Dinero
    disponibilidad: Disponibilidad

    @classmethod
    def desde(cls, obra: Obra, disponibilidad: Disponibilidad) -> ObraSalida:
        """Construye la salida de una obra.

        Args:
            obra: Obra del dominio.
            disponibilidad: Copias disponibles y totales.

        Returns:
            El esquema.
        """
        datos: dict[str, Any] = {
            **_identidad(obra),
            "idioma": obra.idioma,
            "editorial": obra.editorial,
            "edad_minima": obra.edad_minima,
            "plazo_prestamo_dias": obra.plazo_prestamo,
            "multa_diaria": obra.multa_diaria,
            "disponibilidad": disponibilidad,
        }
        if isinstance(obra, Libro):
            datos |= {"isbn": obra.isbn.valor, "paginas": obra.paginas, "edicion": obra.edicion}
        elif isinstance(obra, Revista):
            datos |= {"issn": obra.issn.valor, "numero": obra.numero, "fecha_publicacion": obra.fecha_publicacion}
        elif isinstance(obra, Audiovisual):
            datos |= {"ean": obra.ean.valor, "formato": obra.formato.name, "duracion_min": obra.duracion_min}
        return cls(**datos)


class Opcion(Esquema):
    """Un valor admitido: el código que se envía y el nombre que se muestra."""

    codigo: str
    nombre: str


class VocabulariosSalida(Esquema):
    """Listas cerradas del catálogo para los desplegables de los formularios."""

    idiomas: list[Opcion]
    roles_autoria: list[Opcion]
    formatos: list[Opcion]

    @classmethod
    def desde_dominio(cls) -> VocabulariosSalida:
        """Construye las listas desde el dominio, que es la única fuente."""
        return cls(
            idiomas=[Opcion(codigo=c, nombre=n) for c, n in IDIOMAS.items()],
            roles_autoria=[Opcion(codigo=r.name, nombre=r.value) for r in RolAutoria],
            formatos=[Opcion(codigo=f.name, nombre=f.value) for f in FormatoAudiovisual],
        )


class MateriaSalida(Esquema):
    """Tema del catálogo y cuántas obras tiene."""

    materia: str
    obras: int


class SitioLocal(Esquema):
    """Dónde suele estar una obra: sección y tejuelo, sin decir si la copia está libre ahora."""

    seccion: str = Field(description="Código de la sección (ver `secciones`)")
    ubicacion: str = Field(description="Código de la sección y signatura, como en el tejuelo")
    solo_sala: bool


class ObraLocal(Esquema):
    """Obra en la copia local del catálogo: lo justo para buscarla y encontrarla en la estantería."""

    id: int
    tipo: Literal["libro", "revista", "audiovisual"]
    titulo: str
    subtitulo: str | None
    anio: int
    contribuciones: list[ContribucionEsquema]
    materias: list[str]
    sitios: list[SitioLocal]


class CatalogoLocal(Esquema):
    """Catálogo completo para que el quiosco siga buscando sin conexión con el servidor.

    No dice qué copias están prestadas (eso cambia a cada momento) ni nada de personas usuarias.
    """

    secciones: list[SeccionResumen]
    obras: list[ObraLocal]

    @classmethod
    def desde(cls, catalogo: tuple[tuple[Obra, tuple[Ejemplar, ...]], ...]) -> CatalogoLocal:
        """Construye la copia local.

        Args:
            catalogo: Cada obra con sus copias en el catálogo (ver ``Biblioteca.catalogo_con_copias``).

        Returns:
            El esquema, con un sitio por tejuelo distinto y solo las secciones que se usan.
        """
        secciones: dict[str, SeccionResumen] = {}
        obras = []
        for obra, copias in catalogo:
            sitios: dict[str, SitioLocal] = {}
            for c in copias:
                secciones.setdefault(c.seccion.codigo, SeccionResumen.desde(c.seccion))
                sitios.setdefault(
                    c.ubicacion, SitioLocal(seccion=c.seccion.codigo, ubicacion=c.ubicacion, solo_sala=c.solo_sala)
                )
            obras.append(ObraLocal(**_identidad(obra), sitios=list(sitios.values())))
        return cls(secciones=sorted(secciones.values(), key=lambda s: s.codigo), obras=obras)
