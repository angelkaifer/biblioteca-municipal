"""Actividades de la biblioteca: ficha, inscripciones con aforo y lista de espera, asistencia y valoraciones.

- Una ``Actividad`` (club de lectura, taller, cuentacuentos...) tiene día y hora en instantes con
  zona horaria; las categorías son texto libre de cada biblioteca.
- Una ``Inscripcion`` une socio y actividad: inscrito (con plaza), en lista de espera o de baja.
  Nadie tiene prioridad: la plaza libre pasa al primero que se apuntó a la espera.
- La asistencia la marca el personal. Quien se apuntó, no vino y no se dio de baja cuenta como
  inasistencia, sin sanción.
- Solo valora quien asistió, durante 30 días: de 1 a 5 estrellas y un comentario que lee el personal.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from enum import Enum
from typing import Any

from . import limites
from .entidad import Editable, EntidadConId
from .errores import ReglaIncumplida
from .socios import Socio
from .utilidades import fecha_local
from .validaciones import (
    validar_entero,
    validar_fecha,
    validar_instante,
    validar_opcional,
    validar_texto,
    validar_tipo,
)

DIAS_PARA_VALORAR = 30
MAX_HORAS_CIERRE = 72
MAX_PUNTOS_ASISTENCIA = 100
MAX_AFORO = 10_000
MAX_EDAD_MINIMA = 99


def _texto_opcional(valor: Any, campo: str, maximo: int) -> str | None:
    """Texto opcional: None o vacío se guardan como None."""
    if valor is None or (isinstance(valor, str) and not valor.strip()):
        return None
    return validar_texto(valor, campo, maximo)


class EstadoActividad(Enum):
    """Si la actividad sigue en pie."""

    PUBLICADA = "Publicada"
    CANCELADA = "Cancelada"


class Actividad(EntidadConId, Editable):
    """Actividad con su ficha, horario, aforo e inscripción.

    Args:
        titulo: Título, hasta 120 caracteres.
        categoria: Categoría que decide la biblioteca (p. ej. "Club de lectura"), hasta 40.
        inicio: Comienzo, con zona horaria.
        fin: Final, con zona horaria; posterior al comienzo.
        lugar: Dónde es (p. ej. "Sala 2"), hasta 80.
        descripcion: Texto de la ficha, hasta 2000. Opcional.
        publico: A quién va dirigida (p. ej. "Adultos"), hasta 60.
        edad_minima: Edad mínima para apuntarse (0 = sin mínimo).
        accesibilidad: Notas de accesibilidad (p. ej. "Sala accesible, bucle magnético"). Opcional.
        aforo: Plazas; None = sin límite.
        con_inscripcion: Si hace falta apuntarse. Sin inscripción, el personal solo marca a quien viene.
        horas_cierre: Horas antes del comienzo en que se cierran las inscripciones (0 a 72).
        puntos_asistencia: Puntos de uso por asistir (0 a 100).

    Raises:
        TypeError: Si algún dato no es del tipo esperado.
        ValueError: Si algún dato no es válido o el final no es posterior al comienzo.
    """

    CAMPOS_EDITABLES = frozenset(
        {
            "titulo",
            "categoria",
            "inicio",
            "fin",
            "lugar",
            "descripcion",
            "publico",
            "edad_minima",
            "accesibilidad",
            "aforo",
            "con_inscripcion",
            "horas_cierre",
            "puntos_asistencia",
        }
    )

    def __init__(
        self,
        titulo: str,
        categoria: str,
        inicio: datetime,
        fin: datetime,
        lugar: str,
        *,
        descripcion: str | None = None,
        publico: str = "Todos los públicos",
        edad_minima: int = 0,
        accesibilidad: str | None = None,
        aforo: int | None = None,
        con_inscripcion: bool = True,
        horas_cierre: int = 2,
        puntos_asistencia: int = 20,
    ) -> None:
        self._id = None
        self.titulo = titulo
        self.categoria = categoria
        self.inicio = inicio
        self.fin = fin
        self._comprobar_horario()
        self.lugar = lugar
        self.descripcion = descripcion
        self.publico = publico
        self.edad_minima = edad_minima
        self.accesibilidad = accesibilidad
        self.aforo = aforo
        self.con_inscripcion = con_inscripcion
        self.horas_cierre = horas_cierre
        self.puntos_asistencia = puntos_asistencia
        self._estado = EstadoActividad.PUBLICADA
        self._motivo_cancelacion: str | None = None
        self._cancelada_el: datetime | None = None

    @classmethod
    def restaurar(
        cls, *, estado: EstadoActividad, motivo_cancelacion: str | None, cancelada_el: datetime | None, **datos: Any
    ) -> Actividad:
        """Reconstruye una actividad guardada.

        Args:
            estado: Publicada o cancelada.
            motivo_cancelacion: Motivo, si se canceló.
            cancelada_el: Instante de la cancelación, si se canceló.
            **datos: Argumentos del constructor.

        Returns:
            La actividad.

        Raises:
            TypeError: Si algún dato no es del tipo esperado.
            ValueError: Si una actividad cancelada no tiene motivo e instante, o una publicada los tiene.
        """
        actividad = cls(**datos)
        estado = validar_tipo(estado, EstadoActividad, "El estado")
        cancelada = estado is EstadoActividad.CANCELADA
        if cancelada != (motivo_cancelacion is not None) or cancelada != (cancelada_el is not None):
            raise ValueError("Una actividad cancelada lleva motivo e instante; una publicada, ninguno")
        actividad._estado = estado
        actividad._motivo_cancelacion = _texto_opcional(motivo_cancelacion, "El motivo", limites.MOTIVO_CANCELACION)
        actividad._cancelada_el = validar_opcional(cancelada_el, validar_instante, "La cancelación")
        return actividad

    def _comprobar_horario(self) -> None:
        if self._fin <= self._inicio:
            raise ValueError("El final de la actividad tiene que ser posterior al comienzo")

    def editar(self, **cambios: Any) -> None:
        """Ver Editable.editar. Además, el final tiene que seguir siendo posterior al comienzo.

        Raises:
            TypeError: Si algún valor no es del tipo esperado.
            ValueError: Si no hay cambios, algún campo no es editable, algún valor no es válido o
                el horario queda al revés.
        """
        antes = {campo: getattr(self, campo) for campo in cambios if campo in self.CAMPOS_EDITABLES}
        super().editar(**cambios)
        try:
            self._comprobar_horario()
        except ValueError:
            for campo, valor in antes.items():
                setattr(self, campo, valor)
            raise

    # --- ficha ---
    @property
    def titulo(self) -> str:
        """Título.

        Raises:
            TypeError: Si se asigna algo que no es texto.
            ValueError: Si está vacío o pasa de 120 caracteres.
        """
        return self._titulo

    @titulo.setter
    def titulo(self, valor: str) -> None:
        self._titulo = validar_texto(valor, "El título", limites.TITULO_ACTIVIDAD)

    @property
    def categoria(self) -> str:
        """Categoría (la lista la decide cada biblioteca).

        Raises:
            TypeError: Si se asigna algo que no es texto.
            ValueError: Si está vacía o pasa de 40 caracteres.
        """
        return self._categoria

    @categoria.setter
    def categoria(self, valor: str) -> None:
        self._categoria = validar_texto(valor, "La categoría", limites.CATEGORIA_ACTIVIDAD)

    @property
    def inicio(self) -> datetime:
        """Comienzo, en UTC.

        Raises:
            TypeError: Si se asigna algo que no es un datetime.
            ValueError: Si no lleva zona horaria.
        """
        return self._inicio

    @inicio.setter
    def inicio(self, valor: datetime) -> None:
        self._inicio = validar_instante(valor, "El comienzo")

    @property
    def fin(self) -> datetime:
        """Final, en UTC.

        Raises:
            TypeError: Si se asigna algo que no es un datetime.
            ValueError: Si no lleva zona horaria.
        """
        return self._fin

    @fin.setter
    def fin(self, valor: datetime) -> None:
        self._fin = validar_instante(valor, "El final")

    @property
    def lugar(self) -> str:
        """Dónde es.

        Raises:
            TypeError: Si se asigna algo que no es texto.
            ValueError: Si está vacío o pasa de 80 caracteres.
        """
        return self._lugar

    @lugar.setter
    def lugar(self, valor: str) -> None:
        self._lugar = validar_texto(valor, "El lugar", limites.LUGAR)

    @property
    def descripcion(self) -> str | None:
        """Texto de la ficha, o None.

        Raises:
            TypeError: Si se asigna algo que no es texto ni None.
            ValueError: Si pasa de 2000 caracteres.
        """
        return self._descripcion

    @descripcion.setter
    def descripcion(self, valor: str | None) -> None:
        self._descripcion = _texto_opcional(valor, "La descripción", limites.DESCRIPCION_ACTIVIDAD)

    @property
    def publico(self) -> str:
        """A quién va dirigida.

        Raises:
            TypeError: Si se asigna algo que no es texto.
            ValueError: Si está vacío o pasa de 60 caracteres.
        """
        return self._publico

    @publico.setter
    def publico(self, valor: str) -> None:
        self._publico = validar_texto(valor, "El público", limites.PUBLICO_ACTIVIDAD)

    @property
    def edad_minima(self) -> int:
        """Edad mínima para apuntarse (0 = sin mínimo).

        Raises:
            TypeError: Si se asigna algo que no es un entero.
            ValueError: Si no está entre 0 y 99.
        """
        return self._edad_minima

    @edad_minima.setter
    def edad_minima(self, valor: int) -> None:
        self._edad_minima = validar_entero(valor, "La edad mínima", minimo=0, maximo=MAX_EDAD_MINIMA)

    @property
    def accesibilidad(self) -> str | None:
        """Notas de accesibilidad, o None.

        Raises:
            TypeError: Si se asigna algo que no es texto ni None.
            ValueError: Si pasa de 200 caracteres.
        """
        return self._accesibilidad

    @accesibilidad.setter
    def accesibilidad(self, valor: str | None) -> None:
        self._accesibilidad = _texto_opcional(valor, "La accesibilidad", limites.ACCESIBILIDAD)

    @property
    def aforo(self) -> int | None:
        """Plazas, o None si no hay límite.

        Raises:
            TypeError: Si se asigna algo que no es un entero ni None.
            ValueError: Si no está entre 1 y 10000.
        """
        return self._aforo

    @aforo.setter
    def aforo(self, valor: int | None) -> None:
        self._aforo = validar_opcional(valor, validar_entero, "El aforo", minimo=1, maximo=MAX_AFORO)

    @property
    def con_inscripcion(self) -> bool:
        """Si hace falta apuntarse antes.

        Raises:
            TypeError: Si se asigna algo que no es un booleano.
        """
        return self._con_inscripcion

    @con_inscripcion.setter
    def con_inscripcion(self, valor: bool) -> None:
        self._con_inscripcion = validar_tipo(valor, bool, "Con inscripción")

    @property
    def horas_cierre(self) -> int:
        """Horas antes del comienzo en que se cierran las inscripciones.

        Raises:
            TypeError: Si se asigna algo que no es un entero.
            ValueError: Si no está entre 0 y 72.
        """
        return self._horas_cierre

    @horas_cierre.setter
    def horas_cierre(self, valor: int) -> None:
        self._horas_cierre = validar_entero(valor, "Las horas de cierre", minimo=0, maximo=MAX_HORAS_CIERRE)

    @property
    def puntos_asistencia(self) -> int:
        """Puntos de uso por asistir (0 = no da puntos).

        Raises:
            TypeError: Si se asigna algo que no es un entero.
            ValueError: Si no está entre 0 y 100.
        """
        return self._puntos_asistencia

    @puntos_asistencia.setter
    def puntos_asistencia(self, valor: int) -> None:
        self._puntos_asistencia = validar_entero(
            valor, "Los puntos por asistir", minimo=0, maximo=MAX_PUNTOS_ASISTENCIA
        )

    # --- estado y momentos ---
    @property
    def estado(self) -> EstadoActividad:
        """Publicada o cancelada. Solo cambia con ``cancelar``."""
        return self._estado

    @property
    def cancelada(self) -> bool:
        """True si la biblioteca la canceló."""
        return self._estado is EstadoActividad.CANCELADA

    @property
    def motivo_cancelacion(self) -> str | None:
        """Por qué se canceló, o None."""
        return self._motivo_cancelacion

    @property
    def cancelada_el(self) -> datetime | None:
        """Cuándo se canceló, o None."""
        return self._cancelada_el

    @property
    def dia(self) -> date:
        """Día de la actividad en la biblioteca (Madrid)."""
        return fecha_local(self._inicio)

    @property
    def cierre_inscripcion(self) -> datetime:
        """Instante en que se cierran las inscripciones."""
        return self._inicio - timedelta(hours=self._horas_cierre)

    def empezada(self, ahora: datetime) -> bool:
        """True si ya ha empezado en ese instante."""
        return validar_instante(ahora, "Ahora") >= self._inicio

    def terminada(self, ahora: datetime) -> bool:
        """True si ya ha terminado en ese instante."""
        return validar_instante(ahora, "Ahora") >= self._fin

    def motivo_para_no_inscribir(self, ahora: datetime) -> str | None:
        """Por qué no admite inscripciones ahora, o None si las admite.

        Args:
            ahora: Instante actual.

        Returns:
            El motivo, o None.
        """
        if self.cancelada:
            return f"«{self._titulo}» está cancelada"
        if not self._con_inscripcion:
            return f"«{self._titulo}» no necesita inscripción: basta con venir"
        if validar_instante(ahora, "Ahora") >= self.cierre_inscripcion:
            return f"Las inscripciones de «{self._titulo}» ya están cerradas"
        return None

    def cancelar(self, motivo: str, ahora: datetime) -> None:
        """La biblioteca la cancela; se avisará a los inscritos con el motivo.

        Args:
            motivo: Por qué, hasta 300 caracteres.
            ahora: Instante de la cancelación.

        Raises:
            TypeError: Si algún dato no es del tipo esperado.
            ValueError: Si ya estaba cancelada o ya terminó, o el motivo está vacío.
        """
        motivo = validar_texto(motivo, "El motivo", limites.MOTIVO_CANCELACION)
        ahora = validar_instante(ahora, "Ahora")
        if self.cancelada:
            raise ReglaIncumplida(f"«{self._titulo}» ya estaba cancelada")
        if self.terminada(ahora):
            raise ReglaIncumplida(f"«{self._titulo}» ya ha terminado")
        self._estado, self._motivo_cancelacion, self._cancelada_el = EstadoActividad.CANCELADA, motivo, ahora

    def __str__(self) -> str:
        return f"{self._prefijo_id()}{self._titulo} ({self.dia:%d/%m/%Y}, {self._lugar})"


class EstadoInscripcion(Enum):
    """Situación de un socio en una actividad."""

    INSCRITO = "Inscrito"
    EN_ESPERA = "En lista de espera"
    BAJA = "Se dio de baja"


class Inscripcion(EntidadConId):
    """Un socio en una actividad: con plaza, en lista de espera o de baja, y si asistió.

    Args:
        actividad: Actividad.
        socio: Socio.
        creada: Instante en que se apuntó (da el orden de la lista de espera).
        estado: INSCRITO o EN_ESPERA.

    Raises:
        TypeError: Si algún dato no es del tipo esperado.
        ValueError: Si el estado es BAJA.
    """

    _estado: EstadoInscripcion

    def __init__(
        self,
        actividad: Actividad,
        socio: Socio,
        creada: datetime,
        estado: EstadoInscripcion = EstadoInscripcion.INSCRITO,
    ) -> None:
        self._id = None
        self._actividad = validar_tipo(actividad, Actividad, "La actividad")
        self._socio = validar_tipo(socio, Socio, "El socio")
        self._entrar(validar_instante(creada, "La inscripción"), estado)

    def _entrar(self, creada: datetime, estado: EstadoInscripcion) -> None:
        estado = validar_tipo(estado, EstadoInscripcion, "El estado")
        if estado is EstadoInscripcion.BAJA:
            raise ValueError("Una inscripción nueva entra con plaza o en lista de espera")
        self._creada, self._estado, self._desde_espera = creada, estado, False
        self._plaza_desde = creada if estado is EstadoInscripcion.INSCRITO else None
        self._baja_el: datetime | None = None
        self._asistio: bool | None = None

    @classmethod
    def restaurar(
        cls,
        actividad: Actividad,
        socio: Socio,
        creada: datetime,
        *,
        estado: EstadoInscripcion,
        plaza_desde: datetime | None,
        desde_espera: bool,
        baja_el: datetime | None,
        asistio: bool | None,
    ) -> Inscripcion:
        """Reconstruye una inscripción guardada.

        Args:
            actividad: Actividad.
            socio: Socio.
            creada: Cuándo se apuntó.
            estado: Situación.
            plaza_desde: Desde cuándo tiene plaza, o None.
            desde_espera: Si la plaza le llegó desde la lista de espera.
            baja_el: Cuándo se dio de baja, o None.
            asistio: Si asistió (None = sin marcar).

        Returns:
            La inscripción.

        Raises:
            TypeError: Si algún dato no es del tipo esperado.
        """
        inscripcion = cls(actividad, socio, creada, EstadoInscripcion.EN_ESPERA)
        inscripcion._estado = validar_tipo(estado, EstadoInscripcion, "El estado")
        inscripcion._plaza_desde = validar_opcional(plaza_desde, validar_instante, "La plaza")
        inscripcion._desde_espera = validar_tipo(desde_espera, bool, "Desde la espera")
        inscripcion._baja_el = validar_opcional(baja_el, validar_instante, "La baja")
        inscripcion._asistio = validar_opcional(asistio, validar_tipo, bool, "Asistió")
        return inscripcion

    @property
    def actividad(self) -> Actividad:
        """Actividad."""
        return self._actividad

    @property
    def socio(self) -> Socio:
        """Socio."""
        return self._socio

    @property
    def creada(self) -> datetime:
        """Cuándo se apuntó (o se volvió a apuntar)."""
        return self._creada

    @property
    def estado(self) -> EstadoInscripcion:
        """Con plaza, en espera o de baja."""
        return self._estado

    @property
    def plaza_desde(self) -> datetime | None:
        """Desde cuándo tiene plaza, o None si no la tiene."""
        return self._plaza_desde

    @property
    def desde_espera(self) -> bool:
        """True si la plaza le llegó desde la lista de espera."""
        return self._desde_espera

    @property
    def baja_el(self) -> datetime | None:
        """Cuándo se dio de baja, o None."""
        return self._baja_el

    @property
    def asistio(self) -> bool | None:
        """Si asistió: True, False o None si el personal aún no lo ha marcado."""
        return self._asistio

    @property
    def con_plaza(self) -> bool:
        """True si está inscrito con plaza."""
        return self._estado is EstadoInscripcion.INSCRITO

    def inasistencia(self, ahora: datetime) -> bool:
        """True si tenía plaza, la actividad terminó y no consta que viniera (sin sanción).

        Args:
            ahora: Instante actual.

        Returns:
            Si cuenta como inasistencia.
        """
        return (
            self.con_plaza
            and not self._actividad.cancelada
            and self._actividad.terminada(ahora)
            and self._asistio is not True
        )

    def dar_plaza(self, ahora: datetime) -> None:
        """Pasa de la lista de espera a tener plaza.

        Args:
            ahora: Instante.

        Raises:
            ValueError: Si no estaba en lista de espera.
        """
        ahora = validar_instante(ahora, "Ahora")
        if self._estado is not EstadoInscripcion.EN_ESPERA:
            raise ReglaIncumplida("Solo se da plaza a quien está en lista de espera")
        self._estado, self._plaza_desde, self._desde_espera = EstadoInscripcion.INSCRITO, ahora, True

    def dar_de_baja(self, ahora: datetime) -> None:
        """El socio deja la actividad (o la lista de espera).

        Args:
            ahora: Instante.

        Raises:
            ValueError: Si ya estaba de baja o ya se marcó que asistió.
        """
        ahora = validar_instante(ahora, "Ahora")
        if self._estado is EstadoInscripcion.BAJA:
            raise ReglaIncumplida("Ya no estaba apuntado")
        if self._asistio:
            raise ReglaIncumplida("Ya consta que asistió")
        self._estado, self._plaza_desde, self._baja_el = EstadoInscripcion.BAJA, None, ahora
        self._asistio = None

    def volver(self, ahora: datetime, estado: EstadoInscripcion) -> None:
        """Se vuelve a apuntar tras darse de baja: entra al final, como uno nuevo.

        Args:
            ahora: Instante.
            estado: INSCRITO o EN_ESPERA.

        Raises:
            ValueError: Si no estaba de baja.
        """
        if self._estado is not EstadoInscripcion.BAJA:
            raise ReglaIncumplida("Ya está apuntado")
        self._entrar(validar_instante(ahora, "Ahora"), estado)

    def marcar_asistencia(self, asistio: bool) -> None:
        """El personal marca si vino.

        Args:
            asistio: True si vino; False si no.

        Raises:
            TypeError: Si no es un booleano.
            ValueError: Si no tiene plaza.
        """
        validar_tipo(asistio, bool, "Asistió")
        if not self.con_plaza:
            raise ReglaIncumplida("Solo se marca la asistencia de quien tiene plaza")
        self._asistio = asistio

    def __str__(self) -> str:
        return f"{self._socio.nombre_completo} en «{self._actividad.titulo}»: {self._estado.value.lower()}"


class Valoracion:
    """Opinión de un socio que asistió. Inmutable.

    Args:
        inscripcion: Inscripción con asistencia.
        estrellas: De 1 a 5.
        comentario: Texto para el personal, hasta 1000 caracteres. Opcional.
        fecha: Día en que valora.

    Raises:
        TypeError: Si algún dato no es del tipo esperado.
        ValueError: Si las estrellas no están entre 1 y 5 o el comentario es largo.
    """

    __slots__ = ("_inscripcion", "_estrellas", "_comentario", "_fecha")

    def __init__(self, inscripcion: Inscripcion, estrellas: int, comentario: str | None, fecha: date) -> None:
        self._inscripcion = validar_tipo(inscripcion, Inscripcion, "La inscripción")
        self._estrellas = validar_entero(estrellas, "Las estrellas", minimo=1, maximo=5)
        self._comentario = _texto_opcional(comentario, "El comentario", limites.COMENTARIO_VALORACION)
        self._fecha = validar_fecha(fecha, "La fecha")

    @property
    def inscripcion(self) -> Inscripcion:
        """Inscripción de quien valora."""
        return self._inscripcion

    @property
    def actividad(self) -> Actividad:
        """Actividad valorada."""
        return self._inscripcion.actividad

    @property
    def socio(self) -> Socio:
        """Quien valora."""
        return self._inscripcion.socio

    @property
    def estrellas(self) -> int:
        """De 1 a 5."""
        return self._estrellas

    @property
    def comentario(self) -> str | None:
        """Comentario (solo lo ve el personal), o None."""
        return self._comentario

    @property
    def fecha(self) -> date:
        """Día en que valoró."""
        return self._fecha
