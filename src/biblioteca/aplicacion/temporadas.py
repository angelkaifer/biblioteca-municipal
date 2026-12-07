"""Casos de uso de las temporadas del plan de fidelidad (ruta de retos trimestral).

- ``ServicioTemporadas``: el personal programa temporadas (rutas, retos y premios) y cualquiera
  consulta la vigente; el socio ve su progreso y sus sellos.
- ``revisar_ruta``: la llaman las operaciones que pueden cumplir un reto (prestar, devolver,
  marcar asistencia, valorar), dentro de su transacción. Da los puntos de las casillas nuevas y,
  al completar la ruta, el sello y los puntos finales. Es idempotente: cada casilla se apunta una
  vez (restricción única en la base de datos) y lo ganado no se quita aunque luego un reto deje de
  cumplirse (p. ej. una devolución con retraso).
"""

from __future__ import annotations

from datetime import date
from typing import Any, Iterable

from ..dominio.errores import NoEncontrado, ReglaIncumplida
from ..dominio.fidelidad import MotivoPuntos, MovimientoPuntos
from ..dominio.socios import Socio
from ..dominio.temporadas import Hechos, Progreso, Ruta, Sello, Temporada, TipoReto, calcular_progreso
from ..dominio.utilidades import fecha_o_hoy, sumar_anios
from ..dominio.validaciones import validar_tipo
from .comprobaciones import socio_registrado
from .puertos import UnidadDeTrabajo

# Lo que se puede cambiar de una temporada que ya ha empezado (lo demás cambiaría las reglas a mitad).
EDITABLES_EMPEZADA = frozenset({"nombre", "fin"})


def hechos_de(uow: UnidadDeTrabajo, socio: Socio, temporada: Temporada) -> Hechos:
    """Reúne lo que el socio ha hecho en la temporada.

    Args:
        uow: Unidad de trabajo.
        socio: Socio registrado.
        temporada: Temporada.

    Returns:
        Préstamos que salieron y devoluciones dentro de sus fechas, temas del año anterior a su
        inicio, asistencias a actividades de esas fechas y valoraciones hechas en ellas.
    """
    inicio, fin = temporada.inicio, temporada.fin

    def dentro(dia: date | None) -> bool:
        return dia is not None and inicio <= dia <= fin

    prestamos = uow.prestamos.de_socio(socio.id_guardado)
    hace_un_anio = sumar_anios(inicio, -1)
    asistidas = [i for i in uow.actividades.inscripciones_de_socio(socio.id_guardado) if i.asistio is True]
    valoradas = [uow.actividades.valoracion_de(i.id_guardado) for i in asistidas]
    return Hechos(
        prestamos=tuple(p for p in prestamos if dentro(p.fecha_salida)),
        devoluciones=tuple(p for p in prestamos if dentro(p.fecha_devolucion)),
        materias_previas=frozenset(
            m for p in prestamos if hace_un_anio <= p.fecha_salida < inicio for m in p.obra.materias
        ),
        asistencias=sum(dentro(i.actividad.dia) for i in asistidas),
        valoraciones=sum(v is not None and dentro(v.fecha) for v in valoradas),
    )


def progreso_de(uow: UnidadDeTrabajo, socio: Socio, temporada: Temporada) -> Progreso | None:
    """Progreso del socio en su ruta de la temporada, o None si ninguna ruta es para su edad.

    Args:
        uow: Unidad de trabajo.
        socio: Socio registrado.
        temporada: Temporada.

    Returns:
        El progreso, o None.
    """
    ruta = temporada.ruta_de(socio)
    return None if ruta is None else calcular_progreso(temporada, ruta, hechos_de(uow, socio, temporada))


def revisar_ruta(uow: UnidadDeTrabajo, socio: Socio, fecha: date) -> Progreso | None:
    """Da al socio lo que haya alcanzado en la ruta de la temporada de ese día y aún no tenga.

    Se llama dentro de la transacción de la operación que puede cumplir un reto.

    Args:
        uow: Unidad de trabajo.
        socio: Socio registrado.
        fecha: Día del hecho (préstamo, devolución, actividad o valoración).

    Returns:
        El progreso, o None si ese día no hay temporada o ninguna ruta es para su edad.
    """
    temporada = uow.temporadas.en_curso(fecha)
    if temporada is None:
        return None
    progreso = progreso_de(uow, socio, temporada)
    if progreso is None:
        return None
    apuntadas = {
        m.casilla for m in uow.fidelidad.de_socio(socio.id_guardado, temporada.inicio) if m.temporada is temporada
    }

    def apuntar(casilla: int, puntos: int) -> None:
        if puntos > 0 and casilla not in apuntadas:
            uow.fidelidad.agregar(
                MovimientoPuntos(socio, fecha, MotivoPuntos.RUTA, puntos, temporada=temporada, casilla=casilla)
            )

    for premio in progreso.alcanzados:
        apuntar(premio.retos, premio.puntos)
    if progreso.completada:
        if not any(s.temporada is temporada for s in uow.temporadas.sellos_de(socio.id_guardado)):
            uow.temporadas.agregar_sello(Sello(socio, temporada, fecha))
        apuntar(len(progreso.ruta.retos), temporada.puntos_final)
    return progreso


class ServicioTemporadas:
    """Temporadas: programarlas, consultarlas y ver cómo va cada socio.

    Args:
        uow: Unidad de trabajo compartida con el resto de servicios.

    Raises:
        TypeError: Si `uow` no es una unidad de trabajo.
    """

    def __init__(self, uow: UnidadDeTrabajo) -> None:
        self._uow = validar_tipo(uow, UnidadDeTrabajo, "La unidad de trabajo")

    def nombre_seccion(self, codigo: str) -> str | None:
        """Nombre de una sección por su código (para explicar los retos de sección), o None."""
        seccion = self._uow.secciones.obtener(codigo)
        return None if seccion is None else seccion.nombre

    def _secciones_existen(self, rutas: Iterable[Ruta]) -> None:
        """Comprueba que los retos de sección apuntan a secciones de la biblioteca."""
        for ruta in rutas:
            for reto in ruta.retos:
                if reto.tipo is TipoReto.SECCION and self._uow.secciones.obtener(reto.parametro or "") is None:
                    raise NoEncontrado(f"El reto «{reto.titulo}» pide la sección {reto.parametro}, que no existe")

    def _sin_solapes(self, temporada: Temporada, inicio: date, fin: date) -> None:
        """Comprueba que ninguna otra temporada coincide en fechas."""
        for otra in self._uow.temporadas.todas():
            if otra is not temporada and otra.inicio <= fin and inicio <= otra.fin:
                raise ReglaIncumplida(f"Coincide en fechas con «{otra.nombre}»")

    def crear(self, nombre: str, inicio: date, fin: date, rutas: Iterable[Ruta], **opciones: Any) -> Temporada:
        """Programa una temporada.

        Args:
            nombre: Nombre.
            inicio: Primer día.
            fin: Último día.
            rutas: Rutas por tramo de edad.
            **opciones: ``premios`` y ``puntos_final`` (ver ``Temporada``).

        Returns:
            La temporada, con id.

        Raises:
            TypeError: Si algún dato no es del tipo esperado.
            ValueError: Si algún dato no es válido.
            NoEncontrado: Si un reto pide una sección que no existe.
            ReglaIncumplida: Si coincide en fechas con otra.
        """
        temporada = Temporada(nombre, inicio, fin, rutas, **opciones)
        self._secciones_existen(temporada.rutas)
        self._sin_solapes(temporada, inicio, fin)
        with self._uow:
            self._uow.temporadas.agregar(temporada)
        return temporada

    def obtener(self, id_temporada: int) -> Temporada:
        """Busca una temporada por su id.

        Args:
            id_temporada: Id.

        Returns:
            La temporada.

        Raises:
            NoEncontrado: Si no existe.
        """
        temporada = self._uow.temporadas.obtener(id_temporada)
        if temporada is None:
            raise NoEncontrado(f"No existe la temporada con id {id_temporada}")
        return temporada

    def todas(self) -> tuple[Temporada, ...]:
        """Todas las temporadas, de la más reciente a la más antigua."""
        return self._uow.temporadas.todas()

    def en_curso(self, fecha: date | None = None) -> Temporada | None:
        """Temporada de ese día (por defecto, hoy en Madrid), o None."""
        return self._uow.temporadas.en_curso(fecha_o_hoy(fecha))

    def modificar(self, temporada: Temporada, hoy: date | None = None, **cambios: Any) -> Temporada:
        """Corrige una temporada. Una vez empezada solo cambian el nombre y el fin (no antes de hoy).

        Args:
            temporada: Temporada registrada.
            hoy: Día actual. Por defecto, hoy en Madrid.
            **cambios: Campos de ``Temporada.CAMPOS_EDITABLES``.

        Returns:
            La temporada cambiada.

        Raises:
            TypeError: Si algún valor no es del tipo esperado.
            ValueError: Si algún valor no es válido.
            NoEncontrado: Si no está registrada o un reto pide una sección que no existe.
            ReglaIncumplida: Si ya empezó y se tocan sus reglas, ya terminó y se toca el fin, el
                fin queda antes de hoy o coincide en fechas con otra.
        """
        validar_tipo(temporada, Temporada, "La temporada")
        if temporada.id is None or self._uow.temporadas.obtener(temporada.id) is not temporada:
            raise NoEncontrado(f"La temporada «{temporada.nombre}» no está registrada")
        hoy = fecha_o_hoy(hoy)
        if temporada.inicio <= hoy:
            fijos = sorted(set(cambios) - EDITABLES_EMPEZADA)
            if fijos:
                raise ReglaIncumplida(f"La temporada ya ha empezado: no se puede cambiar {', '.join(fijos)}")
            if "fin" in cambios and (temporada.fin < hoy or cambios["fin"] < hoy):
                raise ReglaIncumplida("El fin no puede quedar antes de hoy ni cambiarse si ya terminó")
        if "rutas" in cambios and not isinstance(cambios["rutas"], (str, bytes)):
            cambios["rutas"] = tuple(cambios["rutas"])
            self._secciones_existen(r for r in cambios["rutas"] if isinstance(r, Ruta))
        inicio, fin = cambios.get("inicio", temporada.inicio), cambios.get("fin", temporada.fin)
        if isinstance(inicio, date) and isinstance(fin, date):
            self._sin_solapes(temporada, inicio, fin)
        with self._uow:
            temporada.editar(**cambios)
        return temporada

    def progreso(self, socio: Socio, fecha: date | None = None) -> Progreso | None:
        """Cómo va el socio en la ruta de la temporada vigente.

        Args:
            socio: Socio registrado.
            fecha: Día. Por defecto, hoy en Madrid.

        Returns:
            Su progreso, o None si no hay temporada ese día o ninguna ruta es para su edad.

        Raises:
            TypeError: Si el socio no es un Socio.
            NoEncontrado: Si no está registrado.
        """
        socio_registrado(self._uow, socio)
        temporada = self.en_curso(fecha)
        return None if temporada is None else progreso_de(self._uow, socio, temporada)

    def sellos_de(self, socio: Socio) -> tuple[Sello, ...]:
        """Sellos de temporada del socio, del más antiguo al más reciente.

        Args:
            socio: Socio registrado.

        Returns:
            Sus sellos.

        Raises:
            TypeError: Si el socio no es un Socio.
            NoEncontrado: Si no está registrado.
        """
        return self._uow.temporadas.sellos_de(socio_registrado(self._uow, socio).id_guardado)

    def sello_de(self, socio: Socio, temporada: Temporada) -> Sello | None:
        """Sello del socio en esa temporada (para el certificado), o None si no la completó."""
        return next((s for s in self.sellos_de(socio) if s.temporada is temporada), None)
