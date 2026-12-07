"""Temporadas del plan de fidelidad: una ruta de retos por trimestre, con premios por el camino.

- Una ``Temporada`` tiene fechas, una o varias ``Ruta`` (por tramos de edad, p. ej. una más corta
  para los más pequeños) y el recorrido de premios (``PremioRuta``): cada reto cumplido avanza una
  casilla. Al cumplir todos los retos de su ruta, el socio gana el sello de la temporada, el
  certificado y los puntos finales.
- Los ``Reto`` salen de un catálogo cerrado de tipos (``TipoReto``); la biblioteca pone los
  parámetros. Todo se comprueba con lo que ya registra el programa: nadie sella nada a mano.
- El avance se calcula (``avance``) con los ``Hechos`` del socio en la temporada; solo se guardan
  los ``Sello`` ganados (inmutables) y los puntos, como apuntes.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date
from enum import Enum
from typing import Any

from . import limites
from .entidad import Editable, EntidadConId
from .errores import ReglaIncumplida
from .obras import TIPOS_OBRA
from .prestamos import Prestamo
from .socios import Socio
from .validaciones import validar_entero, validar_fecha, validar_opcional, validar_texto, validar_tipo

MAX_RUTAS = 4
MAX_RETOS = 12
MAX_CANTIDAD = 50
MAX_PUNTOS_PREMIO = 100
MAX_PUNTOS_FINAL = 200


class TipoReto(Enum):
    """Retos que el programa sabe comprobar solo.

    Attributes:
        etiqueta: Nombre para el personal.
        parametro: Qué dato pone la biblioteca: None, "tipo_obra", "seccion" o "anio".
    """

    MATERIA_NUEVA = ("Préstamo de un tema que no se había llevado en el último año", None)
    TIPO_OBRA = ("Préstamo de un tipo de obra", "tipo_obra")
    SECCION = ("Préstamo de una sección", "seccion")
    OBRA_ANTERIOR = ("Préstamo de una obra anterior a un año", "anio")
    ASISTENCIAS = ("Asistencia a actividades", None)
    VALORACIONES = ("Valoración de actividades", None)
    DEVOLUCIONES_A_TIEMPO = ("Devoluciones a tiempo, ninguna con retraso", None)

    def __init__(self, etiqueta: str, parametro: str | None) -> None:
        self.etiqueta = etiqueta
        self.parametro = parametro


# Cómo se nombra cada tipo de obra en las frases de los retos: (singular, plural).
NOMBRES_TIPO_OBRA = {
    "libro": ("libro", "libros"),
    "revista": ("revista", "revistas"),
    "audiovisual": ("película o audiovisual", "películas o audiovisuales"),
}


def _cuantas(n: int, singular: str, plural: str) -> str:
    """ "1 obra", "3 obras"."""
    return f"{n} {singular if n == 1 else plural}"


def _parametro(tipo: TipoReto, valor: str | None) -> str | None:
    """Valida el parámetro de un reto según su tipo."""
    if tipo.parametro is None:
        if valor is not None:
            raise ValueError(f"El reto «{tipo.etiqueta}» no lleva parámetro")
        return None
    texto = validar_texto(valor, f"El parámetro del reto «{tipo.etiqueta}»", limites.PARAMETRO_RETO).strip()
    if tipo.parametro == "tipo_obra":
        texto = texto.lower()
        if texto not in TIPOS_OBRA:
            raise ValueError(f"El tipo de obra tiene que ser uno de: {', '.join(TIPOS_OBRA)}")
    elif tipo.parametro == "seccion":
        texto = texto.upper()
        if not texto.isalnum() or len(texto) > 5:
            raise ValueError("El código de sección tiene de 1 a 5 letras o cifras")
    else:
        if not texto.isdigit():
            raise ValueError("El año tiene que ser un número")
        validar_entero(int(texto), "El año", minimo=1450, maximo=9999)
    return texto


@dataclass(frozen=True, slots=True)
class Reto:
    """Un reto de la ruta.

    Args:
        titulo: Cómo lo ve el socio, p. ej. "Descubre un tema nuevo".
        tipo: Qué comprueba el programa.
        cantidad: Cuántas veces (p. ej. 3 devoluciones a tiempo). De 1 a 50.
        parametro: Dato del tipo: "revista", "N" (sección) o "1950" (año). None si no lleva.

    Raises:
        TypeError: Si algún dato no es del tipo esperado.
        ValueError: Si el título está vacío, la cantidad fuera de rango o el parámetro no encaja.
    """

    titulo: str
    tipo: TipoReto
    cantidad: int = 1
    parametro: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "titulo", validar_texto(self.titulo, "El título del reto", limites.TITULO_RETO))
        validar_tipo(self.tipo, TipoReto, "El tipo de reto")
        validar_entero(self.cantidad, "La cantidad", minimo=1, maximo=MAX_CANTIDAD)
        object.__setattr__(self, "parametro", _parametro(self.tipo, self.parametro))

    def explicacion(self, nombre_seccion: str | None = None) -> str:
        """Qué tiene que hacer el socio, en una frase.

        Args:
            nombre_seccion: Nombre de la sección (retos SECCION); si falta, se usa el código.

        Returns:
            P. ej. "Llévate 1 obra publicada antes de 1950".
        """
        # Los tipos que llevan parámetro lo traen siempre (lo exige _parametro).
        n, tipo, parametro = self.cantidad, self.tipo, self.parametro or ""
        if tipo is TipoReto.MATERIA_NUEVA:
            return f"Llévate {_cuantas(n, 'obra', 'obras')} de un tema que no te llevaste el año anterior"
        if tipo is TipoReto.TIPO_OBRA:
            singular, plural = NOMBRES_TIPO_OBRA[parametro]
            return f"Llévate {_cuantas(n, singular, plural)}"
        if tipo is TipoReto.SECCION:
            return f"Llévate {_cuantas(n, 'obra', 'obras')} de la sección {nombre_seccion or self.parametro}"
        if tipo is TipoReto.OBRA_ANTERIOR:
            return f"Llévate {_cuantas(n, 'obra publicada', 'obras publicadas')} antes de {self.parametro}"
        if tipo is TipoReto.ASISTENCIAS:
            return f"Ven a {_cuantas(n, 'actividad', 'actividades')} de la biblioteca"
        if tipo is TipoReto.VALORACIONES:
            return f"Valora {_cuantas(n, 'actividad a la', 'actividades a las')} que hayas venido"
        return f"Devuelve {_cuantas(n, 'préstamo', 'préstamos')} a tiempo, sin ningún retraso en la temporada"


@dataclass(frozen=True, slots=True)
class Ruta:
    """Los retos de un tramo de edad.

    Args:
        nombre: Nombre de la ruta, p. ej. "Ruta infantil".
        retos: De 1 a 12 retos, en orden.
        edad_minima: Edad desde la que vale (al empezar la temporada).
        edad_maxima: Edad hasta la que vale, incluida; None = sin límite.

    Raises:
        TypeError: Si algún dato no es del tipo esperado.
        ValueError: Si no hay retos, hay demasiados o las edades están al revés.
    """

    nombre: str
    retos: tuple[Reto, ...]
    edad_minima: int = 0
    edad_maxima: int | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "nombre", validar_texto(self.nombre, "El nombre de la ruta", limites.NOMBRE_RUTA))
        retos = tuple(self.retos)
        for reto in retos:
            validar_tipo(reto, Reto, "Cada reto")
        if not 1 <= len(retos) <= MAX_RETOS:
            raise ValueError(f"Una ruta tiene de 1 a {MAX_RETOS} retos")
        object.__setattr__(self, "retos", retos)
        validar_entero(self.edad_minima, "La edad mínima", minimo=0, maximo=120)
        validar_opcional(self.edad_maxima, validar_entero, "La edad máxima", minimo=self.edad_minima, maximo=120)

    def vale_para(self, edad: int) -> bool:
        """True si la ruta es para esa edad."""
        return self.edad_minima <= edad and (self.edad_maxima is None or edad <= self.edad_maxima)


@dataclass(frozen=True, slots=True)
class PremioRuta:
    """Casilla del recorrido: lo que se gana al cumplir un número de retos.

    Args:
        retos: Retos cumplidos para alcanzarla (1 o más).
        descripcion: Qué se gana, p. ej. "Marcapáginas de la temporada".
        puntos: Puntos de uso que da (0 = ninguno). No cuentan para el tope semanal.

    Raises:
        TypeError: Si algún dato no es del tipo esperado.
        ValueError: Si algún dato está fuera de rango.
    """

    retos: int
    descripcion: str
    puntos: int = 0

    def __post_init__(self) -> None:
        validar_entero(self.retos, "Los retos del premio", minimo=1, maximo=MAX_RETOS)
        object.__setattr__(
            self,
            "descripcion",
            validar_texto(self.descripcion, "La descripción del premio", limites.DESCRIPCION_PREMIO),
        )
        validar_entero(self.puntos, "Los puntos del premio", minimo=0, maximo=MAX_PUNTOS_PREMIO)


PREMIOS_DE_FABRICA = (
    PremioRuta(1, "Sello «Primer paso» de la temporada"),
    PremioRuta(2, "Tu cartón de la ruta en Mi biblioteca"),
    PremioRuta(3, "20 puntos de uso", 20),
    PremioRuta(4, "Marcapáginas de la temporada, si la biblioteca lo tiene (se recoge en el mostrador)"),
    PremioRuta(5, "30 puntos de uso", 30),
)


class Temporada(EntidadConId, Editable):
    """Un trimestre (o el periodo que decida la biblioteca) con su ruta de retos.

    Args:
        nombre: P. ej. "Ruta lectora de invierno 2027".
        inicio: Primer día.
        fin: Último día, incluido.
        rutas: De 1 a 4 rutas (por tramos de edad).
        premios: Casillas del recorrido antes de completar la ruta (sin repetir número de retos).
        puntos_final: Puntos al completar todos los retos (además del sello y el certificado).

    Raises:
        TypeError: Si algún dato no es del tipo esperado.
        ValueError: Si las fechas están al revés o las rutas o premios no son válidos.
    """

    CAMPOS_EDITABLES = frozenset({"nombre", "inicio", "fin", "rutas", "premios", "puntos_final"})

    def __init__(
        self,
        nombre: str,
        inicio: date,
        fin: date,
        rutas: Iterable[Ruta],
        *,
        premios: Iterable[PremioRuta] = PREMIOS_DE_FABRICA,
        puntos_final: int = 50,
    ) -> None:
        self._id = None
        self.nombre = nombre
        self.inicio = inicio
        self.fin = fin
        self._comprobar_fechas()
        self.rutas = rutas
        self.premios = premios
        self.puntos_final = puntos_final

    def _comprobar_fechas(self) -> None:
        if self._fin < self._inicio:
            raise ValueError("La temporada tiene que acabar el mismo día que empieza o después")

    def editar(self, **cambios: Any) -> None:
        """Ver Editable.editar. Además, las fechas tienen que seguir en orden.

        Raises:
            TypeError: Si algún valor no es del tipo esperado.
            ValueError: Si no hay cambios, algún campo no es editable o algún valor no es válido.
        """
        antes = {campo: getattr(self, campo) for campo in cambios if campo in self.CAMPOS_EDITABLES}
        super().editar(**cambios)
        try:
            self._comprobar_fechas()
        except ValueError:
            for campo, valor in antes.items():
                setattr(self, campo, valor)
            raise

    @property
    def nombre(self) -> str:
        """Nombre de la temporada.

        Raises:
            ValueError: Al asignar, si está vacío o es muy largo.
        """
        return self._nombre

    @nombre.setter
    def nombre(self, valor: str) -> None:
        self._nombre = validar_texto(valor, "El nombre de la temporada", limites.NOMBRE_TEMPORADA)

    @property
    def inicio(self) -> date:
        """Primer día.

        Raises:
            TypeError: Al asignar, si no es una fecha.
        """
        return self._inicio

    @inicio.setter
    def inicio(self, valor: date) -> None:
        self._inicio = validar_fecha(valor, "El inicio")

    @property
    def fin(self) -> date:
        """Último día, incluido.

        Raises:
            TypeError: Al asignar, si no es una fecha.
        """
        return self._fin

    @fin.setter
    def fin(self, valor: date) -> None:
        self._fin = validar_fecha(valor, "El fin")

    @property
    def rutas(self) -> tuple[Ruta, ...]:
        """Rutas por tramo de edad, en el orden en que se buscan.

        Raises:
            ValueError: Al asignar, si no hay ninguna o hay más de 4, o dos se llaman igual.
        """
        return self._rutas

    @rutas.setter
    def rutas(self, valor: Iterable[Ruta]) -> None:
        rutas = tuple(valor)
        for ruta in rutas:
            validar_tipo(ruta, Ruta, "Cada ruta")
        if not 1 <= len(rutas) <= MAX_RUTAS:
            raise ValueError(f"Una temporada tiene de 1 a {MAX_RUTAS} rutas")
        if len({r.nombre.casefold() for r in rutas}) != len(rutas):
            raise ValueError("Dos rutas no pueden llamarse igual")
        self._rutas = rutas

    @property
    def premios(self) -> tuple[PremioRuta, ...]:
        """Casillas del recorrido, por número de retos.

        Raises:
            ValueError: Al asignar, si dos premios piden el mismo número de retos.
        """
        return self._premios

    @premios.setter
    def premios(self, valor: Iterable[PremioRuta]) -> None:
        premios = tuple(sorted(valor, key=lambda p: validar_tipo(p, PremioRuta, "Cada premio").retos))
        if len({p.retos for p in premios}) != len(premios):
            raise ValueError("Dos premios no pueden pedir el mismo número de retos")
        self._premios = premios

    @property
    def puntos_final(self) -> int:
        """Puntos por completar la ruta.

        Raises:
            ValueError: Al asignar, si está fuera de 0..200.
        """
        return self._puntos_final

    @puntos_final.setter
    def puntos_final(self, valor: int) -> None:
        self._puntos_final = validar_entero(valor, "Los puntos finales", minimo=0, maximo=MAX_PUNTOS_FINAL)

    def en_curso(self, fecha: date) -> bool:
        """True si ese día es de la temporada."""
        return self._inicio <= validar_fecha(fecha, "La fecha") <= self._fin

    def ruta_de(self, socio: Socio) -> Ruta | None:
        """Ruta del socio según su edad al empezar la temporada (la primera que encaje), o None."""
        edad = validar_tipo(socio, Socio, "El socio").edad(self._inicio)
        return next((r for r in self._rutas if r.vale_para(edad)), None)

    def premios_de(self, ruta: Ruta) -> tuple[PremioRuta, ...]:
        """Casillas que cuentan en una ruta: las de menos retos que los suyos (la última es completarla)."""
        return tuple(p for p in self._premios if p.retos < len(ruta.retos))

    def __str__(self) -> str:
        return f"{self._prefijo_id()}{self._nombre} ({self._inicio:%d/%m/%Y} a {self._fin:%d/%m/%Y})"


# ============================================================ Avance
@dataclass(frozen=True, slots=True)
class Hechos:
    """Lo que el socio ha hecho en la temporada (hasta el día del cálculo), para comprobar los retos.

    Args:
        prestamos: Préstamos que salieron en la temporada.
        devoluciones: Préstamos devueltos en la temporada.
        materias_previas: Temas de lo que se llevó en el año anterior a la temporada.
        asistencias: Actividades a las que vino en la temporada.
        valoraciones: Actividades que valoró en la temporada.
    """

    prestamos: tuple[Prestamo, ...] = ()
    devoluciones: tuple[Prestamo, ...] = ()
    materias_previas: frozenset[str] = field(default_factory=frozenset)
    asistencias: int = 0
    valoraciones: int = 0


def avance(reto: Reto, hechos: Hechos) -> int:
    """Cuánto lleva hecho de un reto (puede pasar de la cantidad pedida).

    Args:
        reto: Reto.
        hechos: Lo que ha hecho el socio.

    Returns:
        El número que se compara con ``reto.cantidad``. En DEVOLUCIONES_A_TIEMPO, 0 si alguna
        devolución de la temporada llegó con retraso.
    """
    validar_tipo(reto, Reto, "El reto")
    validar_tipo(hechos, Hechos, "Los hechos")
    tipo, p = reto.tipo, reto.parametro or ""  # Los tipos con parámetro lo traen siempre.
    if tipo is TipoReto.MATERIA_NUEVA:
        nuevas = {m.casefold() for pr in hechos.prestamos for m in pr.obra.materias}
        return len(nuevas - {m.casefold() for m in hechos.materias_previas})
    if tipo is TipoReto.TIPO_OBRA:
        return sum(pr.obra.tipo.lower() == p for pr in hechos.prestamos)
    if tipo is TipoReto.SECCION:
        return sum(pr.ejemplar.seccion.codigo == p for pr in hechos.prestamos)
    if tipo is TipoReto.OBRA_ANTERIOR:
        return sum(pr.obra.anio < int(p) for pr in hechos.prestamos)
    if tipo is TipoReto.ASISTENCIAS:
        return hechos.asistencias
    if tipo is TipoReto.VALORACIONES:
        return hechos.valoraciones
    if any(pr.retraso() > 0 for pr in hechos.devoluciones):
        return 0
    return len(hechos.devoluciones)


@dataclass(frozen=True, slots=True)
class EstadoReto:
    """Un reto con lo que lleva hecho.

    Attributes:
        reto: El reto.
        hecho: Lo que lleva (sin pasar de la cantidad).
    """

    reto: Reto
    hecho: int

    @property
    def cumplido(self) -> bool:
        """True si ya lo ha cumplido."""
        return self.hecho >= self.reto.cantidad


@dataclass(frozen=True, slots=True)
class Progreso:
    """Cómo va un socio en su ruta. Se calcula; no se guarda.

    Attributes:
        temporada: Temporada.
        ruta: Su ruta.
        retos: Cada reto con su avance.
        premios: Casillas de su ruta (sin la final).
    """

    temporada: Temporada
    ruta: Ruta
    retos: tuple[EstadoReto, ...]
    premios: tuple[PremioRuta, ...]

    @property
    def cumplidos(self) -> int:
        """Retos cumplidos."""
        return sum(e.cumplido for e in self.retos)

    @property
    def completada(self) -> bool:
        """True si ha cumplido todos los retos."""
        return self.cumplidos == len(self.retos)

    @property
    def alcanzados(self) -> tuple[PremioRuta, ...]:
        """Premios ya alcanzados."""
        return tuple(p for p in self.premios if p.retos <= self.cumplidos)


def calcular_progreso(temporada: Temporada, ruta: Ruta, hechos: Hechos) -> Progreso:
    """Calcula el avance de un socio en su ruta.

    Args:
        temporada: Temporada.
        ruta: Ruta del socio.
        hechos: Lo que ha hecho.

    Returns:
        Su progreso.
    """
    estados = tuple(EstadoReto(r, min(avance(r, hechos), r.cantidad)) for r in ruta.retos)
    return Progreso(temporada, ruta, estados, temporada.premios_de(ruta))


class Sello:
    """Sello de una temporada completada. Inmutable: se queda para siempre.

    Args:
        socio: Socio.
        temporada: Temporada completada.
        fecha: Día en que la completó.

    Raises:
        TypeError: Si algún dato no es del tipo esperado.
        ReglaIncumplida: Si la fecha cae fuera de la temporada.
    """

    __slots__ = ("_socio", "_temporada", "_fecha")

    def __init__(self, socio: Socio, temporada: Temporada, fecha: date) -> None:
        self._socio = validar_tipo(socio, Socio, "El socio")
        self._temporada = validar_tipo(temporada, Temporada, "La temporada")
        self._fecha = validar_fecha(fecha, "La fecha")
        if not temporada.en_curso(fecha):
            raise ReglaIncumplida("El sello se gana dentro de la temporada")

    @property
    def socio(self) -> Socio:
        """Socio."""
        return self._socio

    @property
    def temporada(self) -> Temporada:
        """Temporada completada."""
        return self._temporada

    @property
    def fecha(self) -> date:
        """Día en que la completó."""
        return self._fecha

    def __str__(self) -> str:
        return f"Sello de {self._temporada.nombre} ({self._fecha:%d/%m/%Y})"
