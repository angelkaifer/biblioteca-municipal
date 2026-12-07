"""Actividades: programación, inscripciones con lista de espera, asistencia, valoraciones y sus puntos.

- Cada operación valida antes de tocar nada y se guarda en una transacción (``with self._uow``).
- Nadie tiene prioridad: la plaza que se libera pasa al primero de la lista de espera, en el
  orden en que se apuntaron. Los avisos (plaza, cancelación...) los apunta el barrido de avisos
  leyendo el estado; este servicio no envía nada.
- Los puntos por asistir y por valorar se apuntan en la misma transacción que los produce. Si el
  personal desmarca una asistencia, se apunta una anulación en negativo: los apuntes nunca se borran.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from ..dominio import utilidades
from ..dominio.actividades import DIAS_PARA_VALORAR, Actividad, EstadoInscripcion, Inscripcion, Valoracion
from ..dominio.errores import Duplicado, NoEncontrado, ReglaIncumplida
from ..dominio.fidelidad import MotivoPuntos, MovimientoPuntos
from ..dominio.socios import EstadoSocio, Socio
from ..dominio.utilidades import fecha_local, inicio_del_dia
from ..dominio.validaciones import validar_instante, validar_tipo
from .comprobaciones import socio_registrado
from .paginacion import LIMITE_POR_DEFECTO, Pagina, validar_pagina
from .puertos import UnidadDeTrabajo
from .temporadas import revisar_ruta

MIN_VALORACIONES_PUBLICAS = 3  # Con menos, una sola opinión pesaría demasiado: no se publica la media.
MOTIVOS_ASISTENCIA = (MotivoPuntos.ASISTENCIA, MotivoPuntos.ANULACION)


@dataclass(frozen=True, slots=True)
class Plazas:
    """Ocupación de una actividad.

    Attributes:
        aforo: Plazas totales, o None si no hay límite.
        ocupadas: Socios con plaza.
        en_espera: Socios en lista de espera.
    """

    aforo: int | None
    ocupadas: int
    en_espera: int

    @property
    def libres(self) -> int | None:
        """Plazas libres, o None si no hay límite."""
        return None if self.aforo is None else max(0, self.aforo - self.ocupadas)

    @property
    def hay_sitio(self) -> bool:
        """True si alguien más puede entrar con plaza."""
        return self.aforo is None or self.ocupadas < self.aforo


@dataclass(frozen=True, slots=True)
class Opinion:
    """Resumen de las valoraciones de una actividad o de una categoría.

    Attributes:
        valoraciones: Cuántas hay.
        media: Media de estrellas con un decimal, o None si no hay ninguna.
    """

    valoraciones: int
    media: Decimal | None

    @property
    def publica(self) -> bool:
        """True si hay bastantes valoraciones para enseñar la media al público."""
        return self.valoraciones >= MIN_VALORACIONES_PUBLICAS


@dataclass(frozen=True, slots=True)
class ResumenCategoria:
    """Balance de una categoría de actividades ya celebradas.

    Attributes:
        categoria: Categoría.
        actividades: Actividades celebradas (sin contar las canceladas).
        inscritos: Plazas ocupadas en total.
        asistentes: Asistencias marcadas.
        opinion: Valoraciones y media.
    """

    categoria: str
    actividades: int
    inscritos: int
    asistentes: int
    opinion: Opinion


def opinion_de(valoraciones: tuple[Valoracion, ...] | list[Valoracion]) -> Opinion:
    """Calcula cuántas valoraciones hay y su media (redondeada a un decimal, la mitad hacia arriba).

    Args:
        valoraciones: Valoraciones.

    Returns:
        El resumen. Ej.: 5, 4 y 4 estrellas -> media 4,3.
    """
    if not valoraciones:
        return Opinion(0, None)
    media = Decimal(sum(v.estrellas for v in valoraciones)) / len(valoraciones)
    return Opinion(len(valoraciones), media.quantize(Decimal("0.1"), ROUND_HALF_UP))


class ServicioActividades:
    """Programación de actividades, inscripciones, asistencia y valoraciones.

    Args:
        uow: Unidad de trabajo.

    Raises:
        TypeError: Si no es una unidad de trabajo.
    """

    def __init__(self, uow: UnidadDeTrabajo) -> None:
        self._uow = validar_tipo(uow, UnidadDeTrabajo, "La unidad de trabajo")

    @staticmethod
    def _ahora(ahora: datetime | None) -> datetime:
        return validar_instante(ahora or utilidades.ahora_utc(), "Ahora")

    # ------------------------------------------------------------ programación
    def crear(
        self, titulo: str, categoria: str, inicio: datetime, fin: datetime, lugar: str, **opciones: Any
    ) -> Actividad:
        """Programa una actividad nueva.

        Args:
            titulo: Título.
            categoria: Categoría (texto de la biblioteca).
            inicio: Comienzo, con zona horaria.
            fin: Final, con zona horaria.
            lugar: Dónde.
            **opciones: El resto de la ficha (ver ``Actividad``).

        Returns:
            La actividad, con id.

        Raises:
            TypeError: Si algún dato no es del tipo esperado.
            ValueError: Si algún dato no es válido.
        """
        actividad = Actividad(titulo, categoria, inicio, fin, lugar, **opciones)
        with self._uow:
            self._uow.actividades.agregar(actividad)
        return actividad

    def obtener(self, id_actividad: int) -> Actividad:
        """Busca una actividad por su id.

        Args:
            id_actividad: Id.

        Returns:
            La actividad.

        Raises:
            NoEncontrado: Si no existe.
        """
        actividad = self._uow.actividades.obtener(id_actividad)
        if actividad is None:
            raise NoEncontrado(f"No existe la actividad con id {id_actividad}")
        return actividad

    def _comprobar(self, actividad: Actividad) -> Actividad:
        validar_tipo(actividad, Actividad, "La actividad")
        if actividad.id is None or self._uow.actividades.obtener(actividad.id) is not actividad:
            raise NoEncontrado(f"La actividad «{actividad.titulo}» no está registrada")
        return actividad

    def modificar(self, actividad: Actividad, ahora: datetime | None = None, **cambios: Any) -> Actividad:
        """Corrige la ficha. Si se amplía el aforo, las plazas nuevas pasan a la lista de espera.

        Args:
            actividad: Actividad registrada.
            ahora: Instante actual. Por defecto, el reloj.
            **cambios: Campos de ``Actividad.CAMPOS_EDITABLES``.

        Returns:
            La actividad cambiada.

        Raises:
            TypeError: Si algún valor no es del tipo esperado.
            ValueError: Si algún valor no es válido.
            ReglaIncumplida: Si está cancelada o terminada, el aforo queda por debajo de los
                inscritos o se quita la inscripción habiendo socios apuntados.
        """
        self._comprobar(actividad)
        ahora = self._ahora(ahora)
        if actividad.cancelada:
            raise ReglaIncumplida(f"«{actividad.titulo}» está cancelada")
        if actividad.terminada(ahora):
            raise ReglaIncumplida(f"«{actividad.titulo}» ya ha terminado")
        apuntadas = [
            i
            for i in self._uow.actividades.inscripciones(actividad.id_guardado)
            if i.estado is not EstadoInscripcion.BAJA
        ]
        ocupadas = sum(i.con_plaza for i in apuntadas)
        aforo = cambios.get("aforo", actividad.aforo)
        if isinstance(aforo, int) and not isinstance(aforo, bool) and aforo < ocupadas:
            raise ReglaIncumplida(f"Ya hay {ocupadas} socios con plaza: el aforo no puede bajar de ahí")
        if cambios.get("con_inscripcion") is False and apuntadas:
            raise ReglaIncumplida("Hay socios apuntados: no se puede quitar la inscripción")
        with self._uow:
            actividad.editar(**cambios)
            if not actividad.empezada(ahora):
                self._repartir_plazas(actividad, ahora)
        return actividad

    def duplicar(self, actividad: Actividad, inicio: datetime, fin: datetime) -> Actividad:
        """Programa otra sesión igual en otro horario (sin inscritos ni valoraciones).

        Args:
            actividad: Actividad de modelo.
            inicio: Comienzo de la nueva.
            fin: Final de la nueva.

        Returns:
            La actividad nueva, con id.

        Raises:
            TypeError: Si algún dato no es del tipo esperado.
            ValueError: Si el horario no es válido.
        """
        self._comprobar(actividad)
        ficha = {campo: getattr(actividad, campo) for campo in Actividad.CAMPOS_EDITABLES}
        ficha |= {"inicio": inicio, "fin": fin}
        return self.crear(**ficha)

    def cancelar(self, actividad: Actividad, motivo: str, ahora: datetime | None = None) -> Actividad:
        """Cancela la actividad; el barrido avisará con el motivo a inscritos y lista de espera.

        Args:
            actividad: Actividad registrada.
            motivo: Por qué.
            ahora: Instante. Por defecto, el reloj.

        Returns:
            La actividad cancelada.

        Raises:
            TypeError: Si algún dato no es del tipo esperado.
            ValueError: Si el motivo está vacío.
            ReglaIncumplida: Si ya estaba cancelada o ya terminó.
        """
        self._comprobar(actividad)
        with self._uow:
            actividad.cancelar(motivo, self._ahora(ahora))
        return actividad

    def proximas(
        self, ahora: datetime | None = None, desde: int = 0, limite: int = LIMITE_POR_DEFECTO
    ) -> Pagina[Actividad]:
        """Actividades de hoy en adelante, de la más cercana a la más lejana (también las canceladas).

        Args:
            ahora: Instante actual. Por defecto, el reloj.
            desde: Cuántas saltar.
            limite: Tamaño de la página.

        Returns:
            La página.
        """
        desde, limite = validar_pagina(desde, limite)
        inicio = inicio_del_dia(fecha_local(self._ahora(ahora)))
        repo = self._uow.actividades
        return Pagina(repo.entre(inicio, saltar=desde, limite=limite), repo.contar_entre(inicio), desde, limite)

    def pasadas(
        self, ahora: datetime | None = None, desde: int = 0, limite: int = LIMITE_POR_DEFECTO
    ) -> Pagina[Actividad]:
        """Actividades de días anteriores, de la más reciente a la más antigua.

        Args:
            ahora: Instante actual. Por defecto, el reloj.
            desde: Cuántas saltar.
            limite: Tamaño de la página.

        Returns:
            La página.
        """
        desde, limite = validar_pagina(desde, limite)
        hasta = inicio_del_dia(fecha_local(self._ahora(ahora)))
        repo = self._uow.actividades
        return Pagina(
            repo.entre(None, hasta, al_reves=True, saltar=desde, limite=limite),
            repo.contar_entre(None, hasta),
            desde,
            limite,
        )

    def categorias(self) -> tuple[str, ...]:
        """Categorías usadas hasta ahora, para sugerirlas al programar."""
        return self._uow.actividades.categorias()

    def plazas(self, actividad: Actividad) -> Plazas:
        """Ocupación de la actividad.

        Args:
            actividad: Actividad registrada.

        Returns:
            Aforo, plazas ocupadas y lista de espera.
        """
        self._comprobar(actividad)
        return self._plazas(actividad, self._uow.actividades.inscripciones(actividad.id_guardado))

    @staticmethod
    def _plazas(actividad: Actividad, inscripciones: tuple[Inscripcion, ...]) -> Plazas:
        ocupadas = sum(i.con_plaza for i in inscripciones)
        en_espera = sum(i.estado is EstadoInscripcion.EN_ESPERA for i in inscripciones)
        return Plazas(actividad.aforo, ocupadas, en_espera)

    def _repartir_plazas(self, actividad: Actividad, ahora: datetime) -> None:
        """Da las plazas libres a la lista de espera, por orden de llegada."""
        inscripciones = self._uow.actividades.inscripciones(actividad.id_guardado)
        plazas = self._plazas(actividad, inscripciones)
        libres = len(inscripciones) if plazas.libres is None else plazas.libres
        for inscripcion in inscripciones:
            if libres == 0:
                break
            if inscripcion.estado is EstadoInscripcion.EN_ESPERA:
                inscripcion.dar_plaza(ahora)
                libres -= 1

    # ------------------------------------------------------------ inscripciones
    def inscripcion(self, actividad: Actividad, socio: Socio) -> Inscripcion | None:
        """Inscripción del socio en la actividad (también si se dio de baja), o None.

        Args:
            actividad: Actividad registrada.
            socio: Socio.

        Returns:
            La inscripción, o None.
        """
        self._comprobar(actividad)
        validar_tipo(socio, Socio, "El socio")
        if socio.id is None:  # Sin guardar: no puede estar apuntado.
            return None
        return self._uow.actividades.inscripcion_de(actividad.id_guardado, socio.id)

    def inscribir(self, actividad: Actividad, socio: Socio, ahora: datetime | None = None) -> Inscripcion:
        """Apunta al socio: con plaza si queda sitio y nadie espera; si no, al final de la lista de espera.

        Args:
            actividad: Actividad registrada.
            socio: Socio registrado.
            ahora: Instante. Por defecto, el reloj.

        Returns:
            Su inscripción (mira ``estado`` para saber si tiene plaza).

        Raises:
            NoEncontrado: Si la actividad o el socio no están registrados.
            ReglaIncumplida: Si la actividad no admite inscripciones, el socio está de baja o no
                tiene la edad mínima.
            Duplicado: Si ya estaba apuntado.
        """
        self._comprobar(actividad)
        socio_registrado(self._uow, socio)
        ahora = self._ahora(ahora)
        motivo = actividad.motivo_para_no_inscribir(ahora)
        if motivo is not None:
            raise ReglaIncumplida(motivo)
        if socio.estado is EstadoSocio.BAJA:
            raise ReglaIncumplida(f"{socio.nombre_completo} está de baja")
        if socio.edad(actividad.dia) < actividad.edad_minima:
            raise ReglaIncumplida(f"«{actividad.titulo}» es a partir de {actividad.edad_minima} años")
        previa = self._uow.actividades.inscripcion_de(actividad.id_guardado, socio.id_guardado)
        if previa is not None and previa.estado is not EstadoInscripcion.BAJA:
            raise Duplicado(f"{socio.nombre_completo} ya está apuntado a «{actividad.titulo}»")
        inscripciones = self._uow.actividades.inscripciones(actividad.id_guardado)
        plazas = self._plazas(actividad, inscripciones)
        estado = (
            EstadoInscripcion.INSCRITO if plazas.hay_sitio and plazas.en_espera == 0 else EstadoInscripcion.EN_ESPERA
        )
        with self._uow:
            if previa is None:
                previa = Inscripcion(actividad, socio, ahora, estado)
                self._uow.actividades.agregar_inscripcion(previa)
            else:
                previa.volver(ahora, estado)
        return previa

    def desapuntar(self, actividad: Actividad, socio: Socio, ahora: datetime | None = None) -> Inscripcion:
        """Da de baja al socio (o lo saca de la lista de espera). Su plaza pasa al primero que espera.

        Args:
            actividad: Actividad registrada.
            socio: Socio apuntado.
            ahora: Instante. Por defecto, el reloj.

        Returns:
            Su inscripción, de baja.

        Raises:
            NoEncontrado: Si no estaba apuntado.
            ReglaIncumplida: Si la actividad ya empezó o ya consta que asistió.
        """
        self._comprobar(actividad)
        ahora = self._ahora(ahora)
        inscripcion = self.inscripcion(actividad, socio)
        if inscripcion is None or inscripcion.estado is EstadoInscripcion.BAJA:
            raise NoEncontrado(f"{socio.nombre_completo} no está apuntado a «{actividad.titulo}»")
        if actividad.empezada(ahora):
            raise ReglaIncumplida(f"«{actividad.titulo}» ya ha empezado")
        with self._uow:
            inscripcion.dar_de_baja(ahora)
            if not actividad.cancelada:
                self._repartir_plazas(actividad, ahora)
        return inscripcion

    def inscripciones(self, actividad: Actividad) -> tuple[Inscripcion, ...]:
        """Todas las inscripciones de la actividad, en orden de llegada (también las bajas).

        Args:
            actividad: Actividad registrada.

        Returns:
            Las inscripciones.
        """
        self._comprobar(actividad)
        return self._uow.actividades.inscripciones(actividad.id_guardado)

    def de_socio(self, socio: Socio) -> tuple[Inscripcion, ...]:
        """Actividades a las que se ha apuntado el socio, por fecha (también las bajas).

        Args:
            socio: Socio.

        Returns:
            Sus inscripciones.
        """
        validar_tipo(socio, Socio, "El socio")
        return self._uow.actividades.inscripciones_de_socio(socio.id_guardado)

    def inasistencias(self, socio: Socio, ahora: datetime | None = None) -> tuple[Inscripcion, ...]:
        """Actividades en las que tenía plaza y no consta que viniera. Solo informan: no hay sanción.

        Args:
            socio: Socio.
            ahora: Instante. Por defecto, el reloj.

        Returns:
            Esas inscripciones, por fecha.
        """
        ahora = self._ahora(ahora)
        return tuple(i for i in self.de_socio(socio) if i.inasistencia(ahora))

    # ------------------------------------------------------------ asistencia
    def marcar_asistencia(
        self, actividad: Actividad, socio: Socio, asistio: bool, ahora: datetime | None = None
    ) -> Inscripcion:
        """El personal marca si el socio vino. Quien viene sin apuntarse entra si queda sitio.

        Marcar que vino apunta los puntos de asistencia de la actividad (con fecha del día de la
        actividad); desmarcarlo apunta una anulación por lo mismo, en negativo.

        Args:
            actividad: Actividad registrada, ya en su día.
            socio: Socio registrado.
            asistio: True si vino; False si no.
            ahora: Instante. Por defecto, el reloj.

        Returns:
            Su inscripción.

        Raises:
            TypeError: Si `asistio` no es un booleano.
            ReglaIncumplida: Si la actividad está cancelada o aún no es su día, o el socio viene sin
                plaza y no queda sitio.
            NoEncontrado: Si el socio no está registrado, o se marca que no vino a alguien sin plaza.
        """
        self._comprobar(actividad)
        socio_registrado(self._uow, socio)
        validar_tipo(asistio, bool, "Asistió")
        ahora = self._ahora(ahora)
        if actividad.cancelada:
            raise ReglaIncumplida(f"«{actividad.titulo}» está cancelada")
        if fecha_local(ahora) < actividad.dia:
            raise ReglaIncumplida(f"La asistencia se marca a partir del día de la actividad ({actividad.dia:%d/%m/%Y})")
        inscripcion = self._uow.actividades.inscripcion_de(actividad.id_guardado, socio.id_guardado)
        sin_plaza = inscripcion is None or not inscripcion.con_plaza
        if sin_plaza and not asistio:
            raise NoEncontrado(f"{socio.nombre_completo} no tiene plaza en «{actividad.titulo}»")
        if sin_plaza and not self.plazas(actividad).hay_sitio:
            raise ReglaIncumplida(f"No queda sitio en «{actividad.titulo}»")
        with self._uow:
            if inscripcion is None:  # Vino sin apuntarse.
                inscripcion = Inscripcion(actividad, socio, ahora)
                self._uow.actividades.agregar_inscripcion(inscripcion)
            elif inscripcion.estado is EstadoInscripcion.EN_ESPERA:
                inscripcion.dar_plaza(ahora)
            elif inscripcion.estado is EstadoInscripcion.BAJA:
                inscripcion.volver(ahora, EstadoInscripcion.INSCRITO)
            inscripcion.marcar_asistencia(asistio)
            self._ajustar_puntos_asistencia(inscripcion)
            revisar_ruta(self._uow, socio, actividad.dia)
        return inscripcion

    def _ajustar_puntos_asistencia(self, inscripcion: Inscripcion) -> None:
        """Deja el saldo de asistencia en sus puntos si vino, o en 0 si no."""
        actividad, socio = inscripcion.actividad, inscripcion.socio
        apuntados = sum(
            m.puntos
            for m in self._uow.fidelidad.de_socio(socio.id_guardado, actividad.dia)
            if m.inscripcion is inscripcion and m.motivo in MOTIVOS_ASISTENCIA
        )
        if inscripcion.asistio and apuntados == 0 and actividad.puntos_asistencia > 0:
            self._uow.fidelidad.agregar(
                MovimientoPuntos(
                    socio, actividad.dia, MotivoPuntos.ASISTENCIA, actividad.puntos_asistencia, inscripcion=inscripcion
                )
            )
        elif not inscripcion.asistio and apuntados > 0:
            self._uow.fidelidad.agregar(
                MovimientoPuntos(socio, actividad.dia, MotivoPuntos.ANULACION, -apuntados, inscripcion=inscripcion)
            )

    # ------------------------------------------------------------ valoraciones
    def ultimo_dia_para_valorar(self, actividad: Actividad) -> date:
        """Último día (incluido) en que los asistentes pueden valorar la actividad.

        Args:
            actividad: Actividad.

        Returns:
            El día en que termina más 30 días.
        """
        return fecha_local(validar_tipo(actividad, Actividad, "La actividad").fin) + timedelta(days=DIAS_PARA_VALORAR)

    def puede_valorar(self, inscripcion: Inscripcion, ahora: datetime | None = None) -> str | None:
        """Por qué no puede valorar, o None si puede.

        Args:
            inscripcion: Inscripción del socio.
            ahora: Instante. Por defecto, el reloj.

        Returns:
            El motivo, o None.
        """
        validar_tipo(inscripcion, Inscripcion, "La inscripción")
        ahora, actividad = self._ahora(ahora), inscripcion.actividad
        if inscripcion.asistio is not True:
            return "Solo pueden valorar quienes asistieron"
        if not actividad.terminada(ahora):
            return f"«{actividad.titulo}» aún no ha terminado"
        if fecha_local(ahora) > self.ultimo_dia_para_valorar(actividad):
            return f"El plazo para valorar acabó el {self.ultimo_dia_para_valorar(actividad):%d/%m/%Y}"
        if self._uow.actividades.valoracion_de(inscripcion.id_guardado) is not None:
            return f"Ya has valorado «{actividad.titulo}»"
        return None

    def valorar(
        self,
        actividad: Actividad,
        socio: Socio,
        estrellas: int,
        comentario: str | None = None,
        ahora: datetime | None = None,
    ) -> Valoracion:
        """El socio valora una actividad a la que asistió. Suma los puntos por valorar.

        Args:
            actividad: Actividad registrada.
            socio: Socio que asistió.
            estrellas: De 1 a 5.
            comentario: Opcional; solo lo lee el personal.
            ahora: Instante. Por defecto, el reloj.

        Returns:
            La valoración.

        Raises:
            TypeError: Si algún dato no es del tipo esperado.
            ValueError: Si las estrellas no van de 1 a 5 o el comentario es muy largo.
            NoEncontrado: Si el socio no se apuntó.
            ReglaIncumplida: Si no asistió, aún no terminó, se pasó el plazo o ya la valoró.
        """
        ahora = self._ahora(ahora)
        inscripcion = self.inscripcion(actividad, socio)
        if inscripcion is None:
            raise NoEncontrado(f"{socio.nombre_completo} no se apuntó a «{actividad.titulo}»")
        motivo = self.puede_valorar(inscripcion, ahora)
        if motivo is not None:
            raise ReglaIncumplida(motivo)
        hoy = fecha_local(ahora)
        valoracion = Valoracion(inscripcion, estrellas, comentario, hoy)
        with self._uow:
            self._uow.actividades.agregar_valoracion(valoracion)
            puntos = self._uow.fidelidad.ajustes().puntos_por(MotivoPuntos.VALORACION)
            if puntos > 0:
                self._uow.fidelidad.agregar(
                    MovimientoPuntos(socio, hoy, MotivoPuntos.VALORACION, puntos, inscripcion=inscripcion)
                )
            revisar_ruta(self._uow, socio, hoy)
        return valoracion

    def valoraciones(self, actividad: Actividad) -> tuple[Valoracion, ...]:
        """Valoraciones de la actividad, con comentarios (solo para el personal).

        Args:
            actividad: Actividad registrada.

        Returns:
            Las valoraciones.
        """
        self._comprobar(actividad)
        return self._uow.actividades.valoraciones(actividad.id)

    def opinion(self, actividad: Actividad) -> Opinion:
        """Número de valoraciones y media de la actividad.

        Args:
            actividad: Actividad registrada.

        Returns:
            El resumen (la media solo se publica si ``publica``).
        """
        return opinion_de(self.valoraciones(actividad))

    def valoracion_de(self, inscripcion: Inscripcion) -> Valoracion | None:
        """Valoración que dejó el socio en esa inscripción, o None.

        Args:
            inscripcion: Inscripción guardada.

        Returns:
            La valoración, o None.
        """
        validar_tipo(inscripcion, Inscripcion, "La inscripción")
        return self._uow.actividades.valoracion_de(inscripcion.id_guardado)

    def resumen_por_categoria(self, ahora: datetime | None = None) -> tuple[ResumenCategoria, ...]:
        """Balance de lo ya celebrado por categoría: inscritos, asistentes y valoraciones.

        Args:
            ahora: Instante. Por defecto, el reloj.

        Returns:
            Una fila por categoría, por orden alfabético.
        """
        ahora = self._ahora(ahora)
        repo = self._uow.actividades
        por_categoria: dict[str, list[Actividad]] = defaultdict(list)
        for actividad in repo.entre(None, ahora):
            if not actividad.cancelada and actividad.terminada(ahora):
                por_categoria[actividad.categoria].append(actividad)
        filas = []
        for categoria in sorted(por_categoria, key=str.casefold):
            actividades = por_categoria[categoria]
            inscripciones = [i for a in actividades for i in repo.inscripciones(a.id_guardado)]
            valoraciones = [v for a in actividades for v in repo.valoraciones(a.id)]
            filas.append(
                ResumenCategoria(
                    categoria,
                    len(actividades),
                    sum(i.con_plaza for i in inscripciones),
                    sum(i.asistio is True for i in inscripciones),
                    opinion_de(valoraciones),
                )
            )
        return tuple(filas)
