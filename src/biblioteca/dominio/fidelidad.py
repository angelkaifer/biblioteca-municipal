"""Plan de fidelidad: todos los socios participan desde el alta, sin trámites ni pagos.

Un solo número decide el nivel y suma dos cosas:

- **Antigüedad**: puntos por cada año completo como socio (con tope). Nunca se pierden:
  quien lleva muchos años sube aunque lea poco.
- **Uso**: puntos de lo que ha hecho en los últimos meses (12 por defecto): devolver a
  tiempo, recoger una reserva, asistir a una actividad y valorarla... Una semana no puede sumar más de un tope, para premiar
  la constancia y no los atracones.

Los puntos de uso son apuntes inmutables (``MovimientoPuntos``) que se guardan en la
misma operación que los produce; la puntuación no se guarda: se calcula cada vez. Todo lo
configurable (puntos, topes, niveles y beneficios) son datos de cada biblioteca
(``AjustesFidelidad``). Los beneficios solo suman a las condiciones de siempre y no se
aplican mientras el socio tenga algún impedimento (multas, suspensión, carnet caducado).
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from enum import Enum
from typing import Callable, Iterable

from .actividades import Inscripcion
from .condiciones import MAX_DIAS_EXTRA_RECOGER, Condiciones, PoliticaSocio
from .entidad import Editable
from .prestamos import MAX_RENOVACIONES, Prestamo
from .socios import Socio
from .temporadas import Temporada
from .utilidades import anios_cumplidos, sumar_meses
from .validaciones import (
    validar_coleccion,
    validar_entero,
    validar_fecha,
    validar_opcional,
    validar_texto,
    validar_tipo,
)

MAX_PRESTAMOS_EXTRA = 5
MAX_RENOVACIONES_EXTRA = MAX_RENOVACIONES - 1  # La renovación de siempre más estas.
MAX_NIVELES = 10
MAX_NOMBRE_NIVEL = 40


@dataclass(frozen=True, slots=True)
class Beneficios:
    """Lo que un nivel suma a las condiciones de siempre. Objeto de valor.

    Args:
        prestamos_extra: Préstamos más a la vez (0 a 5).
        renovaciones_extra: Renovaciones más por préstamo (0 a 4).
        dias_extra_recoger: Días más para recoger una reserva aceptada (0 a 7).

    Raises:
        TypeError: Si algún valor no es un entero.
        ValueError: Si alguno está fuera de rango.
    """

    prestamos_extra: int = 0
    renovaciones_extra: int = 0
    dias_extra_recoger: int = 0

    def __post_init__(self) -> None:
        validar_entero(self.prestamos_extra, "Los préstamos extra", minimo=0, maximo=MAX_PRESTAMOS_EXTRA)
        validar_entero(self.renovaciones_extra, "Las renovaciones extra", minimo=0, maximo=MAX_RENOVACIONES_EXTRA)
        validar_entero(self.dias_extra_recoger, "Los días extra para recoger", minimo=0, maximo=MAX_DIAS_EXTRA_RECOGER)

    def __bool__(self) -> bool:
        return bool(self.prestamos_extra or self.renovaciones_extra or self.dias_extra_recoger)

    def incluye(self, otros: Beneficios) -> bool:
        """Indica si da al menos lo mismo que `otros` en cada apartado.

        Args:
            otros: Beneficios con los que comparar.

        Returns:
            True si ninguno de sus valores es menor.
        """
        return (
            self.prestamos_extra >= otros.prestamos_extra
            and self.renovaciones_extra >= otros.renovaciones_extra
            and self.dias_extra_recoger >= otros.dias_extra_recoger
        )

    def textos(self) -> tuple[str, ...]:
        """Los beneficios en frases cortas, para mostrarlos al socio.

        Returns:
            Una frase por beneficio que no sea cero (vacío si no da nada).
        """
        textos = []
        if self.prestamos_extra:
            textos.append(f"{_cantidad(self.prestamos_extra, 'préstamo', 'préstamos')} más a la vez")
        if self.renovaciones_extra:
            textos.append(f"{_cantidad(self.renovaciones_extra, 'renovación', 'renovaciones')} más por préstamo")
        if self.dias_extra_recoger:
            textos.append(f"{_cantidad(self.dias_extra_recoger, 'día', 'días')} más para recoger una reserva")
        return tuple(textos)


def _cantidad(numero: int, singular: str, plural: str) -> str:
    """'1 préstamo', '2 préstamos'."""
    return f"{numero} {singular if numero == 1 else plural}"


@dataclass(frozen=True, slots=True)
class NivelFidelidad:
    """Un nivel del plan: nombre, puntuación desde la que se alcanza y sus beneficios.

    Args:
        nombre: Nombre que ve el socio (p. ej. "Gran lector"), hasta 40 caracteres.
        desde: Puntuación mínima, 0 o más.
        beneficios: Lo que suma a las condiciones de siempre.

    Raises:
        TypeError: Si algún dato no es del tipo esperado.
        ValueError: Si el nombre está vacío o es largo, o `desde` es negativo.
    """

    nombre: str
    desde: int
    beneficios: Beneficios = field(default_factory=Beneficios)

    def __post_init__(self) -> None:
        object.__setattr__(self, "nombre", validar_texto(self.nombre, "El nombre del nivel", MAX_NOMBRE_NIVEL))
        validar_entero(self.desde, "La puntuación del nivel", minimo=0)
        validar_tipo(self.beneficios, Beneficios, "Los beneficios")


NIVELES_DE_FABRICA = (
    NivelFidelidad("Lector", 0),
    NivelFidelidad("Lector habitual", 150, Beneficios(1, 1, 2)),
    NivelFidelidad("Gran lector", 400, Beneficios(2, 2, 4)),
    NivelFidelidad("Lector de honor", 700, Beneficios(3, 2, 4)),
)


class MotivoPuntos(Enum):
    """Por qué se ganan (o se anulan) puntos de uso. Nunca los apunta el personal a mano."""

    DEVOLUCION = "Devolución a tiempo"
    RESERVA = "Reserva recogida"
    ASISTENCIA = "Asistencia"
    VALORACION = "Valoración"
    ANULACION = "Asistencia anulada"  # Se desmarcó una asistencia: sus puntos, en negativo.
    RUTA = "Ruta de temporada"  # Premio del recorrido o ruta completada. No cuenta para el tope semanal.

    @property
    def etiqueta(self) -> str:
        """Texto para el socio."""
        return self.value


class AjustesFidelidad(Editable):
    """Reglas del plan de fidelidad de una biblioteca: puntos, topes y niveles.

    Raises:
        TypeError: Al asignar, si algún valor no es del tipo esperado.
        ValueError: Al asignar, si algún valor está fuera de rango o los niveles no son
            coherentes (ver ``niveles``).
    """

    CAMPOS_EDITABLES = frozenset(
        {
            "puntos_por_anio",
            "tope_anios",
            "puntos_devolucion",
            "puntos_reserva",
            "puntos_valoracion",
            "tope_semanal",
            "meses_uso",
            "anios_por_sello",
            "niveles",
        }
    )

    def __init__(
        self,
        *,
        puntos_por_anio: int = 25,
        tope_anios: int = 20,
        puntos_devolucion: int = 10,
        puntos_reserva: int = 5,
        puntos_valoracion: int = 5,
        tope_semanal: int = 100,
        meses_uso: int = 12,
        anios_por_sello: int = 5,
        niveles: Iterable[NivelFidelidad] = NIVELES_DE_FABRICA,
    ) -> None:
        self.puntos_por_anio = puntos_por_anio
        self.tope_anios = tope_anios
        self.puntos_devolucion = puntos_devolucion
        self.puntos_reserva = puntos_reserva
        self.puntos_valoracion = puntos_valoracion
        self.tope_semanal = tope_semanal
        self.meses_uso = meses_uso
        self.anios_por_sello = anios_por_sello
        self.niveles = niveles

    @property
    def puntos_por_anio(self) -> int:
        """Puntos por cada año completo como socio (0 a 100).

        Raises:
            TypeError: Si se asigna algo que no es un entero.
            ValueError: Si no está entre 0 y 100.
        """
        return self._puntos_por_anio

    @puntos_por_anio.setter
    def puntos_por_anio(self, valor: int) -> None:
        self._puntos_por_anio = validar_entero(valor, "Los puntos por año", minimo=0, maximo=100)

    @property
    def tope_anios(self) -> int:
        """Años de antigüedad que cuentan como mucho (0 a 50).

        Raises:
            TypeError: Si se asigna algo que no es un entero.
            ValueError: Si no está entre 0 y 50.
        """
        return self._tope_anios

    @tope_anios.setter
    def tope_anios(self, valor: int) -> None:
        self._tope_anios = validar_entero(valor, "El tope de años", minimo=0, maximo=50)

    @property
    def puntos_devolucion(self) -> int:
        """Puntos por devolver a tiempo y sin cargo (0 a 100; 0 = no da puntos).

        Raises:
            TypeError: Si se asigna algo que no es un entero.
            ValueError: Si no está entre 0 y 100.
        """
        return self._puntos_devolucion

    @puntos_devolucion.setter
    def puntos_devolucion(self, valor: int) -> None:
        self._puntos_devolucion = validar_entero(valor, "Los puntos por devolución", minimo=0, maximo=100)

    @property
    def puntos_reserva(self) -> int:
        """Puntos por recoger una copia apartada de la lista de espera (0 a 100).

        Raises:
            TypeError: Si se asigna algo que no es un entero.
            ValueError: Si no está entre 0 y 100.
        """
        return self._puntos_reserva

    @puntos_reserva.setter
    def puntos_reserva(self, valor: int) -> None:
        self._puntos_reserva = validar_entero(valor, "Los puntos por reserva", minimo=0, maximo=100)

    @property
    def puntos_valoracion(self) -> int:
        """Puntos por valorar una actividad a la que asistió (0 a 100).

        Raises:
            TypeError: Si se asigna algo que no es un entero.
            ValueError: Si no está entre 0 y 100.
        """
        return self._puntos_valoracion

    @puntos_valoracion.setter
    def puntos_valoracion(self, valor: int) -> None:
        self._puntos_valoracion = validar_entero(valor, "Los puntos por valoración", minimo=0, maximo=100)

    @property
    def tope_semanal(self) -> int:
        """Puntos de uso que cuentan como mucho en una semana, de lunes a domingo (1 a 1000).

        Raises:
            TypeError: Si se asigna algo que no es un entero.
            ValueError: Si no está entre 1 y 1000.
        """
        return self._tope_semanal

    @tope_semanal.setter
    def tope_semanal(self, valor: int) -> None:
        self._tope_semanal = validar_entero(valor, "El tope semanal", minimo=1, maximo=1000)

    @property
    def meses_uso(self) -> int:
        """Meses hacia atrás que cuentan para los puntos de uso (1 a 36).

        Raises:
            TypeError: Si se asigna algo que no es un entero.
            ValueError: Si no está entre 1 y 36.
        """
        return self._meses_uso

    @meses_uso.setter
    def meses_uso(self, valor: int) -> None:
        self._meses_uso = validar_entero(valor, "Los meses de uso", minimo=1, maximo=36)

    @property
    def anios_por_sello(self) -> int:
        """Cada cuántos años de antigüedad se gana un sello (1 a 25).

        Raises:
            TypeError: Si se asigna algo que no es un entero.
            ValueError: Si no está entre 1 y 25.
        """
        return self._anios_por_sello

    @anios_por_sello.setter
    def anios_por_sello(self, valor: int) -> None:
        self._anios_por_sello = validar_entero(valor, "Los años por sello", minimo=1, maximo=25)

    @property
    def niveles(self) -> tuple[NivelFidelidad, ...]:
        """Niveles ordenados de menor a mayor puntuación.

        Raises:
            TypeError: Si se asigna algo que no es una colección de NivelFidelidad.
            ValueError: Si no hay ninguno o hay más de 10, ninguno empieza en 0, se repite
                una puntuación o un nombre, o un nivel da menos que el anterior en algo.
        """
        return self._niveles

    @niveles.setter
    def niveles(self, valor: Iterable[NivelFidelidad]) -> None:
        niveles = tuple(sorted(validar_coleccion(valor, NivelFidelidad, "Los niveles"), key=lambda n: n.desde))
        if not 1 <= len(niveles) <= MAX_NIVELES:
            raise ValueError(f"Tiene que haber entre 1 y {MAX_NIVELES} niveles")
        if niveles[0].desde != 0:
            raise ValueError("El primer nivel tiene que empezar en 0 puntos: todos los socios tienen uno")
        if len({n.desde for n in niveles}) != len(niveles):
            raise ValueError("Dos niveles no pueden empezar en la misma puntuación")
        if len({n.nombre.casefold() for n in niveles}) != len(niveles):
            raise ValueError("Dos niveles no pueden llamarse igual")
        # Subir de nivel nunca puede quitar algo: cada nivel incluye lo del anterior.
        for anterior, nivel in zip(niveles, niveles[1:]):
            if not nivel.beneficios.incluye(anterior.beneficios):
                raise ValueError(f"«{nivel.nombre}» no puede dar menos que «{anterior.nombre}»")
        self._niveles = niveles

    def puntos_por(self, motivo: MotivoPuntos) -> int:
        """Puntos que da cada motivo con cantidad fija (la asistencia la decide cada actividad).

        Args:
            motivo: DEVOLUCION, RESERVA o VALORACION.

        Returns:
            Los puntos configurados (0 si ese motivo no da puntos).

        Raises:
            TypeError: Si el motivo no es un MotivoPuntos.
            ValueError: Si es un motivo sin cantidad fija.
        """
        validar_tipo(motivo, MotivoPuntos, "El motivo")
        fijos = {
            MotivoPuntos.DEVOLUCION: self._puntos_devolucion,
            MotivoPuntos.RESERVA: self._puntos_reserva,
            MotivoPuntos.VALORACION: self._puntos_valoracion,
        }
        if motivo not in fijos:
            raise ValueError(f"«{motivo.etiqueta}» no tiene una cantidad fija")
        return fijos[motivo]

    def inicio_uso(self, fecha: date) -> date:
        """Primer día que cuenta para los puntos de uso en una fecha.

        Args:
            fecha: Día de referencia.

        Returns:
            El día siguiente a la misma fecha de hace ``meses_uso`` meses
            (con 12 meses, el 06/12/2026 cuenta desde el 07/12/2025).
        """
        return sumar_meses(validar_fecha(fecha, "La fecha"), -self._meses_uso) + timedelta(days=1)

    def nivel_de(self, puntuacion: int) -> NivelFidelidad:
        """Nivel que corresponde a una puntuación.

        Args:
            puntuacion: Puntuación total, 0 o más.

        Returns:
            El nivel más alto cuyo mínimo no pasa de la puntuación.
        """
        validar_entero(puntuacion, "La puntuación", minimo=0)
        return [n for n in self._niveles if n.desde <= puntuacion][-1]

    def siguiente(self, nivel: NivelFidelidad) -> NivelFidelidad | None:
        """Nivel que viene después de otro.

        Args:
            nivel: Uno de los niveles.

        Returns:
            El siguiente, o None si es el más alto.
        """
        mayores = [n for n in self._niveles if n.desde > nivel.desde]
        return mayores[0] if mayores else None

    def puntuacion(self, socio: Socio, movimientos: Iterable[MovimientoPuntos], fecha: date) -> Puntuacion:
        """Calcula la puntuación y el nivel de un socio en una fecha.

        Args:
            socio: Socio (su fecha de alta da la antigüedad).
            movimientos: Sus apuntes de puntos; los de fuera del periodo de uso se ignoran.
            fecha: Día de referencia.

        Returns:
            La puntuación, con su nivel y lo que falta para el siguiente.

        Raises:
            TypeError: Si algún dato no es del tipo esperado.
        """
        validar_tipo(socio, Socio, "El socio")
        fecha = validar_fecha(fecha, "La fecha")
        anios = max(0, anios_cumplidos(socio.fecha_alta, fecha))
        antiguedad = min(anios, self._tope_anios) * self._puntos_por_anio
        desde = self.inicio_uso(fecha)
        por_semana: dict[tuple[int, int], int] = defaultdict(int)
        ruta = 0  # Los premios de temporada no cuentan para el tope semanal.
        for movimiento in validar_coleccion(movimientos, MovimientoPuntos, "Los movimientos"):
            if not desde <= movimiento.fecha <= fecha:
                continue
            if movimiento.motivo is MotivoPuntos.RUTA:
                ruta += movimiento.puntos
            else:
                por_semana[movimiento.fecha.isocalendar()[:2]] += movimiento.puntos
        uso = sum(max(0, min(puntos, self._tope_semanal)) for puntos in por_semana.values()) + ruta
        nivel = self.nivel_de(antiguedad + uso)
        sellos = tuple(range(self._anios_por_sello, anios + 1, self._anios_por_sello))
        return Puntuacion(fecha, anios, antiguedad, uso, desde, nivel, self.siguiente(nivel), sellos)


class MovimientoPuntos:
    """Apunte de puntos de uso de un socio. Inmutable: nunca se edita ni se borra.

    Un error se corrige con otro apunte (ANULACION, en negativo), así el historial explica cada cambio.

    Args:
        socio: Socio que gana los puntos.
        fecha: Día del hecho que los da.
        motivo: Por qué.
        puntos: Cuántos: positivos, salvo en ANULACION, que van en negativo.
        prestamo: Préstamo que los originó (devolución o reserva).
        inscripcion: Inscripción que los originó (asistencia, valoración o anulación).
        temporada: Temporada del premio (ruta); va con ``casilla``.
        casilla: Retos cumplidos con los que se ganó el premio (ruta).

    Raises:
        TypeError: Si algún dato no es del tipo esperado.
        ValueError: Si los puntos son 0 o no tienen el signo de su motivo, o el origen no
            corresponde al motivo o es de otro socio.
    """

    __slots__ = ("_socio", "_fecha", "_motivo", "_puntos", "_prestamo", "_inscripcion", "_temporada", "_casilla")

    DE_PRESTAMO = frozenset({MotivoPuntos.DEVOLUCION, MotivoPuntos.RESERVA})

    def __init__(
        self,
        socio: Socio,
        fecha: date,
        motivo: MotivoPuntos,
        puntos: int,
        prestamo: Prestamo | None = None,
        inscripcion: Inscripcion | None = None,
        *,
        temporada: Temporada | None = None,
        casilla: int | None = None,
    ) -> None:
        self._socio = validar_tipo(socio, Socio, "El socio")
        self._fecha = validar_fecha(fecha, "La fecha")
        self._motivo = validar_tipo(motivo, MotivoPuntos, "El motivo")
        puntos = validar_entero(puntos, "Los puntos")
        if puntos == 0 or (puntos < 0) != (motivo is MotivoPuntos.ANULACION):
            raise ValueError("Los puntos van en positivo, salvo en una anulación, que va en negativo")
        self._puntos = puntos
        self._prestamo = validar_opcional(prestamo, validar_tipo, Prestamo, "El préstamo")
        self._inscripcion = validar_opcional(inscripcion, validar_tipo, Inscripcion, "La inscripción")
        if prestamo is not None and inscripcion is not None:
            raise ValueError("Un apunte viene de un préstamo o de una inscripción, no de los dos")
        if inscripcion is not None and motivo in self.DE_PRESTAMO:
            raise ValueError(f"«{motivo.etiqueta}» sale de un préstamo, no de una actividad")
        if prestamo is not None and motivo not in self.DE_PRESTAMO:
            raise ValueError(f"«{motivo.etiqueta}» sale de una actividad, no de un préstamo")
        origen = prestamo or inscripcion
        if origen is not None and origen.socio is not socio:
            raise ValueError("El préstamo es de otro socio" if prestamo else "La inscripción es de otro socio")
        self._temporada = validar_opcional(temporada, validar_tipo, Temporada, "La temporada")
        self._casilla = validar_opcional(casilla, validar_entero, "La casilla", minimo=1)
        if (motivo is MotivoPuntos.RUTA) != (temporada is not None and casilla is not None):
            raise ValueError("Los puntos de la ruta llevan su temporada y su casilla; los demás, ninguna")
        if motivo is MotivoPuntos.RUTA and origen is not None:
            raise ValueError("Los puntos de la ruta no salen de un préstamo ni de una actividad")

    @property
    def socio(self) -> Socio:
        """Socio que gana los puntos."""
        return self._socio

    @property
    def fecha(self) -> date:
        """Día del hecho que los da."""
        return self._fecha

    @property
    def motivo(self) -> MotivoPuntos:
        """Por qué se ganan."""
        return self._motivo

    @property
    def puntos(self) -> int:
        """Cuántos."""
        return self._puntos

    @property
    def prestamo(self) -> Prestamo | None:
        """Préstamo que los originó, o None."""
        return self._prestamo

    @property
    def inscripcion(self) -> Inscripcion | None:
        """Inscripción que los originó, o None."""
        return self._inscripcion

    @property
    def temporada(self) -> Temporada | None:
        """Temporada del premio de la ruta, o None."""
        return self._temporada

    @property
    def casilla(self) -> int | None:
        """Retos cumplidos del premio de la ruta, o None."""
        return self._casilla

    @property
    def detalle(self) -> str:
        """Texto para el socio, p. ej. "Devolución a tiempo: «Platero y yo»"."""
        if self._prestamo is not None:
            return f"{self._motivo.etiqueta}: «{self._prestamo.obra.titulo}»"
        if self._inscripcion is not None:
            return f"{self._motivo.etiqueta}: «{self._inscripcion.actividad.titulo}»"
        if self._temporada is not None:
            return f"{self._temporada.nombre}: {self._casilla} retos cumplidos"
        return self._motivo.etiqueta

    def __str__(self) -> str:
        return f"{self._fecha:%d/%m/%Y} {self._puntos:+d} {self.detalle}"


@dataclass(frozen=True, slots=True)
class Puntuacion:
    """Puntuación de un socio en un día. Se calcula, no se guarda (ver AjustesFidelidad.puntuacion).

    Args:
        fecha: Día del cálculo.
        anios: Años completos como socio.
        puntos_antiguedad: Puntos por esos años (con tope).
        puntos_uso: Puntos de uso del periodo (con el tope semanal aplicado).
        uso_desde: Primer día del periodo de uso.
        nivel: Nivel alcanzado.
        siguiente: Nivel siguiente, o None si está en el más alto.
        sellos: Años de antigüedad con sello ganado (p. ej. (5, 10)).
    """

    fecha: date
    anios: int
    puntos_antiguedad: int
    puntos_uso: int
    uso_desde: date
    nivel: NivelFidelidad
    siguiente: NivelFidelidad | None
    sellos: tuple[int, ...]

    @property
    def total(self) -> int:
        """Antigüedad más uso: es lo que decide el nivel."""
        return self.puntos_antiguedad + self.puntos_uso

    @property
    def faltan(self) -> int | None:
        """Puntos que faltan para el siguiente nivel, o None si ya está en el más alto."""
        return None if self.siguiente is None else self.siguiente.desde - self.total


class PoliticaFidelidad:
    """Condiciones de siempre más los beneficios del nivel del socio.

    Los beneficios solo se aplican a un socio sin impedimentos: con multas pendientes,
    suspendido o con el carnet caducado tiene las condiciones de siempre.

    Args:
        base: Política de siempre (p. ej. por tipo de socio).
        puntuacion: Cómo calcular la puntuación de un socio en una fecha.

    Raises:
        TypeError: Si `base` no es una PoliticaSocio o `puntuacion` no es invocable.
    """

    def __init__(self, base: PoliticaSocio, puntuacion: Callable[[Socio, date], Puntuacion]) -> None:
        self._base = validar_tipo(base, PoliticaSocio, "La política base")
        if not callable(puntuacion):
            raise TypeError("La puntuación debe ser una función")
        self._puntuacion = puntuacion

    def condiciones(self, socio: Socio, fecha: date) -> Condiciones:
        """Ver PoliticaSocio.condiciones."""
        base = self._base.condiciones(socio, fecha)
        if socio.motivo_para_no_prestar(fecha) is not None:
            return base
        nivel = self._puntuacion(socio, fecha).nivel
        extra = nivel.beneficios
        if not extra:
            return base
        return Condiciones(
            limite_prestamos=base.limite_prestamos + extra.prestamos_extra,
            renovaciones=min(MAX_RENOVACIONES, base.renovaciones + extra.renovaciones_extra),
            motivo=f"{base.motivo}, nivel {nivel.nombre}",
            dias_extra_recoger=min(MAX_DIAS_EXTRA_RECOGER, base.dias_extra_recoger + extra.dias_extra_recoger),
            nivel=nivel.nombre,
        )
