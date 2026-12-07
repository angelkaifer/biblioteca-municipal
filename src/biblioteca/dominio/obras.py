"""Catálogo: la Obra (qué es) y sus tipos. Las copias físicas están en ejemplares.py.

Plazo, tarifa diaria y valor de reposición por defecto dependen del tipo de obra
(polimorfismo): una biblioteca real cobra igual el retraso de cualquier libro.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import Enum
from typing import Any, Iterable

from . import limites
from .entidad import Editable, EntidadConId
from .identificadores import Ean, Isbn, Issn, como_identificador
from .idiomas import validar_idioma
from .utilidades import hoy
from .validaciones import (
    validar_coleccion,
    validar_entero,
    validar_fecha,
    validar_opcional,
    validar_texto,
    validar_tipo,
)

# Tipos de obra del catálogo, como los nombra la base de datos y la API (Obra.tipo en minúsculas).
TIPOS_OBRA = ("libro", "revista", "audiovisual")


class RolAutoria(Enum):
    """Papel de una persona en una obra."""

    AUTOR = "autor"
    TRADUCTOR = "traductor"
    ILUSTRADOR = "ilustrador"
    DIRECTOR = "director"
    INTERPRETE = "intérprete"


@dataclass(frozen=True, slots=True)
class Contribucion:
    """Una persona y su papel en la obra. Objeto de valor inmutable.

    Args:
        nombre: Nombre de la persona.
        rol: Papel en la obra. Por defecto, AUTOR.

    Raises:
        TypeError: Si el nombre no es texto o el rol no es un RolAutoria.
        ValueError: Si el nombre está vacío.
    """

    nombre: str
    rol: RolAutoria = RolAutoria.AUTOR

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "nombre", validar_texto(self.nombre, "El nombre de la contribución", limites.NOMBRE_PERSONA)
        )
        validar_tipo(self.rol, RolAutoria, "El rol")

    def __str__(self) -> str:
        return f"{self.nombre} ({self.rol.value})"


class Obra(EntidadConId, Editable, ABC):
    """Lo que es la cosa, sin importar cuántas copias haya. Nunca se crea una Obra a secas.

    Args:
        titulo: Título.
        anio: Año de publicación, entre 1450 y el actual.
        contribuciones: Personas que participan y su papel.
        idioma: Código ISO 639-1 de un idioma admitido (``idiomas.IDIOMAS``). Por defecto, "es".
        editorial: Editorial o productora. Opcional.
        materias: Temas para buscar; se eliminan duplicados.
        subtitulo: Subtítulo. Opcional.

    Raises:
        TypeError: Si algún argumento no es del tipo esperado.
        ValueError: Si un texto está vacío, el año está fuera de rango o el idioma
            no tiene 2 letras.
    """

    CAMPOS_EDITABLES = frozenset({"titulo", "subtitulo", "anio", "contribuciones", "idioma", "editorial", "materias"})

    def __init__(
        self,
        titulo: str,
        anio: int,
        *,
        contribuciones: Iterable[Contribucion] = (),
        idioma: str = "es",
        editorial: str | None = None,
        materias: Iterable[str] = (),
        subtitulo: str | None = None,
    ) -> None:
        self.titulo = titulo
        self.subtitulo = subtitulo
        self.anio = anio
        self.contribuciones = contribuciones
        self.idioma = idioma
        self.editorial = editorial
        self.materias = materias
        self._id = None  # Lo asigna el repositorio al guardar (ver EntidadConId).

    # --- propiedades con validación ---
    @property
    def titulo(self) -> str:
        """Título de la obra.

        Raises:
            TypeError: Si se asigna algo que no es texto.
            ValueError: Si se asigna un texto vacío.
        """
        return self._titulo

    @titulo.setter
    def titulo(self, valor: str) -> None:
        self._titulo = validar_texto(valor, "El título", limites.TITULO)

    @property
    def subtitulo(self) -> str | None:
        """Subtítulo, o None.

        Raises:
            TypeError: Si se asigna algo que no es texto ni None.
            ValueError: Si se asigna un texto vacío.
        """
        return self._subtitulo

    @subtitulo.setter
    def subtitulo(self, valor: str | None) -> None:
        self._subtitulo = validar_opcional(valor, validar_texto, "El subtítulo", limites.TITULO)

    @property
    def anio(self) -> int:
        """Año de publicación.

        Raises:
            TypeError: Si se asigna algo que no es un entero.
            ValueError: Si es anterior a 1450 o posterior al año actual.
        """
        return self._anio

    @anio.setter
    def anio(self, valor: int) -> None:
        # 1450: imprenta de Gutenberg. Tope: el año en curso en Madrid.
        self._anio = validar_entero(valor, "El año", minimo=1450, maximo=hoy().year)

    @property
    def contribuciones(self) -> tuple[Contribucion, ...]:
        """Personas que participan y su papel, en orden.

        Raises:
            TypeError: Si se asigna algo que no es una colección de Contribucion.
        """
        return self._contribuciones  # Tupla de objetos inmutables: devolverla es seguro.

    @contribuciones.setter
    def contribuciones(self, valor: Iterable[Contribucion]) -> None:
        self._contribuciones = validar_coleccion(valor, Contribucion, "Las contribuciones")

    @property
    def autores(self) -> tuple[str, ...]:
        """Nombres de quienes tienen el rol AUTOR, en orden."""
        return tuple(c.nombre for c in self._contribuciones if c.rol is RolAutoria.AUTOR)

    @property
    def idioma(self) -> str:
        """Código ISO 639-1 del idioma, en minúsculas (p. ej. "es"). Ver ``idiomas.IDIOMAS``.

        Raises:
            TypeError: Si se asigna algo que no es texto.
            ValueError: Si no es un idioma admitido.
        """
        return self._idioma

    @idioma.setter
    def idioma(self, valor: str) -> None:
        self._idioma = validar_idioma(valor)

    @property
    def editorial(self) -> str | None:
        """Editorial o productora, o None.

        Raises:
            TypeError: Si se asigna algo que no es texto ni None.
            ValueError: Si se asigna un texto vacío.
        """
        return self._editorial

    @editorial.setter
    def editorial(self, valor: str | None) -> None:
        self._editorial = validar_opcional(valor, validar_texto, "La editorial", limites.EDITORIAL)

    @property
    def materias(self) -> frozenset[str]:
        """Temas de la obra, sin duplicados.

        Raises:
            TypeError: Si se asigna algo que no es una colección de textos.
            ValueError: Si alguna materia está vacía.
        """
        return self._materias

    @materias.setter
    def materias(self, valor: Iterable[str]) -> None:
        # frozenset: sin duplicados y sin orden; inmutable, así que se puede devolver tal cual.
        textos = validar_coleccion(valor, str, "Las materias")
        self._materias = frozenset(validar_texto(m, "Cada materia", limites.MATERIA) for m in textos)

    # --- contrato de los tipos ---
    @property
    @abstractmethod
    def identificador(self) -> Any:
        """Código oficial de la obra (ISBN, ISSN o EAN)."""

    @property
    def clave_catalogo(self) -> tuple[Any, ...]:
        """Lo que hace única a la obra en un catálogo: tipo e identificador oficial.

        Dos fichas con la misma clave son la misma obra: se catalogan una vez y se
        añaden más ejemplares.
        """
        return (self.tipo, self.identificador)

    @property
    @abstractmethod
    def plazo_prestamo(self) -> int:
        """Días de préstamo."""

    @property
    @abstractmethod
    def multa_diaria(self) -> Decimal:
        """Multa por cada día de retraso."""

    @property
    @abstractmethod
    def valor_reposicion_por_defecto(self) -> Decimal:
        """Valor de reposición de sus ejemplares si no indican uno propio."""

    @property
    def edad_minima(self) -> int:
        """Edad mínima para llevárselo. 0 salvo que el tipo diga otra cosa."""
        return 0

    @property
    def tipo(self) -> str:
        """Nombre del tipo de obra (p. ej. "Libro")."""
        return type(self).__name__

    def __str__(self) -> str:
        autores = f", {', '.join(self.autores)}" if self.autores else ""
        return f"{self._prefijo_id()}{self.tipo}: {self.titulo}{autores} ({self.anio})"

    def __repr__(self) -> str:
        return f"{self.tipo}(titulo={self.titulo!r}, anio={self.anio!r})"


class Libro(Obra):
    """Libro impreso. Préstamo de 21 días, 0,50 €/día, reposición 20 €.

    Args:
        titulo: Título.
        anio: Año de publicación.
        isbn: ISBN-13, como Isbn o texto.
        paginas: Número de páginas, 1 o más.
        edicion: Número de edición, 1 o más. Opcional.
        **comunes: Resto de datos de Obra (contribuciones, idioma, editorial...).

    Raises:
        TypeError: Si algún argumento no es del tipo esperado.
        ValueError: Si el ISBN no es válido o las páginas o la edición son menores de 1.
    """

    CAMPOS_EDITABLES = Obra.CAMPOS_EDITABLES | {"paginas", "edicion"}

    def __init__(
        self, titulo: str, anio: int, isbn: Isbn | str, *, paginas: int, edicion: int | None = None, **comunes: Any
    ) -> None:
        super().__init__(titulo, anio, **comunes)
        self.isbn = isbn
        self.paginas = paginas
        self.edicion = edicion

    @property
    def isbn(self) -> Isbn:
        """ISBN-13 del libro.

        Raises:
            TypeError: Si se asigna algo que no es Isbn ni texto.
            ValueError: Si el ISBN no es válido.
        """
        return self._isbn

    @isbn.setter
    def isbn(self, valor: Isbn | str) -> None:
        self._isbn = como_identificador(valor, Isbn, "El ISBN")

    @property
    def paginas(self) -> int:
        """Número de páginas.

        Raises:
            TypeError: Si se asigna algo que no es un entero.
            ValueError: Si es menor de 1.
        """
        return self._paginas

    @paginas.setter
    def paginas(self, valor: int) -> None:
        self._paginas = validar_entero(valor, "Las páginas", minimo=1)

    @property
    def edicion(self) -> int | None:
        """Número de edición, o None.

        Raises:
            TypeError: Si se asigna algo que no es un entero ni None.
            ValueError: Si es menor de 1.
        """
        return self._edicion

    @edicion.setter
    def edicion(self, valor: int | None) -> None:
        self._edicion = validar_opcional(valor, validar_entero, "La edición", minimo=1)

    @property
    def identificador(self) -> Isbn:
        """El ISBN."""
        return self._isbn

    PLAZO_PRESTAMO = 21  # Días; constante de clase para mostrarla sin tener una obra.

    @property
    def plazo_prestamo(self) -> int:
        """21 días."""
        return self.PLAZO_PRESTAMO

    @property
    def multa_diaria(self) -> Decimal:
        """0,50 € por día."""
        return Decimal("0.50")

    @property
    def valor_reposicion_por_defecto(self) -> Decimal:
        """20 €."""
        return Decimal("20.00")


class Revista(Obra):
    """Un número concreto de una revista. Préstamo de 7 días, 0,75 €/día, reposición 6 €.

    El año sale de la fecha de publicación.

    Args:
        titulo: Nombre de la revista.
        issn: ISSN, como Issn o texto.
        numero: Número de la revista, 1 o más.
        fecha_publicacion: Día de publicación.
        **comunes: Resto de datos de Obra (contribuciones, idioma, editorial...).

    Raises:
        TypeError: Si algún argumento no es del tipo esperado.
        ValueError: Si el ISSN no es válido o el número es menor de 1.
    """

    CAMPOS_EDITABLES = Obra.CAMPOS_EDITABLES - {"anio"}  # El año sale de la fecha de publicación.

    def __init__(self, titulo: str, issn: Issn | str, numero: int, fecha_publicacion: date, **comunes: Any) -> None:
        # Solo lectura: si cambiara, el año heredado quedaría desincronizado.
        self._fecha_publicacion = validar_fecha(fecha_publicacion, "La fecha de publicación")
        super().__init__(titulo, self._fecha_publicacion.year, **comunes)
        self.issn = issn
        self.numero = numero

    @property
    def fecha_publicacion(self) -> date:
        """Día de publicación del número. Solo lectura."""
        return self._fecha_publicacion

    @property
    def issn(self) -> Issn:
        """ISSN de la revista.

        Raises:
            TypeError: Si se asigna algo que no es Issn ni texto.
            ValueError: Si el ISSN no es válido.
        """
        return self._issn

    @issn.setter
    def issn(self, valor: Issn | str) -> None:
        self._issn = como_identificador(valor, Issn, "El ISSN")

    @property
    def numero(self) -> int:
        """Número de la revista.

        Raises:
            TypeError: Si se asigna algo que no es un entero.
            ValueError: Si es menor de 1.
        """
        return self._numero

    @numero.setter
    def numero(self, valor: int) -> None:
        self._numero = validar_entero(valor, "El número", minimo=1)

    @property
    def identificador(self) -> Issn:
        """El ISSN."""
        return self._issn

    @property
    def clave_catalogo(self) -> tuple[Any, ...]:
        """Tipo, ISSN y número: cada número de la revista es una obra distinta."""
        return (self.tipo, self._issn, self._numero)

    PLAZO_PRESTAMO = 7  # Días; constante de clase para mostrarla sin tener una obra.

    @property
    def plazo_prestamo(self) -> int:
        """7 días."""
        return self.PLAZO_PRESTAMO

    @property
    def multa_diaria(self) -> Decimal:
        """0,75 € por día."""
        return Decimal("0.75")

    @property
    def valor_reposicion_por_defecto(self) -> Decimal:
        """6 €."""
        return Decimal("6.00")

    def __str__(self) -> str:
        return f"{self._prefijo_id()}Revista: {self.titulo} nº {self.numero} ({self.fecha_publicacion:%m/%Y})"


class FormatoAudiovisual(Enum):
    """Soporte físico de una obra audiovisual."""

    DVD = "DVD"
    BLURAY = "Blu-ray"


class Audiovisual(Obra):
    """Película o documental en disco. Préstamo de 3 días, 1,00 €/día, reposición 15 €.

    El formato (DVD, Blu-ray) es un dato, no una subclase.

    Args:
        titulo: Título.
        anio: Año de estreno.
        ean: Código EAN-13, como Ean o texto.
        formato: Soporte del disco.
        duracion_min: Duración en minutos, 1 o más.
        edad_minima: Calificación por edades: 0, 7, 12, 16 o 18. Por defecto, 0.
        **comunes: Resto de datos de Obra (contribuciones, idioma, editorial...).

    Raises:
        TypeError: Si algún argumento no es del tipo esperado.
        ValueError: Si el EAN no es válido, la duración es menor de 1 o la edad
            no es una calificación oficial.
    """

    EDADES = (0, 7, 12, 16, 18)  # Calificación por edades del ICAA (0 = todos los públicos).
    CAMPOS_EDITABLES = Obra.CAMPOS_EDITABLES | {"formato", "duracion_min", "edad_minima"}

    def __init__(
        self,
        titulo: str,
        anio: int,
        ean: Ean | str,
        *,
        formato: FormatoAudiovisual,
        duracion_min: int,
        edad_minima: int = 0,
        **comunes: Any,
    ) -> None:
        super().__init__(titulo, anio, **comunes)
        self.ean = ean
        self.formato = formato
        self.duracion_min = duracion_min
        self.edad_minima = edad_minima

    @property
    def ean(self) -> Ean:
        """Código EAN-13 del disco.

        Raises:
            TypeError: Si se asigna algo que no es Ean ni texto.
            ValueError: Si el EAN no es válido.
        """
        return self._ean

    @ean.setter
    def ean(self, valor: Ean | str) -> None:
        self._ean = como_identificador(valor, Ean, "El EAN")

    @property
    def formato(self) -> FormatoAudiovisual:
        """Soporte del disco.

        Raises:
            TypeError: Si se asigna algo que no es un FormatoAudiovisual.
        """
        return self._formato

    @formato.setter
    def formato(self, valor: FormatoAudiovisual) -> None:
        self._formato = validar_tipo(valor, FormatoAudiovisual, "El formato")

    @property
    def duracion_min(self) -> int:
        """Duración en minutos.

        Raises:
            TypeError: Si se asigna algo que no es un entero.
            ValueError: Si es menor de 1.
        """
        return self._duracion_min

    @duracion_min.setter
    def duracion_min(self, valor: int) -> None:
        self._duracion_min = validar_entero(valor, "La duración", minimo=1)

    @property
    def edad_minima(self) -> int:
        """Edad mínima del socio para llevárselo (calificación por edades).

        Raises:
            TypeError: Si se asigna algo que no es un entero.
            ValueError: Si no es 0, 7, 12, 16 o 18.
        """
        return self._edad_minima

    @edad_minima.setter
    def edad_minima(self, valor: int) -> None:
        valor = validar_entero(valor, "La edad mínima")
        if valor not in self.EDADES:
            raise ValueError(f"La edad mínima debe ser una de {self.EDADES}, no {valor}")
        self._edad_minima = valor

    @property
    def identificador(self) -> Ean:
        """El EAN."""
        return self._ean

    PLAZO_PRESTAMO = 3  # Días; constante de clase para mostrarla sin tener una obra.

    @property
    def plazo_prestamo(self) -> int:
        """3 días."""
        return self.PLAZO_PRESTAMO

    @property
    def multa_diaria(self) -> Decimal:
        """1,00 € por día."""
        return Decimal("1.00")

    @property
    def valor_reposicion_por_defecto(self) -> Decimal:
        """15 €."""
        return Decimal("15.00")
