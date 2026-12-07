"""Importar el catálogo desde datos abiertos: registros bibliográficos de otra biblioteca o fuente.

- Los lectores de formato (MARCXML, ISO 2709...) y las consultas en línea (BNE, Open Library)
  viven en infraestructura y entregan ``FichaImportada``: datos ya limpios, sin validar contra
  el dominio. Aquí se convierten en obras y copias con las reglas de siempre.
- Nada es de una biblioteca concreta: qué campo trae las copias, de qué bibliotecas se
  quieren y a qué sección de la nuestra va cada ubicación de origen lo dice un
  ``PerfilImportacion`` (datos, normalmente un fichero JSON).
- Por defecto se simula: se valida todo y se cuenta qué pasaría, pero no se guarda nada.
- Una obra ya catalogada (mismo ISBN) no se repite: solo se añaden sus copias nuevas.
- Se guarda por lotes (cada lote en una transacción), así un fichero enorme no bloquea la base
  y un fallo a mitad deja lo anterior guardado. Volver a importar el mismo fichero no duplica nada.
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Protocol, runtime_checkable

from ..dominio import limites
from ..dominio.ejemplares import Ejemplar
from ..dominio.errores import NoEncontrado
from ..dominio.identificadores import isbn_de
from ..dominio.obras import Contribucion, Libro, Obra, RolAutoria
from ..dominio.secciones import Seccion
from ..dominio.validaciones import validar_entero, validar_tipo
from .puertos import UnidadDeTrabajo
from .servicio import Biblioteca

MAX_EJEMPLOS = 20  # Rechazos que se guardan con detalle en el informe (el resto solo se cuentan).


class FuenteNoDisponible(Exception):
    """Ninguna fuente en línea ha respondido (sin red, caída o demasiado lenta)."""


@dataclass(frozen=True, slots=True)
class CopiaImportada:
    """Una copia tal como viene en el registro de origen.

    Attributes:
        codigo: Código de barras.
        signatura: Signatura de origen (puede traer delante el código de su sección).
        ubicacion: Sección, colección o localización de origen (se traduce con el perfil).
        biblioteca: Biblioteca de origen, en redes con varias. None si no lo indica.
    """

    codigo: str
    signatura: str | None = None
    ubicacion: str | None = None
    biblioteca: str | None = None


@dataclass(frozen=True, slots=True)
class FichaImportada:
    """Registro bibliográfico ya leído y limpio, aún sin validar con las reglas del catálogo.

    Attributes:
        origen: Identificador del registro en la fuente (para el informe), p. ej. "bne:a1234567".
        tipo: "libro" (los demás tipos se rechazan con su motivo).
        titulo: Título propiamente dicho.
        subtitulo: Resto del título, o None.
        anio: Año de publicación, o None si no se pudo leer.
        isbn: ISBN tal como viene (10 o 13), o None.
        paginas: Páginas, o None.
        editorial: Editorial, o None.
        idioma: Código ISO 639-1, o None si no se pudo traducir.
        contribuciones: (nombre, rol) en orden.
        materias: Temas.
        copias: Copias del registro (solo en ficheros de catálogos con ejemplares).
    """

    origen: str
    titulo: str
    tipo: str = "libro"
    subtitulo: str | None = None
    anio: int | None = None
    isbn: str | None = None
    paginas: int | None = None
    editorial: str | None = None
    idioma: str | None = None
    contribuciones: tuple[tuple[str, RolAutoria], ...] = ()
    materias: tuple[str, ...] = ()
    copias: tuple[CopiaImportada, ...] = ()


@dataclass(frozen=True, slots=True)
class RegistroRechazado:
    """Registro que el lector no ha podido convertir en ficha (p. ej. no es un libro).

    Attributes:
        origen: Identificador del registro en la fuente.
        motivo: Por qué, en una frase corta (se agrupan por motivo en el informe).
        titulo: Título, si se pudo leer.
    """

    origen: str
    motivo: str
    titulo: str | None = None


@dataclass(frozen=True)
class PerfilImportacion:
    """Cómo leer y colocar las copias de una fuente concreta. Son datos, no código.

    Args:
        nombre: Nombre del perfil, para el informe.
        campo_copias: Etiqueta MARC del campo de ejemplares (p. ej. "949"); None = sin copias.
        subcampo_codigo: Subcampo con el código de barras.
        subcampo_signatura: Subcampo con la signatura, o None (se propone una).
        subcampo_ubicacion: Subcampo con la sección o localización de origen, o None.
        subcampo_biblioteca: Subcampo con la biblioteca de origen, o None.
        bibliotecas: Solo las copias de estas bibliotecas de origen (vacío = todas).
        secciones: Ubicación de origen -> código de sección nuestra.
        seccion_por_defecto: Sección para ubicaciones sin equivalencia; None = esas copias se rechazan.

    Raises:
        ValueError: Si una etiqueta o subcampo no tiene la forma de MARC.
    """

    nombre: str = "Solo fichas"
    campo_copias: str | None = None
    subcampo_codigo: str = "a"
    subcampo_signatura: str | None = None
    subcampo_ubicacion: str | None = None
    subcampo_biblioteca: str | None = None
    bibliotecas: frozenset[str] = frozenset()
    secciones: Mapping[str, str] = field(default_factory=dict)
    seccion_por_defecto: str | None = None

    def __post_init__(self) -> None:
        if self.campo_copias is not None and not (len(self.campo_copias) == 3 and self.campo_copias.isdigit()):
            raise ValueError('El campo de copias es una etiqueta MARC de 3 cifras, p. ej. "949"')
        for nombre in ("subcampo_codigo", "subcampo_signatura", "subcampo_ubicacion", "subcampo_biblioteca"):
            valor = getattr(self, nombre)
            if valor is not None and not (len(valor) == 1 and valor.isalnum()):
                raise ValueError(f'{nombre} es una letra o cifra, p. ej. "a"')
        object.__setattr__(self, "bibliotecas", frozenset(self.bibliotecas))
        object.__setattr__(
            self,
            "secciones",
            MappingProxyType({k.strip().casefold(): v.strip().upper() for k, v in dict(self.secciones).items()}),
        )
        if self.seccion_por_defecto is not None:
            object.__setattr__(self, "seccion_por_defecto", self.seccion_por_defecto.strip().upper())

    def codigos_de_seccion(self) -> frozenset[str]:
        """Secciones nuestras que usa el perfil (tienen que existir antes de importar)."""
        codigos = set(self.secciones.values())
        if self.seccion_por_defecto:
            codigos.add(self.seccion_por_defecto)
        return frozenset(codigos)

    def seccion_de(self, copia: CopiaImportada) -> str | None:
        """Código de nuestra sección para una copia, o None si no tiene equivalencia."""
        if copia.ubicacion is not None:
            codigo = self.secciones.get(copia.ubicacion.strip().casefold())
            if codigo is not None:
                return codigo
        return self.seccion_por_defecto

    def quiere(self, copia: CopiaImportada) -> bool:
        """True si la copia es de una de las bibliotecas elegidas (o no se filtra)."""
        return not self.bibliotecas or copia.biblioteca in self.bibliotecas


@runtime_checkable
class ConsultaIsbn(Protocol):
    """Fuente en línea que da la ficha de un libro por su ISBN (BNE, Open Library...)."""

    nombre: str

    def buscar(self, isbn: str) -> FichaImportada | None:
        """Ficha del libro, o None si la fuente no lo tiene.

        Raises:
            FuenteNoDisponible: Si la fuente no responde.
        """
        ...


# ============================================================ Signatura
def _letras(palabra: str) -> str:
    """Solo letras, sin tildes: "Saint-Exupéry" -> "SaintExupery"."""
    return "".join(c for c in unicodedata.normalize("NFD", palabra) if c.isalpha())


def _primer_apellido(nombre: str) -> str:
    """Primer apellido de "Nombre Apellido1 Apellido2" o de "Apellido, Nombre" (sin partículas ni iniciales)."""
    if "," in nombre:
        return (nombre.split(",")[0].split() or [""])[0]
    palabras = [p for p in nombre.split() if p.lower() not in PARTICULAS and not re.fullmatch(r"\w\.", p)]
    return palabras[1] if len(palabras) > 1 else (palabras or [""])[0]


def sugerir_signatura(obra: Obra) -> str:
    """Signatura habitual: 3 letras del primer apellido del autor y 3 del título (p. ej. "CER qui").

    Es la misma regla que propone la pantalla de copias (web/comun/signatura.js): sin autor, solo
    las 3 primeras letras del título en mayúsculas.

    Args:
        obra: Obra.

    Returns:
        La signatura.
    """
    palabras = re.split(r"[\s']+", obra.titulo.strip())
    palabra = next((p for p in palabras if _letras(p).lower() not in ARTICULOS), palabras[0])
    titulo = _letras(palabra)[:3]
    if not obra.autores:
        return titulo.upper() or "XXX"
    return f"{_letras(_primer_apellido(obra.autores[0]))[:3].upper() or 'XXX'} {titulo.lower()}".strip()


ARTICULOS = frozenset(
    {
        "el",
        "la",
        "los",
        "las",
        "lo",
        "un",
        "una",
        "unos",
        "unas",
        "the",
        "a",
        "an",
        "le",
        "les",
        "l",
        "il",
        "der",
        "die",
        "das",
    }
)
PARTICULAS = frozenset({"de", "del", "la", "las", "los", "y", "i", "van", "von", "der", "da", "di", "du", "le"})


def _signatura(copia: CopiaImportada, seccion: Seccion, obra: Obra) -> str:
    """Signatura de la copia: la de origen sin el código de sección delante, o una propuesta."""
    texto = (copia.signatura or "").strip()
    prefijo = seccion.codigo + " "
    if texto.upper().startswith(prefijo):
        texto = texto[len(prefijo) :].strip()
    if not texto or len(texto) > limites.SIGNATURA:
        return sugerir_signatura(obra)
    return texto


# ============================================================ Informe
@dataclass
class InformeImportacion:
    """Lo que ha pasado (o pasaría, al simular) con un fichero.

    Attributes:
        aplicado: False si fue una simulación.
        leidos: Registros leídos.
        obras_nuevas: Fichas nuevas en el catálogo.
        obras_existentes: Registros cuyo ISBN ya estaba (se añaden solo sus copias).
        copias_nuevas: Copias dadas de alta.
        copias_existentes: Copias cuyo código ya estaba.
        copias_fuera: Copias de otras bibliotecas (filtradas por el perfil).
        rechazados: Registros rechazados por motivo.
        copias_rechazadas: Copias rechazadas por motivo.
        ejemplos: Primeros rechazos con detalle: (origen, título, motivo).
    """

    aplicado: bool = False
    leidos: int = 0
    obras_nuevas: int = 0
    obras_existentes: int = 0
    copias_nuevas: int = 0
    copias_existentes: int = 0
    copias_fuera: int = 0
    rechazados: Counter[str] = field(default_factory=Counter)
    copias_rechazadas: Counter[str] = field(default_factory=Counter)
    ejemplos: list[tuple[str, str, str]] = field(default_factory=list)

    def rechazar(self, origen: str, titulo: str | None, motivo: str) -> None:
        """Anota un registro rechazado."""
        self.rechazados[motivo] += 1
        if len(self.ejemplos) < MAX_EJEMPLOS:
            self.ejemplos.append((origen, titulo or "", motivo))

    def texto(self) -> str:
        """Resumen legible para la consola."""
        lineas = [
            "Importación aplicada" if self.aplicado else "Simulación (no se ha guardado nada; usa --aplicar)",
            f"  Registros leídos: {self.leidos}",
            f"  Obras nuevas: {self.obras_nuevas}   ya en el catálogo: {self.obras_existentes}",
            f"  Copias nuevas: {self.copias_nuevas}   ya existentes: {self.copias_existentes}"
            f"   de otras bibliotecas: {self.copias_fuera}",
            f"  Registros rechazados: {sum(self.rechazados.values())}",
        ]
        lineas += [f"    {n:>6}  {motivo}" for motivo, n in self.rechazados.most_common()]
        if self.copias_rechazadas:
            lineas.append(f"  Copias rechazadas: {sum(self.copias_rechazadas.values())}")
            lineas += [f"    {n:>6}  {motivo}" for motivo, n in self.copias_rechazadas.most_common()]
        return "\n".join(lineas)


class _Deshacer(Exception):
    """Fuerza el ROLLBACK de un lote simulado."""


# ============================================================ Servicio
class ServicioImportacion:
    """Convierte fichas importadas en obras y copias del catálogo.

    Args:
        uow: Unidad de trabajo (cada lote es una transacción suya).
        biblioteca: Biblioteca sobre la misma unidad de trabajo (sus reglas validan cada alta).
        consultas: Fuentes en línea por ISBN, en orden de preferencia.

    Raises:
        TypeError: Si `uow` o `biblioteca` no son del tipo esperado.
    """

    def __init__(self, uow: UnidadDeTrabajo, biblioteca: Biblioteca, consultas: Iterable[ConsultaIsbn] = ()) -> None:
        self._uow = validar_tipo(uow, UnidadDeTrabajo, "La unidad de trabajo")
        self._bib = validar_tipo(biblioteca, Biblioteca, "La biblioteca")
        self._consultas = tuple(validar_tipo(c, ConsultaIsbn, "Cada consulta") for c in consultas)

    # ------------------------------------------------------------ por ISBN
    @property
    def hay_consultas(self) -> bool:
        """True si hay alguna fuente en línea configurada."""
        return bool(self._consultas)

    def buscar_isbn(self, isbn: str) -> tuple[FichaImportada, str] | None:
        """Ficha de un libro en la primera fuente que lo tenga (para rellenar el formulario de catalogar).

        Args:
            isbn: ISBN-10 o ISBN-13.

        Returns:
            (ficha, nombre de la fuente), o None si ninguna lo tiene.

        Raises:
            ValueError: Si el ISBN no es válido (no se pregunta a nadie).
            FuenteNoDisponible: Si no hay fuentes configuradas o ninguna respondió.
        """
        codigo = isbn_de(isbn).valor
        if not self._consultas:
            raise FuenteNoDisponible("No hay fuentes en línea configuradas (BIBLIOTECA_FUENTES_ISBN)")
        fallos = []
        for consulta in self._consultas:
            try:
                ficha = consulta.buscar(codigo)
            except FuenteNoDisponible as error:
                fallos.append(f"{consulta.nombre}: {error}")
                continue
            if ficha is not None:
                return ficha, consulta.nombre
        if len(fallos) == len(self._consultas):
            raise FuenteNoDisponible("; ".join(fallos))
        return None

    # ------------------------------------------------------------ por fichero
    def _secciones(self, perfil: PerfilImportacion) -> dict[str, Seccion]:
        """Secciones del perfil, comprobando que existen y están activas antes de empezar."""
        secciones = {}
        for codigo in perfil.codigos_de_seccion():
            seccion = self._bib.obtener_seccion(codigo)
            if not seccion.activa:
                raise NoEncontrado(f"La sección {codigo} del perfil está retirada")
            secciones[codigo] = seccion
        return secciones

    def importar(
        self,
        registros: Iterable[FichaImportada | RegistroRechazado],
        perfil: PerfilImportacion,
        *,
        aplicar: bool = False,
        lote: int = 200,
    ) -> InformeImportacion:
        """Importa (o simula importar) los registros de un fichero.

        Args:
            registros: Lo que da un lector de formato.
            perfil: Cómo tratar las copias.
            aplicar: True para guardar; False (por defecto) solo simula.
            lote: Registros por transacción.

        Returns:
            El informe.

        Raises:
            NoEncontrado: Si el perfil usa una sección que no existe o está retirada.
        """
        validar_tipo(perfil, PerfilImportacion, "El perfil")
        validar_tipo(aplicar, bool, "Aplicar")
        validar_entero(lote, "El lote", minimo=1, maximo=10_000)
        secciones = self._secciones(perfil)
        informe = InformeImportacion(aplicado=aplicar)
        vistos_isbn: set[tuple] = set()  # Claves de obras nuevas ya contadas (también al simular).
        vistos_codigo: set[str] = set()
        pendiente: list[FichaImportada | RegistroRechazado] = []
        for registro in registros:
            pendiente.append(registro)
            if len(pendiente) >= lote:
                self._lote(pendiente, perfil, secciones, informe, vistos_isbn, vistos_codigo)
                pendiente = []
        if pendiente:
            self._lote(pendiente, perfil, secciones, informe, vistos_isbn, vistos_codigo)
        return informe

    def _lote(
        self,
        registros: list[FichaImportada | RegistroRechazado],
        perfil: PerfilImportacion,
        secciones: dict[str, Seccion],
        informe: InformeImportacion,
        vistos_isbn: set[tuple],
        vistos_codigo: set[str],
    ) -> None:
        """Procesa un lote en una transacción (deshecha al simular)."""
        uow = self._uow
        try:
            with uow:
                for registro in registros:
                    informe.leidos += 1
                    if isinstance(registro, RegistroRechazado):
                        informe.rechazar(registro.origen, registro.titulo, registro.motivo)
                        continue
                    self._ficha(registro, perfil, secciones, informe, vistos_isbn, vistos_codigo)
                if not informe.aplicado:
                    raise _Deshacer
        except _Deshacer:
            pass

    def _ficha(
        self,
        ficha: FichaImportada,
        perfil: PerfilImportacion,
        secciones: dict[str, Seccion],
        informe: InformeImportacion,
        vistos_isbn: set[tuple],
        vistos_codigo: set[str],
    ) -> None:
        """Da de alta una ficha y sus copias (dentro de la transacción del lote)."""
        try:
            libro = libro_desde(ficha)
        except (TypeError, ValueError) as error:
            informe.rechazar(ficha.origen, ficha.titulo, str(error))
            return
        guardada = self._uow.obras.ya_catalogada(libro)
        if guardada is not None or libro.clave_catalogo in vistos_isbn:
            informe.obras_existentes += 1
            obra = guardada
        else:
            vistos_isbn.add(libro.clave_catalogo)
            self._bib.agregar_obra(libro)
            informe.obras_nuevas += 1
            obra = libro
        copias = []
        for copia in ficha.copias:
            if not perfil.quiere(copia):
                informe.copias_fuera += 1
                continue
            codigo = copia.codigo.strip().upper()
            if self._uow.ejemplares.obtener(codigo) is not None or codigo in vistos_codigo:
                informe.copias_existentes += 1
                continue
            seccion = secciones.get(perfil.seccion_de(copia) or "")
            if seccion is None:
                informe.copias_rechazadas[f"Ubicación sin sección equivalente: {copia.ubicacion or '(vacía)'}"] += 1
                continue
            if obra is None:  # Repetida dentro de una simulación: la obra no llegó a guardarse.
                informe.copias_nuevas += 1
                vistos_codigo.add(codigo)
                continue
            try:
                copias.append(Ejemplar(codigo, obra, seccion, _signatura(copia, seccion, obra)))
            except (TypeError, ValueError) as error:
                informe.copias_rechazadas[str(error)] += 1
                continue
            vistos_codigo.add(codigo)
        if copias:
            self._bib.agregar_ejemplares(*copias)
            informe.copias_nuevas += len(copias)


def libro_desde(ficha: FichaImportada) -> Libro:
    """Convierte una ficha en un Libro, con las validaciones de siempre.

    Args:
        ficha: Ficha importada.

    Returns:
        El libro (sin guardar).

    Raises:
        ValueError: Si falta algo obligatorio (ISBN, año, páginas, idioma) o no es válido.
    """
    if ficha.tipo != "libro":
        raise ValueError(f"Tipo de obra que aún no se importa: {ficha.tipo}")
    if not ficha.isbn:
        raise ValueError("Sin ISBN")
    if ficha.anio is None:
        raise ValueError("Sin año de publicación")
    if ficha.paginas is None:
        raise ValueError("Sin número de páginas")
    if ficha.idioma is None:
        raise ValueError("Idioma no admitido en el catálogo")
    materias = tuple(dict.fromkeys(m[: limites.MATERIA] for m in ficha.materias if m))
    return Libro(
        ficha.titulo[: limites.TITULO],
        ficha.anio,
        isbn_de(ficha.isbn),
        paginas=ficha.paginas,
        subtitulo=ficha.subtitulo[: limites.TITULO] if ficha.subtitulo else None,
        editorial=ficha.editorial[: limites.EDITORIAL] if ficha.editorial else None,
        idioma=ficha.idioma,
        materias=materias,
        contribuciones=[Contribucion(n[: limites.NOMBRE_PERSONA], r) for n, r in ficha.contribuciones],
    )
