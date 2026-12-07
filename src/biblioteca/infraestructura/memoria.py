"""Almacén en memoria: cumple los contratos de aplicacion.puertos con diccionarios.

Sirve como almacén rápido en las pruebas de reglas (la demo usa la base de datos). Los datos duran lo que dura el proceso.

Deshacer devuelve cada repositorio a como estaba al abrir la transacción (altas, bajas y
colas). Los cambios dentro de los objetos (una multa cargada, un préstamo cerrado) no se
deshacen aquí: la Biblioteca los evita validando todo antes de modificar nada.
"""

from __future__ import annotations

from collections import Counter, deque
from copy import copy
from datetime import date, datetime
from types import TracebackType
from typing import Any, Mapping, Sequence, TypeVar

from ..aplicacion.puertos import CampoBusqueda, FiltroObras
from ..dominio.actividades import Actividad, Inscripcion, Valoracion
from ..dominio.auditoria import ApunteAuditoria, FiltroAuditoria
from ..dominio.cuentas import CodigoAcceso, Cuenta
from ..dominio.ejemplares import Ejemplar
from ..dominio.entidad import EntidadConId
from ..dominio.fidelidad import AjustesFidelidad, MovimientoPuntos
from ..dominio.identificadores import Documento
from ..dominio.notificaciones import (
    AjustesAvisos,
    EstadoAviso,
    Notificacion,
    PlantillaAviso,
    SuscripcionPush,
    TipoAviso,
)
from ..dominio.obras import Obra
from ..dominio.pagos import Pago
from ..dominio.prestamos import Prestamo
from ..dominio.privacidad import AjustesPrivacidad
from ..dominio.reservas import AjustesReservas, AvisoReserva
from ..dominio.secciones import Seccion
from ..dominio.socios import Socio, TipoSocio
from ..dominio.temporadas import Sello, Temporada
from ..dominio.utilidades import anios_cumplidos

T = TypeVar("T")


def _trozo(elementos: Sequence[T], desde: int, limite: int | None) -> tuple[T, ...]:
    """Página de una secuencia (lo mismo que OFFSET/LIMIT en SQL).

    Args:
        elementos: Secuencia completa, ya ordenada.
        desde: Cuántos saltar.
        limite: Cuántos devolver como mucho. None = todos.

    Returns:
        La página.
    """
    return tuple(elementos[desde : None if limite is None else desde + limite])


class _RepositorioEnMemoria:
    """Base común: foto y restauración del estado para deshacer una transacción."""

    def _foto(self) -> dict[str, Any]:
        """Copia el estado del repositorio.

        Returns:
            Copia superficial de cada atributo (los objetos guardados no se copian).
        """
        return {nombre: copy(valor) for nombre, valor in vars(self).items()}

    def _restaurar(self, foto: dict[str, Any]) -> None:
        """Vuelve al estado de una foto.

        Args:
            foto: Estado devuelto por `_foto`.
        """
        vars(self).update(foto)


class _ConIds(_RepositorioEnMemoria):
    """Repositorio que numera entidades: 1, 2, 3... como una clave autoincremental."""

    def __init__(self) -> None:
        self._ultimo_id = 0

    def _numerar(self, entidad: EntidadConId, nombre: str) -> int:
        """Asigna el siguiente id a una entidad nueva.

        Args:
            entidad: Obra o socio sin id.
            nombre: Cómo llamar a la entidad en el mensaje de error.

        Returns:
            El id asignado.

        Raises:
            ValueError: Si la entidad ya tenía id.
        """
        if entidad.id is not None:
            raise ValueError(f"{nombre} ya está guardado con el id {entidad.id}")
        entidad.asignar_id(self._ultimo_id + 1)
        self._ultimo_id += 1
        return self._ultimo_id

    def _restaurar(self, foto: dict[str, Any]) -> None:
        """Además de volver a la foto, quita el id a las altas deshechas (ver EntidadConId.quitar_id)."""
        for nombre, valor in vars(self).items():
            if isinstance(valor, dict):
                antes = {id(e) for e in foto[nombre].values()}
                for entidad in valor.values():
                    if id(entidad) not in antes:
                        entidad.quitar_id()
        super()._restaurar(foto)


class RepositorioObrasEnMemoria(_ConIds):
    """Obras del catálogo en un diccionario id -> obra."""

    def __init__(self) -> None:
        super().__init__()
        self._obras: dict[int, Obra] = {}

    def agregar(self, obra: Obra) -> None:
        """Ver RepositorioObras.agregar."""
        self._obras[self._numerar(obra, f"'{obra.titulo}'")] = obra

    def obtener(self, id_obra: int | None) -> Obra | None:
        """Ver RepositorioObras.obtener."""
        return self._obras.get(id_obra) if id_obra is not None else None

    def ya_catalogada(self, obra: Obra) -> Obra | None:
        """Ver RepositorioObras.ya_catalogada."""
        return next((o for o in self._obras.values() if o.clave_catalogo == obra.clave_catalogo), None)

    def todas(self, desde: int = 0, limite: int | None = None) -> tuple[Obra, ...]:
        """Ver RepositorioObras.todas."""
        return _trozo(list(self._obras.values()), desde, limite)

    def contar(self) -> int:
        """Ver RepositorioObras.contar."""
        return len(self._obras)

    def _cumplen(self, filtro: FiltroObras) -> list[Obra]:
        """Obras que cumplen el filtro, en el orden pedido."""
        texto = filtro.texto.casefold() if filtro.texto else None
        obras = [
            o
            for o in self._obras.values()
            if (texto is None or any(texto in t.casefold() for t in _textos(o, filtro.en)))
            and (filtro.tipo is None or o.tipo.lower() == filtro.tipo)
            and (not filtro.solo_disponibles or self.tiene_copia_libre(o))
        ]
        return obras[::-1] if filtro.recientes_primero else obras

    def tiene_copia_libre(self, obra: Obra) -> bool:  # Lo sustituye la unidad de trabajo, que ve las copias.
        """True si la obra tiene alguna copia que se pueda llevar ahora."""
        raise NotImplementedError

    def filtrar(self, filtro: FiltroObras, desde: int = 0, limite: int | None = None) -> tuple[Obra, ...]:
        """Ver RepositorioObras.filtrar."""
        return _trozo(self._cumplen(filtro), desde, limite)

    def materias(self) -> tuple[tuple[str, int], ...]:
        """Ver RepositorioObras.materias."""
        return tuple(sorted(Counter(m for o in self._obras.values() for m in o.materias).items()))

    def contar_filtradas(self, filtro: FiltroObras) -> int:
        """Ver RepositorioObras.contar_filtradas."""
        return len(self._cumplen(filtro))


def _textos(obra: Obra, en: CampoBusqueda) -> tuple[str, ...]:
    """Textos de la obra en los que se busca para cada campo.

    Args:
        obra: Obra.
        en: Campo de búsqueda.

    Returns:
        Los textos de ese campo.
    """
    if en is CampoBusqueda.TITULO:
        return (obra.titulo, obra.subtitulo or "")
    if en is CampoBusqueda.AUTOR:
        return tuple(c.nombre for c in obra.contribuciones)
    if en is CampoBusqueda.MATERIA:
        return tuple(obra.materias)
    return sum((_textos(obra, c) for c in (CampoBusqueda.TITULO, CampoBusqueda.AUTOR, CampoBusqueda.MATERIA)), ())


class RepositorioEjemplaresEnMemoria(_RepositorioEnMemoria):
    """Copias en un diccionario código de barras -> ejemplar."""

    def __init__(self) -> None:
        self._ejemplares: dict[str, Ejemplar] = {}

    def agregar(self, ejemplar: Ejemplar) -> None:
        """Ver RepositorioEjemplares.agregar."""
        self._ejemplares[ejemplar.codigo_barras] = ejemplar

    def obtener(self, codigo: str) -> Ejemplar | None:
        """Ver RepositorioEjemplares.obtener."""
        return self._ejemplares.get(codigo)

    def de_obra(self, id_obra: int) -> tuple[Ejemplar, ...]:
        """Ver RepositorioEjemplares.de_obra."""
        return tuple(
            sorted((e for e in self._ejemplares.values() if e.obra.id == id_obra), key=lambda e: e.codigo_barras)
        )

    def todos(self) -> tuple[Ejemplar, ...]:
        """Ver RepositorioEjemplares.todos."""
        return tuple(sorted(self._ejemplares.values(), key=lambda e: e.codigo_barras))

    def copias_por_seccion(self) -> dict[str, int]:
        """Ver RepositorioEjemplares.copias_por_seccion."""
        return dict(Counter(e.seccion.codigo for e in self._ejemplares.values() if not e.de_baja))


class RepositorioSeccionesEnMemoria(_RepositorioEnMemoria):
    """Secciones en un diccionario código -> sección."""

    def __init__(self) -> None:
        self._secciones: dict[str, Seccion] = {}

    def agregar(self, seccion: Seccion) -> None:
        """Ver RepositorioSecciones.agregar."""
        self._secciones[seccion.codigo] = seccion

    def obtener(self, codigo: str) -> Seccion | None:
        """Ver RepositorioSecciones.obtener."""
        return self._secciones.get(codigo)

    def todas(self) -> tuple[Seccion, ...]:
        """Ver RepositorioSecciones.todas."""
        return tuple(sorted(self._secciones.values(), key=lambda s: (s.orden, s.codigo)))


class RepositorioSociosEnMemoria(_ConIds):
    """Socios en un diccionario id -> socio."""

    def __init__(self) -> None:
        super().__init__()
        self._socios: dict[int, Socio] = {}

    def agregar(self, socio: Socio) -> None:
        """Ver RepositorioSocios.agregar."""
        self._socios[self._numerar(socio, socio.nombre_completo)] = socio

    def obtener(self, id_socio: int | None) -> Socio | None:
        """Ver RepositorioSocios.obtener."""
        return self._socios.get(id_socio) if id_socio is not None else None

    def por_documento(self, documento: Documento) -> Socio | None:
        """Ver RepositorioSocios.por_documento."""
        return next((s for s in self._socios.values() if s.documento is not None and s.documento == documento), None)

    def _identificados(self) -> list[Socio]:
        return [s for s in self._socios.values() if not s.anonimizado]

    def todos(self, desde: int = 0, limite: int | None = None) -> tuple[Socio, ...]:
        """Ver RepositorioSocios.todos."""
        return _trozo(self._identificados(), desde, limite)

    def contar(self) -> int:
        """Ver RepositorioSocios.contar."""
        return len(self._identificados())


class RepositorioPrestamosEnMemoria(_RepositorioEnMemoria):
    """Préstamos en una lista, con un índice de abiertos por código de barras.

    El índice se limpia al leerlo: un préstamo cerrado deja de contar como activo sin
    que nadie tenga que avisar al repositorio.
    """

    def __init__(self) -> None:
        self._todos: list[Prestamo] = []
        self._abiertos: dict[str, Prestamo] = {}

    def agregar(self, prestamo: Prestamo) -> None:
        """Ver RepositorioPrestamos.agregar."""
        self._todos.append(prestamo)
        self._abiertos[prestamo.ejemplar.codigo_barras] = prestamo

    def activo_de(self, codigo: str) -> Prestamo | None:
        """Ver RepositorioPrestamos.activo_de."""
        prestamo = self._abiertos.get(codigo)
        return prestamo if prestamo is not None and prestamo.activo else None

    def ultima_devolucion(self, codigo: str) -> date | None:
        """Ver RepositorioPrestamos.ultima_devolucion."""
        return max(
            (
                p.fecha_devolucion
                for p in self._todos
                if p.ejemplar.codigo_barras == codigo and p.fecha_devolucion is not None
            ),
            default=None,
        )

    def activos(self) -> tuple[Prestamo, ...]:
        """Ver RepositorioPrestamos.activos."""
        return tuple(p for p in self._abiertos.values() if p.activo)

    def activos_de(self, id_socio: int) -> tuple[Prestamo, ...]:
        """Ver RepositorioPrestamos.activos_de."""
        return tuple(p for p in self.activos() if p.socio.id == id_socio)

    def de_socio(self, id_socio: int) -> tuple[Prestamo, ...]:
        """Ver RepositorioPrestamos.de_socio."""
        return tuple(p for p in self._todos if p.socio.id == id_socio)

    def devueltos_desde(self, fecha: date) -> tuple[Prestamo, ...]:
        """Ver RepositorioPrestamos.devueltos_desde."""
        return tuple(
            sorted(
                (p for p in self._todos if p.fecha_devolucion is not None and p.fecha_devolucion >= fecha),
                key=lambda p: p.fecha_devolucion or fecha,  # Todos tienen fecha: ya se filtraron.
            )
        )

    def todos(self, desde: int = 0, limite: int | None = None) -> tuple[Prestamo, ...]:
        """Ver RepositorioPrestamos.todos."""
        return _trozo(self._todos, desde, limite)

    def contar(self) -> int:
        """Ver RepositorioPrestamos.contar."""
        return len(self._todos)


class RepositorioEsperasEnMemoria(_RepositorioEnMemoria):
    """Colas en un diccionario id de obra -> deque de socios."""

    def __init__(self) -> None:
        self._colas: dict[int, deque[Socio]] = {}

    def _foto(self) -> dict[str, Any]:
        """Copia también cada cola, que se modifica en el sitio."""
        return {"_colas": {obra: deque(cola) for obra, cola in self._colas.items()}}

    def en_cola(self, id_obra: int) -> tuple[Socio, ...]:
        """Ver RepositorioEsperas.en_cola."""
        return tuple(self._colas.get(id_obra, ()))

    def poner(self, id_obra: int, socio: Socio) -> int:
        """Ver RepositorioEsperas.poner."""
        cola = self._colas.setdefault(id_obra, deque())
        cola.append(socio)
        return len(cola)

    def quitar(self, id_obra: int, socio: Socio) -> None:
        """Ver RepositorioEsperas.quitar."""
        cola = self._colas[id_obra]
        cola.remove(socio)
        if not cola:
            del self._colas[id_obra]

    def sacar_primero(self, id_obra: int) -> Socio | None:
        """Ver RepositorioEsperas.sacar_primero."""
        cola = self._colas.get(id_obra)
        if not cola:
            return None
        socio = cola.popleft()
        if not cola:
            del self._colas[id_obra]
        return socio

    def obras_de(self, id_socio: int) -> tuple[int, ...]:
        """Ver RepositorioEsperas.obras_de."""
        return tuple(sorted(obra for obra, cola in self._colas.items() if any(s.id == id_socio for s in cola)))


class RepositorioAvisosEnMemoria(_RepositorioEnMemoria):
    """Avisos en un diccionario código de barras -> aviso."""

    def __init__(self) -> None:
        self._avisos: dict[str, AvisoReserva] = {}
        self._ajustes: AjustesReservas | None = None

    def ajustes(self) -> AjustesReservas:
        """Ver RepositorioAvisos.ajustes."""
        if self._ajustes is None:
            self._ajustes = AjustesReservas()
        return self._ajustes

    def agregar(self, aviso: AvisoReserva) -> None:
        """Ver RepositorioAvisos.agregar."""
        self._avisos[aviso.ejemplar.codigo_barras] = aviso

    def de_ejemplar(self, codigo: str) -> AvisoReserva | None:
        """Ver RepositorioAvisos.de_ejemplar."""
        return self._avisos.get(codigo)

    def quitar(self, codigo: str) -> None:
        """Ver RepositorioAvisos.quitar."""
        del self._avisos[codigo]

    def todos(self) -> tuple[AvisoReserva, ...]:
        """Ver RepositorioAvisos.todos."""
        return tuple(sorted(self._avisos.values(), key=_orden_aviso))

    def de_socio(self, id_socio: int) -> tuple[AvisoReserva, ...]:
        """Ver RepositorioAvisos.de_socio."""
        return tuple(sorted((a for a in self._avisos.values() if a.socio.id == id_socio), key=_orden_aviso))


def _orden_aviso(aviso: AvisoReserva) -> tuple:
    """Orden de los avisos: por fecha y, a igual fecha, por código de la copia."""
    return (aviso.fecha, aviso.ejemplar.codigo_barras)


class RepositorioPagosEnMemoria(_RepositorioEnMemoria):
    """Recibos en una lista."""

    def __init__(self) -> None:
        self._pagos: list[Pago] = []

    def agregar(self, pago: Pago) -> None:
        """Ver RepositorioPagos.agregar."""
        self._pagos.append(pago)

    def todos(self) -> tuple[Pago, ...]:
        """Ver RepositorioPagos.todos."""
        return tuple(self._pagos)

    def de_socio(self, id_socio: int) -> tuple[Pago, ...]:
        """Ver RepositorioPagos.de_socio."""
        return tuple(p for p in self._pagos if p.socio.id == id_socio)


class RepositorioFidelidadEnMemoria(_RepositorioEnMemoria):
    """Reglas del plan y apuntes de puntos en una lista."""

    def __init__(self) -> None:
        self._ajustes: AjustesFidelidad | None = None
        self._movimientos: list[MovimientoPuntos] = []

    def ajustes(self) -> AjustesFidelidad:
        """Ver RepositorioFidelidad.ajustes."""
        if self._ajustes is None:
            self._ajustes = AjustesFidelidad()
        return self._ajustes

    def agregar(self, movimiento: MovimientoPuntos) -> None:
        """Ver RepositorioFidelidad.agregar."""
        self._movimientos.append(movimiento)

    def de_socio(self, id_socio: int, desde: date | None = None) -> tuple[MovimientoPuntos, ...]:
        """Ver RepositorioFidelidad.de_socio."""
        return tuple(
            sorted(
                (m for m in self._movimientos if m.socio.id == id_socio and (desde is None or m.fecha >= desde)),
                key=lambda m: m.fecha,
            )
        )


class RepositorioActividadesEnMemoria(_ConIds):
    """Actividades e inscripciones en diccionarios por id; valoraciones por id de inscripción."""

    def __init__(self) -> None:
        super().__init__()
        self._actividades: dict[int, Actividad] = {}
        self._inscripciones: dict[int, Inscripcion] = {}
        self._ultima_inscripcion = 0
        self._valoraciones: list[Valoracion] = []  # Lista: no son entidades con id.

    def agregar(self, actividad: Actividad) -> None:
        """Ver RepositorioActividades.agregar."""
        self._actividades[self._numerar(actividad, "La actividad")] = actividad

    def obtener(self, id_actividad: int) -> Actividad | None:
        """Ver RepositorioActividades.obtener."""
        return self._actividades.get(id_actividad)

    def _entre(self, desde: datetime | None, hasta: datetime | None) -> list[Actividad]:
        return sorted(
            (
                a
                for a in self._actividades.values()
                if (desde is None or a.inicio >= desde) and (hasta is None or a.inicio < hasta)
            ),
            key=lambda a: (a.inicio, a.id),
        )

    def entre(
        self,
        desde: datetime | None = None,
        hasta: datetime | None = None,
        *,
        al_reves: bool = False,
        saltar: int = 0,
        limite: int | None = None,
    ) -> tuple[Actividad, ...]:
        """Ver RepositorioActividades.entre."""
        actividades = self._entre(desde, hasta)
        return _trozo(actividades[::-1] if al_reves else actividades, saltar, limite)

    def contar_entre(self, desde: datetime | None = None, hasta: datetime | None = None) -> int:
        """Ver RepositorioActividades.contar_entre."""
        return len(self._entre(desde, hasta))

    def canceladas_desde(self, instante: datetime) -> tuple[Actividad, ...]:
        """Ver RepositorioActividades.canceladas_desde."""
        return tuple(
            sorted(
                (a for a in self._actividades.values() if a.cancelada_el is not None and a.cancelada_el >= instante),
                key=lambda a: (a.cancelada_el, a.id),
            )
        )

    def categorias(self) -> tuple[str, ...]:
        """Ver RepositorioActividades.categorias."""
        return tuple(sorted({a.categoria for a in self._actividades.values()}, key=str.casefold))

    def agregar_inscripcion(self, inscripcion: Inscripcion) -> None:
        """Ver RepositorioActividades.agregar_inscripcion."""
        if inscripcion.id is not None:
            raise ValueError(f"La inscripción ya está guardada con el id {inscripcion.id}")
        self._ultima_inscripcion += 1
        inscripcion.asignar_id(self._ultima_inscripcion)
        self._inscripciones[self._ultima_inscripcion] = inscripcion

    def inscripcion(self, id_inscripcion: int) -> Inscripcion | None:
        """Ver RepositorioActividades.inscripcion."""
        return self._inscripciones.get(id_inscripcion)

    def inscripcion_de(self, id_actividad: int, id_socio: int) -> Inscripcion | None:
        """Ver RepositorioActividades.inscripcion_de."""
        return next(
            (i for i in self._inscripciones.values() if i.actividad.id == id_actividad and i.socio.id == id_socio), None
        )

    def inscripciones(self, id_actividad: int) -> tuple[Inscripcion, ...]:
        """Ver RepositorioActividades.inscripciones."""
        return tuple(
            sorted(
                (i for i in self._inscripciones.values() if i.actividad.id == id_actividad),
                key=lambda i: (i.creada, i.id),
            )
        )

    def inscripciones_de_socio(self, id_socio: int) -> tuple[Inscripcion, ...]:
        """Ver RepositorioActividades.inscripciones_de_socio."""
        return tuple(
            sorted(
                (i for i in self._inscripciones.values() if i.socio.id == id_socio),
                key=lambda i: (i.actividad.inicio, i.id),
            )
        )

    def con_plaza_desde(self, instante: datetime) -> tuple[Inscripcion, ...]:
        """Ver RepositorioActividades.con_plaza_desde."""
        return tuple(
            sorted(
                (i for i in self._inscripciones.values() if i.plaza_desde is not None and i.plaza_desde >= instante),
                key=lambda i: (i.plaza_desde, i.id),
            )
        )

    def agregar_valoracion(self, valoracion: Valoracion) -> None:
        """Ver RepositorioActividades.agregar_valoracion."""
        self._valoraciones.append(valoracion)

    def valoracion_de(self, id_inscripcion: int) -> Valoracion | None:
        """Ver RepositorioActividades.valoracion_de."""
        return next((v for v in self._valoraciones if v.inscripcion.id == id_inscripcion), None)

    def valoraciones(self, id_actividad: int | None = None) -> tuple[Valoracion, ...]:
        """Ver RepositorioActividades.valoraciones."""
        return tuple(v for v in self._valoraciones if id_actividad is None or v.actividad.id == id_actividad)


class RepositorioTemporadasEnMemoria(_ConIds):
    """Temporadas en un diccionario por id; sellos en una lista (no son entidades con id)."""

    def __init__(self) -> None:
        super().__init__()
        self._temporadas: dict[int, Temporada] = {}
        self._sellos: list[Sello] = []

    def agregar(self, temporada: Temporada) -> None:
        """Ver RepositorioTemporadas.agregar."""
        self._temporadas[self._numerar(temporada, "La temporada")] = temporada

    def obtener(self, id_temporada: int) -> Temporada | None:
        """Ver RepositorioTemporadas.obtener."""
        return self._temporadas.get(id_temporada)

    def todas(self) -> tuple[Temporada, ...]:
        """Ver RepositorioTemporadas.todas."""
        return tuple(sorted(self._temporadas.values(), key=lambda t: (t.inicio, t.id), reverse=True))

    def en_curso(self, fecha: date) -> Temporada | None:
        """Ver RepositorioTemporadas.en_curso."""
        return next((t for t in self.todas() if t.en_curso(fecha)), None)

    def agregar_sello(self, sello: Sello) -> None:
        """Ver RepositorioTemporadas.agregar_sello."""
        if any(s.socio is sello.socio and s.temporada is sello.temporada for s in self._sellos):
            raise ValueError("Ese sello ya estaba guardado")
        self._sellos.append(sello)

    def sellos_de(self, id_socio: int) -> tuple[Sello, ...]:
        """Ver RepositorioTemporadas.sellos_de."""
        return tuple(sorted((s for s in self._sellos if s.socio.id == id_socio), key=lambda s: s.fecha))


class RepositorioCuentasEnMemoria(_ConIds):
    """Cuentas en un diccionario id -> cuenta."""

    def __init__(self) -> None:
        super().__init__()
        self._cuentas: dict[int, Cuenta] = {}

    def agregar(self, cuenta: Cuenta) -> None:
        """Ver RepositorioCuentas.agregar."""
        self._cuentas[self._numerar(cuenta, f"La cuenta {cuenta.email}")] = cuenta

    def obtener(self, id_cuenta: int) -> Cuenta | None:
        """Ver RepositorioCuentas.obtener."""
        return self._cuentas.get(id_cuenta)

    def por_email(self, email: str) -> Cuenta | None:
        """Ver RepositorioCuentas.por_email."""
        return next((c for c in self._cuentas.values() if c.email == email), None)

    def de_socio(self, id_socio: int) -> Cuenta | None:
        """Ver RepositorioCuentas.de_socio."""
        return next((c for c in self._cuentas.values() if c.socio is not None and c.socio.id == id_socio), None)

    def del_personal(self) -> tuple[Cuenta, ...]:
        """Ver RepositorioCuentas.del_personal."""
        return tuple(c for c in self._cuentas.values() if c.es_personal)


class RepositorioCodigosAccesoEnMemoria(_ConIds):
    """Códigos de acceso en un diccionario id -> código."""

    def __init__(self) -> None:
        super().__init__()
        self._codigos: dict[int, CodigoAcceso] = {}

    def agregar(self, codigo: CodigoAcceso) -> None:
        """Ver RepositorioCodigosAcceso.agregar."""
        self._codigos[self._numerar(codigo, "El código de acceso")] = codigo

    def abiertos_de(self, id_socio: int) -> tuple[CodigoAcceso, ...]:
        """Ver RepositorioCodigosAcceso.abiertos_de."""
        return tuple(
            sorted(
                (c for c in self._codigos.values() if c.socio.id == id_socio and c.usado is None and not c.anulado),
                key=lambda c: c.id_guardado,
                reverse=True,
            )
        )


class RepositorioNotificacionesEnMemoria(_ConIds):
    """Registro de avisos en un diccionario id -> notificación."""

    def __init__(self) -> None:
        super().__init__()
        self._notificaciones: dict[int, Notificacion] = {}

    def agregar(self, notificacion: Notificacion) -> None:
        """Ver RepositorioNotificaciones.agregar."""
        if self.existe(notificacion.clave):
            raise ValueError(f"El aviso {notificacion.clave} ya está apuntado")
        self._notificaciones[self._numerar(notificacion, "La notificación")] = notificacion

    def existe(self, clave: str) -> bool:
        """Ver RepositorioNotificaciones.existe."""
        return any(n.clave == clave for n in self._notificaciones.values())

    def obtener(self, id_notificacion: int) -> Notificacion | None:
        """Ver RepositorioNotificaciones.obtener."""
        return self._notificaciones.get(id_notificacion)

    def pendientes(self, hasta: datetime, limite: int) -> tuple[Notificacion, ...]:
        """Ver RepositorioNotificaciones.pendientes."""
        listas = sorted(
            (n for n in self._notificaciones.values() if n.toca_enviar(hasta)), key=lambda n: (n.proximo_intento, n.id)
        )
        return tuple(listas[:limite])

    def _filtradas(
        self, estado: EstadoAviso | None, id_socio: int | None, creadas_desde: datetime | None = None
    ) -> list[Notificacion]:
        return [
            n
            for n in sorted(self._notificaciones.values(), key=lambda n: n.id_guardado, reverse=True)
            if (estado is None or n.estado is estado)
            and (id_socio is None or n.socio.id == id_socio)
            and (creadas_desde is None or n.creada >= creadas_desde)
        ]

    def listar(
        self, estado: EstadoAviso | None = None, id_socio: int | None = None, desde: int = 0, limite: int | None = None
    ) -> tuple[Notificacion, ...]:
        """Ver RepositorioNotificaciones.listar."""
        return _trozo(self._filtradas(estado, id_socio), desde, limite)

    def contar(
        self, estado: EstadoAviso | None = None, id_socio: int | None = None, creadas_desde: datetime | None = None
    ) -> int:
        """Ver RepositorioNotificaciones.contar."""
        return len(self._filtradas(estado, id_socio, creadas_desde))

    def borrar_anteriores(self, instante: datetime) -> int:
        """Ver RepositorioNotificaciones.borrar_anteriores."""
        viejas = [
            i for i, n in self._notificaciones.items() if n.creada < instante and n.estado is not EstadoAviso.PENDIENTE
        ]
        for i in viejas:
            del self._notificaciones[i]
        return len(viejas)


class RepositorioSuscripcionesPushEnMemoria(_ConIds):
    """Suscripciones push en un diccionario id -> suscripción."""

    def __init__(self) -> None:
        super().__init__()
        self._suscripciones: dict[int, SuscripcionPush] = {}

    def agregar(self, suscripcion: SuscripcionPush) -> None:
        """Ver RepositorioSuscripcionesPush.agregar."""
        if self.por_endpoint(suscripcion.endpoint) is not None:
            raise ValueError("Ese dispositivo ya está suscrito")
        self._suscripciones[self._numerar(suscripcion, "La suscripción")] = suscripcion

    def por_endpoint(self, endpoint: str) -> SuscripcionPush | None:
        """Ver RepositorioSuscripcionesPush.por_endpoint."""
        return next((s for s in self._suscripciones.values() if s.endpoint == endpoint), None)

    def de_socio(self, id_socio: int) -> tuple[SuscripcionPush, ...]:
        """Ver RepositorioSuscripcionesPush.de_socio."""
        return tuple(s for _, s in sorted(self._suscripciones.items()) if s.socio.id == id_socio)

    def quitar(self, suscripcion: SuscripcionPush) -> None:
        """Ver RepositorioSuscripcionesPush.quitar."""
        self._suscripciones.pop(suscripcion.id_guardado, None)


class RepositorioConfigAvisosEnMemoria(_RepositorioEnMemoria):
    """Ajustes y textos editados de los avisos."""

    def __init__(self) -> None:
        self._ajustes: AjustesAvisos | None = None
        self._plantillas: dict[TipoAviso, PlantillaAviso] = {}

    def ajustes(self) -> AjustesAvisos:
        """Ver RepositorioConfigAvisos.ajustes."""
        if self._ajustes is None:
            self._ajustes = AjustesAvisos()
        return self._ajustes

    def plantilla(self, tipo: TipoAviso) -> PlantillaAviso:
        """Ver RepositorioConfigAvisos.plantilla."""
        return self._plantillas.get(tipo) or PlantillaAviso.por_defecto(tipo)

    def personalizada(self, tipo: TipoAviso) -> bool:
        """Ver RepositorioConfigAvisos.personalizada."""
        return tipo in self._plantillas

    def guardar_plantilla(self, plantilla: PlantillaAviso) -> None:
        """Ver RepositorioConfigAvisos.guardar_plantilla."""
        self._plantillas[plantilla.tipo] = plantilla

    def restaurar_plantilla(self, tipo: TipoAviso) -> None:
        """Ver RepositorioConfigAvisos.restaurar_plantilla."""
        self._plantillas.pop(tipo, None)


class RepositorioPrivacidadEnMemoria(_RepositorioEnMemoria):
    """Ajustes de privacidad y operaciones sobre los demás repositorios en memoria.

    Args:
        uow: Unidad de trabajo dueña de los repositorios que se tocan.
    """

    def __init__(self, uow: UnidadDeTrabajoEnMemoria) -> None:
        self._ajustes: AjustesPrivacidad | None = None
        self._uow = uow

    def _foto(self) -> dict[str, Any]:
        """Solo los ajustes: la unidad de trabajo no es estado de este repositorio."""
        return {"_ajustes": self._ajustes}

    def ajustes(self) -> AjustesPrivacidad:
        """Ver RepositorioPrivacidad.ajustes."""
        if self._ajustes is None:
            self._ajustes = AjustesPrivacidad()
        return self._ajustes

    def _socios(self) -> list[Socio]:
        return list(self._uow.socios._socios.values())

    def lector_anonimo(self, tramo: TipoSocio) -> Socio | None:
        """Ver RepositorioPrivacidad.lector_anonimo."""
        return next((s for s in self._socios() if s.es_lector_anonimo and s.tipo() is tramo), None)

    def borrar_rastros(self, socio: Socio) -> None:
        """Ver RepositorioPrivacidad.borrar_rastros."""
        uow, mio = self._uow, (lambda o: o.socio is not None and o.socio.id == socio.id)
        uow.cuentas._cuentas = {i: c for i, c in uow.cuentas._cuentas.items() if not mio(c)}
        uow.codigos_acceso._codigos = {i: c for i, c in uow.codigos_acceso._codigos.items() if not mio(c)}
        uow.suscripciones_push._suscripciones = {
            i: s for i, s in uow.suscripciones_push._suscripciones.items() if not mio(s)
        }
        uow.notificaciones._notificaciones = {i: n for i, n in uow.notificaciones._notificaciones.items() if not mio(n)}
        uow.fidelidad._movimientos = [m for m in uow.fidelidad._movimientos if not mio(m)]
        uow.temporadas._sellos = [s for s in uow.temporadas._sellos if not mio(s)]
        uow.actividades._valoraciones = [
            Valoracion(v.inscripcion, v.estrellas, None, v.fecha) if mio(v) and v.comentario else v
            for v in uow.actividades._valoraciones
        ]

    def bajas_para_anonimizar(self, baja_hasta: date) -> tuple[Socio, ...]:
        """Ver RepositorioPrivacidad.bajas_para_anonimizar."""
        return tuple(
            s for s in self._socios() if not s.anonimizado and s.baja_el is not None and s.baja_el <= baja_hasta
        )

    def caducados_hasta(self, caducidad_hasta: date) -> tuple[Socio, ...]:
        """Ver RepositorioPrivacidad.caducados_hasta."""
        return tuple(s for s in self._socios() if s.baja_el is None and s.caducidad_carnet <= caducidad_hasta)

    def anonimizados_desde(self, fecha: date) -> tuple[Socio, ...]:
        """Ver RepositorioPrivacidad.anonimizados_desde."""
        return tuple(
            sorted(
                (
                    s
                    for s in self._socios()
                    if s.anonimizado_el is not None and not s.es_lector_anonimo and s.anonimizado_el >= fecha
                ),
                key=lambda s: (s.anonimizado_el, s.id),
                reverse=True,
            )
        )

    def desligar_historial(self, devueltos_antes: date, lectores: Mapping[TipoSocio, Socio]) -> int:
        """Ver RepositorioPrivacidad.desligar_historial."""
        movidos = []
        for prestamo in self._uow.prestamos._todos:
            socio = prestamo.socio
            if (
                prestamo.fecha_devolucion is not None
                and prestamo.fecha_devolucion < devueltos_antes
                and socio.fecha_nacimiento is not None  # Sin anonimizar.
            ):
                tramo = TipoSocio.para_edad(anios_cumplidos(socio.fecha_nacimiento, prestamo.fecha_salida))
                prestamo.desligar(lectores[tramo])
                movidos.append(prestamo)
        movidos_ids = {id(p) for p in movidos}
        fidelidad = self._uow.fidelidad
        fidelidad._movimientos = [m for m in fidelidad._movimientos if id(m.prestamo) not in movidos_ids]
        return len(movidos)

    def borrar_codigos(self, antes: datetime) -> int:
        """Ver RepositorioPrivacidad.borrar_codigos."""
        repo = self._uow.codigos_acceso
        viejos = [i for i, c in repo._codigos.items() if c.caduca < antes]
        for i in viejos:
            del repo._codigos[i]
        return len(viejos)


class RepositorioAuditoriaEnMemoria(_RepositorioEnMemoria):
    """Apuntes de auditoría en una lista, en orden de llegada."""

    def __init__(self) -> None:
        self._apuntes: list[ApunteAuditoria] = []

    def agregar(self, apunte: ApunteAuditoria) -> None:
        """Ver RepositorioAuditoria.agregar."""
        self._apuntes.append(apunte)

    def _filtrados(self, filtro: FiltroAuditoria) -> list[ApunteAuditoria]:
        """Los que cumplen el filtro, el más reciente primero."""
        return [
            a
            for a in reversed(self._apuntes)
            if (filtro.cuenta_id is None or a.cuenta_id == filtro.cuenta_id)
            and (filtro.ruta is None or filtro.ruta.casefold() in a.ruta.casefold())
            and (filtro.desde is None or a.instante >= filtro.desde)
            and (filtro.hasta is None or a.instante < filtro.hasta)
            and (not filtro.solo_hechos or a.hecho)
        ]

    def listar(self, filtro: FiltroAuditoria, desde: int = 0, limite: int | None = None) -> tuple[ApunteAuditoria, ...]:
        """Ver RepositorioAuditoria.listar."""
        return _trozo(self._filtrados(filtro), desde, limite)

    def contar(self, filtro: FiltroAuditoria) -> int:
        """Ver RepositorioAuditoria.contar."""
        return len(self._filtrados(filtro))

    def borrar_anteriores(self, instante: datetime) -> int:
        """Ver RepositorioAuditoria.borrar_anteriores."""
        antes = len(self._apuntes)
        self._apuntes = [a for a in self._apuntes if a.instante >= instante]
        return antes - len(self._apuntes)


class UnidadDeTrabajoEnMemoria:
    """Unidad de trabajo sobre los dieciocho repositorios en memoria.

    Al abrir la transacción más externa se hace una foto de cada repositorio; deshacer
    vuelve a ella y confirmar la descarta.
    """

    def __init__(self) -> None:
        self.obras = RepositorioObrasEnMemoria()
        self.secciones = RepositorioSeccionesEnMemoria()
        self.ejemplares = RepositorioEjemplaresEnMemoria()
        self.socios = RepositorioSociosEnMemoria()
        self.prestamos = RepositorioPrestamosEnMemoria()
        self.esperas = RepositorioEsperasEnMemoria()
        self.avisos = RepositorioAvisosEnMemoria()
        self.pagos = RepositorioPagosEnMemoria()
        self.fidelidad = RepositorioFidelidadEnMemoria()
        self.actividades = RepositorioActividadesEnMemoria()
        self.temporadas = RepositorioTemporadasEnMemoria()
        self.cuentas = RepositorioCuentasEnMemoria()
        self.codigos_acceso = RepositorioCodigosAccesoEnMemoria()
        self.notificaciones = RepositorioNotificacionesEnMemoria()
        self.suscripciones_push = RepositorioSuscripcionesPushEnMemoria()
        self.config_avisos = RepositorioConfigAvisosEnMemoria()
        self.privacidad = RepositorioPrivacidadEnMemoria(self)
        self.auditoria = RepositorioAuditoriaEnMemoria()
        self.obras.tiene_copia_libre = self._tiene_copia_libre  # type: ignore[method-assign]
        self._profundidad = 0
        self._fotos: dict[str, dict[str, Any]] | None = None

    def _tiene_copia_libre(self, obra: Obra) -> bool:
        """True si alguna copia de la obra es prestable y no está prestada ni apartada."""
        return any(
            e.prestable
            and self.prestamos.activo_de(e.codigo_barras) is None
            and self.avisos.de_ejemplar(e.codigo_barras) is None
            for e in self.ejemplares.de_obra(obra.id_guardado)
        )

    def _repositorios(self) -> dict[str, _RepositorioEnMemoria]:
        """Los repositorios por nombre."""
        return {n: r for n, r in vars(self).items() if isinstance(r, _RepositorioEnMemoria)}

    def __enter__(self) -> UnidadDeTrabajoEnMemoria:
        """Ver UnidadDeTrabajo.__enter__."""
        if self._profundidad == 0:
            self._fotos = {nombre: repo._foto() for nombre, repo in self._repositorios().items()}
        self._profundidad += 1
        return self

    def __exit__(
        self,
        tipo: type[BaseException] | None,
        error: BaseException | None,
        traza: TracebackType | None,
    ) -> None:
        """Ver UnidadDeTrabajo.__exit__."""
        self._profundidad -= 1
        if self._profundidad == 0:
            if error is None:
                self.confirmar()
            else:
                self.deshacer()

    def confirmar(self) -> None:
        """Ver UnidadDeTrabajo.confirmar."""
        self._fotos = None

    def deshacer(self) -> None:
        """Ver UnidadDeTrabajo.deshacer."""
        if self._fotos is not None:
            for nombre, repo in self._repositorios().items():
                repo._restaurar(self._fotos[nombre])
            self._fotos = None
