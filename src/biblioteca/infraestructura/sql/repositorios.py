"""Repositorios sobre base de datos: cumplen los contratos de aplicacion.puertos.

Cada repositorio traduce entre filas y objetos (ver traductores.py) y usa el mapa de
identidad de su unidad de trabajo, así una fila se carga una sola vez como objeto.
Antes de cada consulta se vuelcan los cambios pendientes, para que la base de datos
responda con lo que ya se ha hecho en la transacción (p. ej. un préstamo recién cerrado).
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime
from typing import TYPE_CHECKING, Any, Hashable, Mapping, TypeVar

from sqlalchemy import Select, delete, func, insert, or_, select, update

from ...aplicacion.puertos import CampoBusqueda, FiltroObras
from ...dominio.actividades import Actividad, Inscripcion, Valoracion
from ...dominio.auditoria import ApunteAuditoria, FiltroAuditoria
from ...dominio.cuentas import CodigoAcceso, Cuenta
from ...dominio.ejemplares import Ejemplar, EstadoFisico
from ...dominio.entidad import EntidadConId
from ...dominio.fidelidad import AjustesFidelidad, MovimientoPuntos
from ...dominio.identificadores import Documento
from ...dominio.notificaciones import (
    AjustesAvisos,
    EstadoAviso,
    Notificacion,
    PlantillaAviso,
    SuscripcionPush,
    TipoAviso,
)
from ...dominio.obras import Obra
from ...dominio.pagos import Pago
from ...dominio.prestamos import Prestamo
from ...dominio.privacidad import AjustesPrivacidad
from ...dominio.reservas import AjustesReservas, AvisoReserva
from ...dominio.secciones import Seccion
from ...dominio.socios import NOMBRE_LECTOR, Socio, TipoSocio
from ...dominio.temporadas import Sello, Temporada
from ...dominio.utilidades import anios_cumplidos
from . import tablas as t
from . import traductores as tr

if TYPE_CHECKING:
    from .unidad import UnidadDeTrabajoSql

E = TypeVar("E")


def _guardada(entidad: E | None) -> E:
    """Entidad que tiene que existir porque la señala una clave foránea o una consulta previa.

    Args:
        entidad: Lo que devolvió el repositorio.

    Returns:
        La entidad.

    Raises:
        LookupError: Si no existe: la base de datos no es coherente.
    """
    if entidad is None:
        raise LookupError("La base de datos señala una fila que no existe")
    return entidad


class _RepositorioSql:
    """Base común: acceso a la conexión, consultas con volcado previo y mapa de identidad."""

    TIPO = ""

    def __init__(self, uow: UnidadDeTrabajoSql) -> None:
        self._uow = uow

    def _ejecutar(self, sentencia: Any, filas: list[dict[str, Any]] | None = None) -> Any:
        """Ejecuta una sentencia en la conexión de la unidad de trabajo.

        Args:
            sentencia: Sentencia de SQLAlchemy.
            filas: Varias filas para un INSERT en lote. Opcional.

        Returns:
            El resultado.
        """
        return self._uow.conexion.execute(sentencia, filas) if filas else self._uow.conexion.execute(sentencia)

    def _claves(self, consulta: Select) -> list[Any]:
        """Vuelca los cambios pendientes y devuelve la primera columna de cada fila.

        Args:
            consulta: SELECT de una sola columna (la clave).

        Returns:
            Las claves, en el orden de la consulta.
        """
        self._uow.volcar()
        return list(self._ejecutar(consulta).scalars())

    def _pagina(self, consulta: Select, desde: int, limite: int | None) -> list[Any]:
        """Claves de una página de la consulta (OFFSET/LIMIT).

        Args:
            consulta: SELECT de una sola columna (la clave), ya ordenado.
            desde: Cuántas filas saltar.
            limite: Cuántas devolver como mucho. None = todas.

        Returns:
            Las claves de la página.
        """
        return self._claves(consulta.offset(desde).limit(limite) if desde or limite is not None else consulta)

    def _contar(self, consulta: Select) -> int:
        """Cuenta las filas de una consulta, sin cargarlas.

        Args:
            consulta: SELECT de una sola columna.

        Returns:
            Número de filas.
        """
        self._uow.volcar()
        return self._ejecutar(select(func.count()).select_from(consulta.subquery())).scalar_one()

    def _sin_id(self, entidad: EntidadConId, nombre: str) -> None:
        """Comprueba que una entidad aún no está guardada.

        Args:
            entidad: Obra o socio.
            nombre: Cómo llamarla en el mensaje.

        Raises:
            ValueError: Si ya tiene id.
        """
        if entidad.id is not None:
            raise ValueError(f"{nombre} ya está guardado con el id {entidad.id}")

    def _filas(self, objeto: Any) -> Any:
        """Cómo se guarda el objeto (para detectar cambios).

        Args:
            objeto: Objeto del dominio.

        Returns:
            Sus filas.
        """
        raise NotImplementedError

    def _actualizar(self, clave: Hashable, antes: Any, ahora: Any) -> None:
        """Escribe los cambios de un objeto.

        Args:
            clave: Clave del objeto.
            antes: Filas guardadas.
            ahora: Filas actuales.
        """
        raise NotImplementedError


def _contiene(columna: Any, texto: str) -> Any:
    """Condición "la columna contiene el texto", sin distinguir mayúsculas.

    Args:
        columna: Columna de texto.
        texto: Texto buscado (los comodines % y _ se escapan).

    Returns:
        La condición SQL.
    """
    return func.lower(columna).contains(texto.lower(), autoescape=True)


def _condicion_texto(texto: str, en: CampoBusqueda) -> Any:
    """Condición "la obra contiene el texto en ese campo" (TODO = en cualquiera).

    Args:
        texto: Texto buscado.
        en: Campo de búsqueda.

    Returns:
        La condición SQL.
    """
    if en is CampoBusqueda.TITULO:
        return or_(_contiene(t.obras.c.titulo, texto), _contiene(t.obras.c.subtitulo, texto))
    if en is CampoBusqueda.AUTOR:
        return t.obras.c.id.in_(select(t.contribuciones.c.obra_id).where(_contiene(t.contribuciones.c.nombre, texto)))
    if en is CampoBusqueda.MATERIA:
        return t.obras.c.id.in_(select(t.materias.c.obra_id).where(_contiene(t.materias.c.materia, texto)))
    return or_(
        *(_condicion_texto(texto, c) for c in (CampoBusqueda.TITULO, CampoBusqueda.AUTOR, CampoBusqueda.MATERIA))
    )


def _obras_con_copia_libre() -> Select:
    """SELECT de las obras con alguna copia que se pueda llevar ahora (misma regla que
    Biblioteca.situacion == DISPONIBLE): en catálogo, prestable, sin préstamo abierto ni aviso."""
    e = t.ejemplares
    prestadas = select(t.prestamos.c.codigo_barras).where(t.prestamos.c.fecha_devolucion.is_(None))
    apartadas = select(t.avisos.c.codigo_barras)
    return select(e.c.obra_id).where(
        e.c.de_baja.is_(False),
        e.c.solo_sala.is_(False),
        e.c.estado_fisico != EstadoFisico.DANADO.name,
        e.c.codigo_barras.not_in(prestadas),
        e.c.codigo_barras.not_in(apartadas),
    )


# ===================== Obras =====================
class RepositorioObrasSql(_RepositorioSql):
    """Obras en obras + libros/revistas/audiovisuales + contribuciones + materias."""

    TIPO = "obra"

    def agregar(self, obra: Obra) -> None:
        """Ver RepositorioObras.agregar."""
        self._sin_id(obra, f"'{obra.titulo}'")
        filas = tr.filas_obra(obra)
        comun = {k: v for k, v in filas["obras"].items() if k != "id"}
        obra.asignar_id(self._ejecutar(insert(t.obras).values(**comun)).inserted_primary_key[0])
        filas = tr.filas_obra(obra)
        self._insertar_detalle(filas)
        self._uow.registrar(self.TIPO, obra.id, obra, filas, nuevo=True)

    def _insertar_detalle(self, filas: dict[str, Any]) -> None:
        """Inserta la fila del tipo, las contribuciones y las materias.

        Args:
            filas: Filas de la obra (ver traductores.filas_obra).
        """
        tabla, detalle = filas["detalle"]
        self._ejecutar(insert(t.metadata.tables[tabla]).values(**detalle))
        for hija in ("contribuciones", "materias"):
            if filas[hija]:
                self._ejecutar(insert(t.metadata.tables[hija]), filas[hija])

    def obtener(self, id_obra: int | None) -> Obra | None:
        """Ver RepositorioObras.obtener."""
        if id_obra is None:
            return None
        obra = self._uow.buscar(self.TIPO, id_obra)
        if obra is not None:
            return obra
        comun = self._ejecutar(select(t.obras).where(t.obras.c.id == id_obra)).mappings().first()
        if comun is None:
            return None
        tabla = t.metadata.tables[{"libro": "libros", "revista": "revistas"}.get(comun["tipo"], "audiovisuales")]
        detalle = self._ejecutar(select(tabla).where(tabla.c.obra_id == id_obra)).mappings().one()
        contribuciones = list(
            self._ejecutar(
                select(t.contribuciones).where(t.contribuciones.c.obra_id == id_obra).order_by(t.contribuciones.c.orden)
            ).mappings()
        )
        materias = list(self._ejecutar(select(t.materias.c.materia).where(t.materias.c.obra_id == id_obra)).scalars())
        obra = tr.obra_desde(comun, detalle, contribuciones, materias)
        return self._uow.registrar(self.TIPO, id_obra, obra, tr.filas_obra(obra))

    def ya_catalogada(self, obra: Obra) -> Obra | None:
        """Ver RepositorioObras.ya_catalogada."""
        tabla, detalle = tr.filas_obra(obra)["detalle"]
        destino = t.metadata.tables[tabla]
        campos = {"libros": ("isbn",), "revistas": ("issn", "numero"), "audiovisuales": ("ean",)}[tabla]
        ids = self._claves(select(destino.c.obra_id).where(*(destino.c[c] == detalle[c] for c in campos)))
        return self.obtener(ids[0]) if ids else None

    def todas(self, desde: int = 0, limite: int | None = None) -> tuple[Obra, ...]:
        """Ver RepositorioObras.todas."""
        return tuple(
            _guardada(self.obtener(i)) for i in self._pagina(select(t.obras.c.id).order_by(t.obras.c.id), desde, limite)
        )

    def contar(self) -> int:
        """Ver RepositorioObras.contar."""
        return self._contar(select(t.obras.c.id))

    def filtrar(self, filtro: FiltroObras, desde: int = 0, limite: int | None = None) -> tuple[Obra, ...]:
        """Ver RepositorioObras.filtrar."""
        orden = t.obras.c.id.desc() if filtro.recientes_primero else t.obras.c.id
        ids = self._pagina(self._filtro(filtro).order_by(orden), desde, limite)
        return tuple(_guardada(self.obtener(i)) for i in ids)

    def materias(self) -> tuple[tuple[str, int], ...]:
        """Ver RepositorioObras.materias."""
        self._uow.volcar()
        consulta = (
            select(t.materias.c.materia, func.count()).group_by(t.materias.c.materia).order_by(t.materias.c.materia)
        )
        return tuple((materia, n) for materia, n in self._ejecutar(consulta))

    def contar_filtradas(self, filtro: FiltroObras) -> int:
        """Ver RepositorioObras.contar_filtradas."""
        return self._contar(self._filtro(filtro))

    def _filtro(self, filtro: FiltroObras) -> Select:
        """SELECT de los ids de las obras que cumplen el filtro, sin ordenar.

        Args:
            filtro: Criterios.

        Returns:
            La consulta.
        """
        self._uow.volcar()  # Préstamos y avisos pendientes de escribir cuentan para "disponible".
        condiciones = []
        if filtro.texto:
            condiciones.append(_condicion_texto(filtro.texto, filtro.en))
        if filtro.tipo:
            condiciones.append(t.obras.c.tipo == filtro.tipo)
        if filtro.solo_disponibles:
            condiciones.append(t.obras.c.id.in_(_obras_con_copia_libre()))
        return select(t.obras.c.id).where(*condiciones)

    def _filas(self, objeto: Obra) -> dict[str, Any]:
        """Ver _RepositorioSql._filas."""
        return tr.filas_obra(objeto)

    def _actualizar(self, clave: Hashable, antes: dict[str, Any], ahora: dict[str, Any]) -> None:
        """Actualiza la fila común y la del tipo; rehace contribuciones y materias si cambiaron."""
        self._ejecutar(update(t.obras).where(t.obras.c.id == clave).values(**ahora["obras"]))
        tabla, detalle = ahora["detalle"]
        destino = t.metadata.tables[tabla]
        self._ejecutar(update(destino).where(destino.c.obra_id == clave).values(**detalle))
        for hija in ("contribuciones", "materias"):
            if antes[hija] != ahora[hija]:
                tabla_hija = t.metadata.tables[hija]
                self._ejecutar(delete(tabla_hija).where(tabla_hija.c.obra_id == clave))
                if ahora[hija]:
                    self._ejecutar(insert(tabla_hija), ahora[hija])


# ===================== Ejemplares =====================
class RepositorioEjemplaresSql(_RepositorioSql):
    """Copias en la tabla ejemplares."""

    TIPO = "ejemplar"

    def agregar(self, ejemplar: Ejemplar) -> None:
        """Ver RepositorioEjemplares.agregar."""
        fila = tr.fila_ejemplar(ejemplar)
        self._ejecutar(insert(t.ejemplares).values(**fila))
        self._uow.registrar(self.TIPO, ejemplar.codigo_barras, ejemplar, fila, nuevo=True)

    def obtener(self, codigo: str) -> Ejemplar | None:
        """Ver RepositorioEjemplares.obtener."""
        ejemplar = self._uow.buscar(self.TIPO, codigo)
        if ejemplar is not None:
            return ejemplar
        fila = self._ejecutar(select(t.ejemplares).where(t.ejemplares.c.codigo_barras == codigo)).mappings().first()
        if fila is None:
            return None
        ejemplar = tr.ejemplar_desde(
            fila,
            _guardada(self._uow.obras.obtener(fila["obra_id"])),
            _guardada(self._uow.secciones.obtener(fila["seccion_codigo"])),
        )
        return self._uow.registrar(self.TIPO, codigo, ejemplar, tr.fila_ejemplar(ejemplar))

    def de_obra(self, id_obra: int) -> tuple[Ejemplar, ...]:
        """Ver RepositorioEjemplares.de_obra."""
        codigos = self._claves(
            select(t.ejemplares.c.codigo_barras)
            .where(t.ejemplares.c.obra_id == id_obra)
            .order_by(t.ejemplares.c.codigo_barras)
        )
        return tuple(_guardada(self.obtener(c)) for c in codigos)

    def todos(self) -> tuple[Ejemplar, ...]:
        """Ver RepositorioEjemplares.todos."""
        codigos = self._claves(select(t.ejemplares.c.codigo_barras).order_by(t.ejemplares.c.codigo_barras))
        return tuple(_guardada(self.obtener(c)) for c in codigos)

    def copias_por_seccion(self) -> dict[str, int]:
        """Ver RepositorioEjemplares.copias_por_seccion."""
        self._uow.volcar()
        e = t.ejemplares.c
        consulta = select(e.seccion_codigo, func.count()).where(e.de_baja.is_(False)).group_by(e.seccion_codigo)
        return {codigo: total for codigo, total in self._ejecutar(consulta)}

    def _filas(self, objeto: Ejemplar) -> dict[str, Any]:
        """Ver _RepositorioSql._filas."""
        return tr.fila_ejemplar(objeto)

    def _actualizar(self, clave: Hashable, antes: dict[str, Any], ahora: dict[str, Any]) -> None:
        """Ver _RepositorioSql._actualizar."""
        self._ejecutar(update(t.ejemplares).where(t.ejemplares.c.codigo_barras == clave).values(**ahora))


# ===================== Secciones =====================
class RepositorioSeccionesSql(_RepositorioSql):
    """Secciones en la tabla secciones."""

    TIPO = "seccion"

    def agregar(self, seccion: Seccion) -> None:
        """Ver RepositorioSecciones.agregar."""
        fila = tr.fila_seccion(seccion)
        self._ejecutar(insert(t.secciones).values(**fila))
        self._uow.registrar(self.TIPO, seccion.codigo, seccion, fila, nuevo=True)

    def obtener(self, codigo: str) -> Seccion | None:
        """Ver RepositorioSecciones.obtener."""
        seccion = self._uow.buscar(self.TIPO, codigo)
        if seccion is not None:
            return seccion
        fila = self._ejecutar(select(t.secciones).where(t.secciones.c.codigo == codigo)).mappings().first()
        if fila is None:
            return None
        seccion = tr.seccion_desde(fila)
        return self._uow.registrar(self.TIPO, codigo, seccion, tr.fila_seccion(seccion))

    def todas(self) -> tuple[Seccion, ...]:
        """Ver RepositorioSecciones.todas."""
        codigos = self._claves(select(t.secciones.c.codigo).order_by(t.secciones.c.orden, t.secciones.c.codigo))
        return tuple(_guardada(self.obtener(c)) for c in codigos)

    def _filas(self, objeto: Seccion) -> dict[str, Any]:
        """Ver _RepositorioSql._filas."""
        return tr.fila_seccion(objeto)

    def _actualizar(self, clave: Hashable, antes: dict[str, Any], ahora: dict[str, Any]) -> None:
        """Ver _RepositorioSql._actualizar."""
        self._ejecutar(update(t.secciones).where(t.secciones.c.codigo == clave).values(**ahora))


# ===================== Socios =====================
class RepositorioSociosSql(_RepositorioSql):
    """Socios en la tabla socios (el contacto va en sus columnas)."""

    TIPO = "socio"

    def agregar(self, socio: Socio) -> None:
        """Ver RepositorioSocios.agregar."""
        self._sin_id(socio, socio.nombre_completo)
        fila = {k: v for k, v in tr.fila_socio(socio).items() if k != "id"}
        socio.asignar_id(self._ejecutar(insert(t.socios).values(**fila)).inserted_primary_key[0])
        self._uow.registrar(self.TIPO, socio.id, socio, tr.fila_socio(socio), nuevo=True)

    def obtener(self, id_socio: int | None) -> Socio | None:
        """Ver RepositorioSocios.obtener."""
        if id_socio is None:
            return None
        socio = self._uow.buscar(self.TIPO, id_socio)
        if socio is not None:
            return socio
        fila = self._ejecutar(select(t.socios).where(t.socios.c.id == id_socio)).mappings().first()
        if fila is None:
            return None
        socio = tr.socio_desde(fila)
        return self._uow.registrar(self.TIPO, id_socio, socio, tr.fila_socio(socio))

    def por_documento(self, documento: Documento) -> Socio | None:
        """Ver RepositorioSocios.por_documento."""
        ids = self._claves(select(t.socios.c.id).where(t.socios.c.documento == documento.valor))
        return self.obtener(ids[0]) if ids else None

    _IDENTIFICADOS = select(t.socios.c.id).where(t.socios.c.anonimizado_el.is_(None))

    def todos(self, desde: int = 0, limite: int | None = None) -> tuple[Socio, ...]:
        """Ver RepositorioSocios.todos."""
        return tuple(
            _guardada(self.obtener(i)) for i in self._pagina(self._IDENTIFICADOS.order_by(t.socios.c.id), desde, limite)
        )

    def contar(self) -> int:
        """Ver RepositorioSocios.contar."""
        return self._contar(self._IDENTIFICADOS)

    def _filas(self, objeto: Socio) -> dict[str, Any]:
        """Ver _RepositorioSql._filas."""
        return tr.fila_socio(objeto)

    def _actualizar(self, clave: Hashable, antes: dict[str, Any], ahora: dict[str, Any]) -> None:
        """Ver _RepositorioSql._actualizar."""
        self._ejecutar(update(t.socios).where(t.socios.c.id == clave).values(**ahora))


# ===================== Préstamos =====================
class RepositorioPrestamosSql(_RepositorioSql):
    """Préstamos en la tabla prestamos. "Abierto" = sin fecha de devolución."""

    TIPO = "prestamo"

    def agregar(self, prestamo: Prestamo) -> None:
        """Ver RepositorioPrestamos.agregar."""
        self._uow.volcar()  # Un cierre pendiente debe llegar antes: una copia, un préstamo abierto.
        fila = tr.fila_prestamo(prestamo)
        id_bd = self._ejecutar(insert(t.prestamos).values(**fila)).inserted_primary_key[0]
        self._uow.registrar(self.TIPO, id_bd, prestamo, fila, nuevo=True)

    def _cargar(self, id_bd: int) -> Prestamo:
        """Devuelve el préstamo de una fila, cargándolo si hace falta.

        Args:
            id_bd: Id de la fila.

        Returns:
            El préstamo.
        """
        prestamo = self._uow.buscar(self.TIPO, id_bd)
        if prestamo is not None:
            return prestamo
        fila = self._ejecutar(select(t.prestamos).where(t.prestamos.c.id == id_bd)).mappings().one()
        prestamo = tr.prestamo_desde(
            fila,
            _guardada(self._uow.ejemplares.obtener(fila["codigo_barras"])),
            _guardada(self._uow.socios.obtener(fila["socio_id"])),
        )
        return self._uow.registrar(self.TIPO, id_bd, prestamo, tr.fila_prestamo(prestamo))

    def _abiertos(self, *condiciones: Any) -> tuple[Prestamo, ...]:
        """Préstamos abiertos que cumplen las condiciones, en orden de alta.

        Args:
            *condiciones: Condiciones SQL extra.

        Returns:
            Los préstamos.
        """
        ids = self._claves(
            select(t.prestamos.c.id)
            .where(t.prestamos.c.fecha_devolucion.is_(None), *condiciones)
            .order_by(t.prestamos.c.id)
        )
        return tuple(self._cargar(i) for i in ids)

    def activo_de(self, codigo: str) -> Prestamo | None:
        """Ver RepositorioPrestamos.activo_de."""
        abiertos = self._abiertos(t.prestamos.c.codigo_barras == codigo)
        return abiertos[0] if abiertos else None

    def ultima_devolucion(self, codigo: str) -> date | None:
        """Ver RepositorioPrestamos.ultima_devolucion."""
        c = t.prestamos.c
        return self._ejecutar(select(func.max(c.fecha_devolucion)).where(c.codigo_barras == codigo)).scalar()

    def activos(self) -> tuple[Prestamo, ...]:
        """Ver RepositorioPrestamos.activos."""
        return self._abiertos()

    def activos_de(self, id_socio: int) -> tuple[Prestamo, ...]:
        """Ver RepositorioPrestamos.activos_de."""
        return self._abiertos(t.prestamos.c.socio_id == id_socio)

    def de_socio(self, id_socio: int) -> tuple[Prestamo, ...]:
        """Ver RepositorioPrestamos.de_socio."""
        ids = self._claves(
            select(t.prestamos.c.id).where(t.prestamos.c.socio_id == id_socio).order_by(t.prestamos.c.id)
        )
        return tuple(self._cargar(i) for i in ids)

    def devueltos_desde(self, fecha: date) -> tuple[Prestamo, ...]:
        """Ver RepositorioPrestamos.devueltos_desde."""
        c = t.prestamos.c
        ids = self._claves(select(c.id).where(c.fecha_devolucion >= fecha).order_by(c.fecha_devolucion, c.id))
        return tuple(self._cargar(i) for i in ids)

    def todos(self, desde: int = 0, limite: int | None = None) -> tuple[Prestamo, ...]:
        """Ver RepositorioPrestamos.todos."""
        return tuple(
            self._cargar(i) for i in self._pagina(select(t.prestamos.c.id).order_by(t.prestamos.c.id), desde, limite)
        )

    def contar(self) -> int:
        """Ver RepositorioPrestamos.contar."""
        return self._contar(select(t.prestamos.c.id))

    def _filas(self, objeto: Prestamo) -> dict[str, Any]:
        """Ver _RepositorioSql._filas."""
        return tr.fila_prestamo(objeto)

    def _actualizar(self, clave: Hashable, antes: dict[str, Any], ahora: dict[str, Any]) -> None:
        """Ver _RepositorioSql._actualizar."""
        self._ejecutar(update(t.prestamos).where(t.prestamos.c.id == clave).values(**ahora))


# ===================== Listas de espera =====================
class RepositorioEsperasSql(_RepositorioSql):
    """Colas en la tabla esperas: una fila por socio en cola; el id da el orden."""

    def en_cola(self, id_obra: int) -> tuple[Socio, ...]:
        """Ver RepositorioEsperas.en_cola."""
        ids = self._claves(select(t.esperas.c.socio_id).where(t.esperas.c.obra_id == id_obra).order_by(t.esperas.c.id))
        return tuple(_guardada(self._uow.socios.obtener(i)) for i in ids)

    def poner(self, id_obra: int, socio: Socio) -> int:
        """Ver RepositorioEsperas.poner."""
        self._ejecutar(insert(t.esperas).values(obra_id=id_obra, socio_id=socio.id))
        return len(self.en_cola(id_obra))

    def quitar(self, id_obra: int, socio: Socio) -> None:
        """Ver RepositorioEsperas.quitar."""
        self._ejecutar(delete(t.esperas).where(t.esperas.c.obra_id == id_obra, t.esperas.c.socio_id == socio.id))

    def sacar_primero(self, id_obra: int) -> Socio | None:
        """Ver RepositorioEsperas.sacar_primero."""
        cola = self.en_cola(id_obra)
        if not cola:
            return None
        self.quitar(id_obra, cola[0])
        return cola[0]

    def obras_de(self, id_socio: int) -> tuple[int, ...]:
        """Ver RepositorioEsperas.obras_de."""
        return tuple(
            self._claves(
                select(t.esperas.c.obra_id).where(t.esperas.c.socio_id == id_socio).order_by(t.esperas.c.obra_id)
            )
        )


# ===================== Avisos =====================
class RepositorioAvisosSql(_RepositorioSql):
    """Avisos en la tabla avisos (la clave es la copia apartada) y sus plazos en ajustes_reservas."""

    TIPO = "aviso"
    _AJUSTES = "ajustes_reservas"  # Clave de los plazos en el mapa de identidad (no choca con códigos de barras).

    def ajustes(self) -> AjustesReservas:
        """Ver RepositorioAvisos.ajustes."""
        ajustes = self._uow.buscar(self.TIPO, self._AJUSTES)
        if ajustes is not None:
            return ajustes
        fila = self._ejecutar(select(t.ajustes_reservas).where(t.ajustes_reservas.c.id == 1)).mappings().first()
        if fila is None:
            # Primera vez: los de fábrica; la foto vacía hace que se inserten al confirmar.
            return self._uow.registrar(self.TIPO, self._AJUSTES, AjustesReservas(), {}, nuevo=True)
        ajustes = tr.ajustes_reservas_desde(fila)
        return self._uow.registrar(self.TIPO, self._AJUSTES, ajustes, tr.fila_ajustes_reservas(ajustes))

    def agregar(self, aviso: AvisoReserva) -> None:
        """Ver RepositorioAvisos.agregar."""
        self._ejecutar(insert(t.avisos).values(**tr.fila_aviso(aviso)))
        self._uow.registrar(self.TIPO, aviso.ejemplar.codigo_barras, aviso, nuevo=True)

    def de_ejemplar(self, codigo: str) -> AvisoReserva | None:
        """Ver RepositorioAvisos.de_ejemplar."""
        codigos = self._claves(select(t.avisos.c.codigo_barras).where(t.avisos.c.codigo_barras == codigo))
        return self._cargar(codigos[0]) if codigos else None

    def _cargar(self, codigo: str) -> AvisoReserva:
        """Devuelve el aviso de una copia, cargándolo si hace falta.

        Args:
            codigo: Código de barras de la copia apartada.

        Returns:
            El aviso.
        """
        aviso = self._uow.buscar(self.TIPO, codigo)
        if aviso is not None:
            return aviso
        fila = self._ejecutar(select(t.avisos).where(t.avisos.c.codigo_barras == codigo)).mappings().one()
        aviso = tr.aviso_desde(
            fila, _guardada(self._uow.ejemplares.obtener(codigo)), _guardada(self._uow.socios.obtener(fila["socio_id"]))
        )
        return self._uow.registrar(self.TIPO, codigo, aviso)

    def quitar(self, codigo: str) -> None:
        """Ver RepositorioAvisos.quitar."""
        self._ejecutar(delete(t.avisos).where(t.avisos.c.codigo_barras == codigo))
        self._uow.olvidar(self.TIPO, codigo)

    def _ordenados(self, *condiciones: Any) -> tuple[AvisoReserva, ...]:
        """Avisos que cumplen las condiciones, por fecha y código.

        Args:
            *condiciones: Condiciones SQL.

        Returns:
            Los avisos.
        """
        codigos = self._claves(
            select(t.avisos.c.codigo_barras).where(*condiciones).order_by(t.avisos.c.fecha, t.avisos.c.codigo_barras)
        )
        return tuple(self._cargar(c) for c in codigos)

    def todos(self) -> tuple[AvisoReserva, ...]:
        """Ver RepositorioAvisos.todos."""
        return self._ordenados()

    def de_socio(self, id_socio: int) -> tuple[AvisoReserva, ...]:
        """Ver RepositorioAvisos.de_socio."""
        return self._ordenados(t.avisos.c.socio_id == id_socio)

    def _filas(self, objeto: AjustesReservas) -> dict[str, Any]:
        """Ver _RepositorioSql._filas. Solo los plazos cambian: los avisos se sustituyen enteros."""
        return tr.fila_ajustes_reservas(objeto)

    def _actualizar(self, clave: Hashable, antes: dict[str, Any], ahora: dict[str, Any]) -> None:
        """Ver _RepositorioSql._actualizar."""
        if antes:
            self._ejecutar(update(t.ajustes_reservas).where(t.ajustes_reservas.c.id == 1).values(**ahora))
        else:
            self._ejecutar(insert(t.ajustes_reservas).values(**ahora))


# ===================== Pagos =====================
class RepositorioPagosSql(_RepositorioSql):
    """Recibos en la tabla pagos. Solo se insertan."""

    TIPO = "pago"

    def agregar(self, pago: Pago) -> None:
        """Ver RepositorioPagos.agregar."""
        id_bd = self._ejecutar(insert(t.pagos).values(**tr.fila_pago(pago))).inserted_primary_key[0]
        self._uow.registrar(self.TIPO, id_bd, pago, nuevo=True)

    def _cargar(self, id_bd: int) -> Pago:
        """Devuelve el recibo de una fila, cargándolo si hace falta.

        Args:
            id_bd: Id de la fila.

        Returns:
            El recibo.
        """
        pago = self._uow.buscar(self.TIPO, id_bd)
        if pago is not None:
            return pago
        fila = self._ejecutar(select(t.pagos).where(t.pagos.c.id == id_bd)).mappings().one()
        return self._uow.registrar(
            self.TIPO, id_bd, tr.pago_desde(fila, _guardada(self._uow.socios.obtener(fila["socio_id"])))
        )

    def todos(self) -> tuple[Pago, ...]:
        """Ver RepositorioPagos.todos."""
        return tuple(self._cargar(i) for i in self._claves(select(t.pagos.c.id).order_by(t.pagos.c.id)))

    def de_socio(self, id_socio: int) -> tuple[Pago, ...]:
        """Ver RepositorioPagos.de_socio."""
        ids = self._claves(select(t.pagos.c.id).where(t.pagos.c.socio_id == id_socio).order_by(t.pagos.c.id))
        return tuple(self._cargar(i) for i in ids)


# ===================== Plan de fidelidad =====================
class RepositorioFidelidadSql(_RepositorioSql):
    """Reglas en ajustes_fidelidad + niveles_fidelidad; apuntes en movimientos_puntos (solo se insertan)."""

    TIPO = "fidelidad"
    _AJUSTES = "ajustes"  # Clave de las reglas en el mapa de identidad (los apuntes usan su id numérico).

    def ajustes(self) -> AjustesFidelidad:
        """Ver RepositorioFidelidad.ajustes."""
        ajustes = self._uow.buscar(self.TIPO, self._AJUSTES)
        if ajustes is not None:
            return ajustes
        fila = self._ejecutar(select(t.ajustes_fidelidad).where(t.ajustes_fidelidad.c.id == 1)).mappings().first()
        if fila is None:
            # Primera vez: las de fábrica; la foto vacía hace que se inserten al confirmar.
            return self._uow.registrar(self.TIPO, self._AJUSTES, AjustesFidelidad(), {}, nuevo=True)
        niveles = self._ejecutar(select(t.niveles_fidelidad).order_by(t.niveles_fidelidad.c.desde)).mappings().all()
        ajustes = tr.ajustes_fidelidad_desde(fila, list(niveles))
        return self._uow.registrar(self.TIPO, self._AJUSTES, ajustes, tr.filas_ajustes_fidelidad(ajustes))

    def agregar(self, movimiento: MovimientoPuntos) -> None:
        """Ver RepositorioFidelidad.agregar."""
        id_prestamo = None
        if movimiento.prestamo is not None:
            id_prestamo = self._uow.clave_de(self._uow.prestamos.TIPO, movimiento.prestamo)
            if id_prestamo is None:
                raise ValueError("El préstamo de los puntos no está guardado")
        fila = tr.fila_movimiento(movimiento, id_prestamo)
        id_bd = self._ejecutar(insert(t.movimientos_puntos).values(**fila)).inserted_primary_key[0]
        self._uow.registrar(self.TIPO, id_bd, movimiento, nuevo=True)

    def _cargar(self, fila: Any) -> MovimientoPuntos:
        """Devuelve el apunte de una fila, cargándolo si hace falta.

        Args:
            fila: Fila de movimientos_puntos.

        Returns:
            El apunte.
        """
        movimiento = self._uow.buscar(self.TIPO, fila["id"])
        if movimiento is not None:
            return movimiento
        prestamo = None if fila["prestamo_id"] is None else self._uow.prestamos._cargar(fila["prestamo_id"])
        inscripcion = (
            None if fila["inscripcion_id"] is None else self._uow.actividades.inscripcion(fila["inscripcion_id"])
        )
        temporada = None if fila["temporada_id"] is None else self._uow.temporadas.obtener(fila["temporada_id"])
        movimiento = tr.movimiento_desde(
            fila, _guardada(self._uow.socios.obtener(fila["socio_id"])), prestamo, inscripcion, temporada
        )
        return self._uow.registrar(self.TIPO, fila["id"], movimiento)

    def de_socio(self, id_socio: int, desde: date | None = None) -> tuple[MovimientoPuntos, ...]:
        """Ver RepositorioFidelidad.de_socio."""
        c = t.movimientos_puntos.c
        consulta = select(t.movimientos_puntos).where(c.socio_id == id_socio).order_by(c.fecha, c.id)
        if desde is not None:
            consulta = consulta.where(c.fecha >= desde)
        self._uow.volcar()
        return tuple(self._cargar(f) for f in self._ejecutar(consulta).mappings().all())

    def _filas(self, objeto: AjustesFidelidad) -> dict[str, Any]:
        """Ver _RepositorioSql._filas. Solo las reglas cambian: los apuntes son inmutables."""
        return tr.filas_ajustes_fidelidad(objeto)

    def _actualizar(self, clave: Hashable, antes: dict[str, Any], ahora: dict[str, Any]) -> None:
        """Ver _RepositorioSql._actualizar. Los niveles se reescriben enteros si cambian."""
        if not antes:
            self._ejecutar(insert(t.ajustes_fidelidad).values(**ahora["ajustes"]))
        elif antes["ajustes"] != ahora["ajustes"]:
            self._ejecutar(update(t.ajustes_fidelidad).where(t.ajustes_fidelidad.c.id == 1).values(**ahora["ajustes"]))
        if antes.get("niveles") != ahora["niveles"]:
            self._ejecutar(delete(t.niveles_fidelidad))
            self._ejecutar(insert(t.niveles_fidelidad), ahora["niveles"])


# ===================== Actividades =====================
class RepositorioActividadesSql(_RepositorioSql):
    """Actividades, inscripciones y valoraciones. Claves en el mapa: ("a", id), ("i", id) y ("v", id de inscripción)."""

    TIPO = "actividad"

    # --- actividades ---
    def agregar(self, actividad: Actividad) -> None:
        """Ver RepositorioActividades.agregar."""
        self._sin_id(actividad, "La actividad")
        fila = tr.fila_actividad(actividad)
        actividad.asignar_id(self._ejecutar(insert(t.actividades).values(**fila)).inserted_primary_key[0])
        self._uow.registrar(self.TIPO, ("a", actividad.id), actividad, fila, nuevo=True)

    def obtener(self, id_actividad: int) -> Actividad | None:
        """Ver RepositorioActividades.obtener."""
        actividad = self._uow.buscar(self.TIPO, ("a", id_actividad))
        if actividad is not None:
            return actividad
        fila = self._ejecutar(select(t.actividades).where(t.actividades.c.id == id_actividad)).mappings().first()
        if fila is None:
            return None
        actividad = tr.actividad_desde(fila)
        return self._uow.registrar(self.TIPO, ("a", actividad.id), actividad, tr.fila_actividad(actividad))

    @staticmethod
    def _intervalo(consulta: Select, desde: datetime | None, hasta: datetime | None) -> Select:
        c = t.actividades.c
        if desde is not None:
            consulta = consulta.where(c.inicio >= desde)
        if hasta is not None:
            consulta = consulta.where(c.inicio < hasta)
        return consulta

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
        c = t.actividades.c
        orden = (c.inicio.desc(), c.id.desc()) if al_reves else (c.inicio, c.id)
        ids = self._pagina(self._intervalo(select(c.id), desde, hasta).order_by(*orden), saltar, limite)
        return tuple(_guardada(self.obtener(i)) for i in ids)

    def contar_entre(self, desde: datetime | None = None, hasta: datetime | None = None) -> int:
        """Ver RepositorioActividades.contar_entre."""
        return self._contar(self._intervalo(select(t.actividades.c.id), desde, hasta))

    def canceladas_desde(self, instante: datetime) -> tuple[Actividad, ...]:
        """Ver RepositorioActividades.canceladas_desde."""
        c = t.actividades.c
        ids = self._claves(select(c.id).where(c.cancelada_el >= instante).order_by(c.cancelada_el, c.id))
        return tuple(_guardada(self.obtener(i)) for i in ids)

    def categorias(self) -> tuple[str, ...]:
        """Ver RepositorioActividades.categorias."""
        return tuple(sorted(set(self._claves(select(t.actividades.c.categoria).distinct())), key=str.casefold))

    # --- inscripciones ---
    def agregar_inscripcion(self, inscripcion: Inscripcion) -> None:
        """Ver RepositorioActividades.agregar_inscripcion."""
        self._sin_id(inscripcion, "La inscripción")
        self._uow.volcar()  # Una baja pendiente debe llegar antes (una fila por socio y actividad).
        fila = tr.fila_inscripcion(inscripcion)
        inscripcion.asignar_id(self._ejecutar(insert(t.inscripciones).values(**fila)).inserted_primary_key[0])
        self._uow.registrar(self.TIPO, ("i", inscripcion.id), inscripcion, fila, nuevo=True)

    def _cargar_inscripcion(self, fila: Any) -> Inscripcion:
        inscripcion = self._uow.buscar(self.TIPO, ("i", fila["id"]))
        if inscripcion is not None:
            return inscripcion
        inscripcion = tr.inscripcion_desde(
            fila, _guardada(self.obtener(fila["actividad_id"])), _guardada(self._uow.socios.obtener(fila["socio_id"]))
        )
        return self._uow.registrar(self.TIPO, ("i", inscripcion.id), inscripcion, tr.fila_inscripcion(inscripcion))

    def _inscripciones(self, *condiciones: Any, orden: tuple[Any, ...] = ()) -> tuple[Inscripcion, ...]:
        c = t.inscripciones.c
        consulta = select(t.inscripciones).where(*condiciones).order_by(*orden, c.id)
        self._uow.volcar()
        return tuple(self._cargar_inscripcion(f) for f in self._ejecutar(consulta).mappings().all())

    def inscripcion(self, id_inscripcion: int) -> Inscripcion | None:
        """Ver RepositorioActividades.inscripcion."""
        encontradas = self._inscripciones(t.inscripciones.c.id == id_inscripcion)
        return encontradas[0] if encontradas else None

    def inscripcion_de(self, id_actividad: int, id_socio: int) -> Inscripcion | None:
        """Ver RepositorioActividades.inscripcion_de."""
        c = t.inscripciones.c
        encontradas = self._inscripciones(c.actividad_id == id_actividad, c.socio_id == id_socio)
        return encontradas[0] if encontradas else None

    def inscripciones(self, id_actividad: int) -> tuple[Inscripcion, ...]:
        """Ver RepositorioActividades.inscripciones."""
        c = t.inscripciones.c
        return self._inscripciones(c.actividad_id == id_actividad, orden=(c.creada,))

    def inscripciones_de_socio(self, id_socio: int) -> tuple[Inscripcion, ...]:
        """Ver RepositorioActividades.inscripciones_de_socio."""
        inscripciones = self._inscripciones(t.inscripciones.c.socio_id == id_socio)
        return tuple(sorted(inscripciones, key=lambda i: (i.actividad.inicio, i.id)))

    def con_plaza_desde(self, instante: datetime) -> tuple[Inscripcion, ...]:
        """Ver RepositorioActividades.con_plaza_desde."""
        c = t.inscripciones.c
        return self._inscripciones(c.plaza_desde >= instante, orden=(c.plaza_desde,))

    # --- valoraciones ---
    def agregar_valoracion(self, valoracion: Valoracion) -> None:
        """Ver RepositorioActividades.agregar_valoracion."""
        self._uow.volcar()
        self._ejecutar(insert(t.valoraciones).values(**tr.fila_valoracion(valoracion)))
        self._uow.registrar(self.TIPO, ("v", valoracion.inscripcion.id), valoracion, nuevo=True)

    def _cargar_valoracion(self, fila: Any) -> Valoracion:
        valoracion = self._uow.buscar(self.TIPO, ("v", fila["inscripcion_id"]))
        if valoracion is not None:
            return valoracion
        valoracion = tr.valoracion_desde(fila, _guardada(self.inscripcion(fila["inscripcion_id"])))
        return self._uow.registrar(self.TIPO, ("v", fila["inscripcion_id"]), valoracion)

    def valoracion_de(self, id_inscripcion: int) -> Valoracion | None:
        """Ver RepositorioActividades.valoracion_de."""
        self._uow.volcar()
        fila = (
            self._ejecutar(select(t.valoraciones).where(t.valoraciones.c.inscripcion_id == id_inscripcion))
            .mappings()
            .first()
        )
        return None if fila is None else self._cargar_valoracion(fila)

    def valoraciones(self, id_actividad: int | None = None) -> tuple[Valoracion, ...]:
        """Ver RepositorioActividades.valoraciones."""
        v, i = t.valoraciones.c, t.inscripciones.c
        consulta = select(t.valoraciones).order_by(v.fecha, v.inscripcion_id)
        if id_actividad is not None:
            consulta = consulta.join(t.inscripciones, i.id == v.inscripcion_id).where(i.actividad_id == id_actividad)
        self._uow.volcar()
        return tuple(self._cargar_valoracion(f) for f in self._ejecutar(consulta).mappings().all())

    # --- cambios ---
    def _filas(self, objeto: Actividad | Inscripcion) -> dict[str, Any]:
        """Ver _RepositorioSql._filas."""
        return tr.fila_actividad(objeto) if isinstance(objeto, Actividad) else tr.fila_inscripcion(objeto)

    def _actualizar(self, clave: Any, antes: dict[str, Any], ahora: dict[str, Any]) -> None:
        """Ver _RepositorioSql._actualizar."""
        tipo, id_bd = clave
        tabla = t.actividades if tipo == "a" else t.inscripciones
        self._ejecutar(update(tabla).where(tabla.c.id == id_bd).values(**ahora))


# ===================== Temporadas =====================
class RepositorioTemporadasSql(_RepositorioSql):
    """Temporadas (con rutas, retos y premios) y sellos. Claves en el mapa: ("t", id) y ("s", socio, temporada)."""

    TIPO = "temporada"

    def agregar(self, temporada: Temporada) -> None:
        """Ver RepositorioTemporadas.agregar."""
        self._sin_id(temporada, "La temporada")
        filas = tr.filas_temporada(temporada)
        temporada.asignar_id(self._ejecutar(insert(t.temporadas).values(**filas["temporada"])).inserted_primary_key[0])
        self._insertar_hijas(temporada.id_guardado, filas)
        self._uow.registrar(self.TIPO, ("t", temporada.id), temporada, filas, nuevo=True)

    def _insertar_hijas(self, id_temporada: int, filas: dict[str, Any]) -> None:
        """Inserta las rutas (con sus retos) y los premios de una temporada.

        Args:
            id_temporada: Id de la temporada.
            filas: Filas devueltas por traductores.filas_temporada.
        """
        for ruta in filas["rutas"]:
            datos = {k: v for k, v in ruta.items() if k != "retos"}
            id_ruta = self._ejecutar(
                insert(t.rutas_temporada).values(temporada_id=id_temporada, **datos)
            ).inserted_primary_key[0]
            self._ejecutar(insert(t.retos), [{"ruta_id": id_ruta, **reto} for reto in ruta["retos"]])
        if filas["premios"]:
            self._ejecutar(insert(t.premios_ruta), [{"temporada_id": id_temporada, **p} for p in filas["premios"]])

    def obtener(self, id_temporada: int) -> Temporada | None:
        """Ver RepositorioTemporadas.obtener."""
        temporada = self._uow.buscar(self.TIPO, ("t", id_temporada))
        if temporada is not None:
            return temporada
        fila = self._ejecutar(select(t.temporadas).where(t.temporadas.c.id == id_temporada)).mappings().first()
        if fila is None:
            return None
        r, x, p = t.rutas_temporada.c, t.retos.c, t.premios_ruta.c
        rutas = list(
            self._ejecutar(select(t.rutas_temporada).where(r.temporada_id == id_temporada).order_by(r.orden))
            .mappings()
            .all()
        )
        retos: dict[int, list[Any]] = {}
        if rutas:
            for reto in (
                self._ejecutar(
                    select(t.retos).where(x.ruta_id.in_([f["id"] for f in rutas])).order_by(x.ruta_id, x.orden)
                )
                .mappings()
                .all()
            ):
                retos.setdefault(reto["ruta_id"], []).append(reto)
        premios = list(
            self._ejecutar(select(t.premios_ruta).where(p.temporada_id == id_temporada).order_by(p.retos))
            .mappings()
            .all()
        )
        temporada = tr.temporada_desde(fila, rutas, retos, premios)
        return self._uow.registrar(self.TIPO, ("t", temporada.id), temporada, tr.filas_temporada(temporada))

    def todas(self) -> tuple[Temporada, ...]:
        """Ver RepositorioTemporadas.todas."""
        c = t.temporadas.c
        return tuple(
            _guardada(self.obtener(i)) for i in self._claves(select(c.id).order_by(c.inicio.desc(), c.id.desc()))
        )

    def en_curso(self, fecha: date) -> Temporada | None:
        """Ver RepositorioTemporadas.en_curso."""
        c = t.temporadas.c
        ids = self._claves(
            select(c.id).where(c.inicio <= fecha, c.fin >= fecha).order_by(c.inicio.desc(), c.id.desc()).limit(1)
        )
        return self.obtener(ids[0]) if ids else None

    def agregar_sello(self, sello: Sello) -> None:
        """Ver RepositorioTemporadas.agregar_sello."""
        clave = ("s", sello.socio.id, sello.temporada.id)
        if self._uow.buscar(self.TIPO, clave) is not None or self._claves(
            select(t.sellos_temporada.c.fecha).where(
                t.sellos_temporada.c.socio_id == sello.socio.id, t.sellos_temporada.c.temporada_id == sello.temporada.id
            )
        ):
            raise ValueError("Ese sello ya estaba guardado")
        self._ejecutar(insert(t.sellos_temporada).values(**tr.fila_sello(sello)))
        self._uow.registrar(self.TIPO, clave, sello, nuevo=True)

    def sellos_de(self, id_socio: int) -> tuple[Sello, ...]:
        """Ver RepositorioTemporadas.sellos_de."""
        c = t.sellos_temporada.c
        self._uow.volcar()
        sellos = []
        for fila in (
            self._ejecutar(select(t.sellos_temporada).where(c.socio_id == id_socio).order_by(c.fecha, c.temporada_id))
            .mappings()
            .all()
        ):
            clave = ("s", id_socio, fila["temporada_id"])
            sello = self._uow.buscar(self.TIPO, clave)
            if sello is None:
                sello = self._uow.registrar(
                    self.TIPO,
                    clave,
                    Sello(
                        _guardada(self._uow.socios.obtener(id_socio)),
                        _guardada(self.obtener(fila["temporada_id"])),
                        fila["fecha"],
                    ),
                )
            sellos.append(sello)
        return tuple(sellos)

    def _filas(self, objeto: Temporada) -> dict[str, Any]:
        """Ver _RepositorioSql._filas. Solo cambian las temporadas: los sellos son inmutables."""
        return tr.filas_temporada(objeto)

    def _actualizar(self, clave: Any, antes: dict[str, Any], ahora: dict[str, Any]) -> None:
        """Ver _RepositorioSql._actualizar. Rutas, retos y premios se reescriben enteros si cambian."""
        id_temporada = clave[1]
        if antes["temporada"] != ahora["temporada"]:
            self._ejecutar(update(t.temporadas).where(t.temporadas.c.id == id_temporada).values(**ahora["temporada"]))
        if antes["rutas"] != ahora["rutas"] or antes["premios"] != ahora["premios"]:
            rutas = select(t.rutas_temporada.c.id).where(t.rutas_temporada.c.temporada_id == id_temporada)
            self._ejecutar(delete(t.retos).where(t.retos.c.ruta_id.in_(rutas)))
            self._ejecutar(delete(t.rutas_temporada).where(t.rutas_temporada.c.temporada_id == id_temporada))
            self._ejecutar(delete(t.premios_ruta).where(t.premios_ruta.c.temporada_id == id_temporada))
            self._insertar_hijas(id_temporada, ahora)


# ===================== Cuentas =====================
class RepositorioCuentasSql(_RepositorioSql):
    """Cuentas de acceso en la tabla cuentas."""

    TIPO = "cuenta"

    def agregar(self, cuenta: Cuenta) -> None:
        """Ver RepositorioCuentas.agregar."""
        self._sin_id(cuenta, f"La cuenta {cuenta.email}")
        fila = tr.fila_cuenta(cuenta)
        cuenta.asignar_id(self._ejecutar(insert(t.cuentas).values(**fila)).inserted_primary_key[0])
        self._uow.registrar(self.TIPO, cuenta.id, cuenta, fila, nuevo=True)

    def obtener(self, id_cuenta: int) -> Cuenta | None:
        """Ver RepositorioCuentas.obtener."""
        cuenta = self._uow.buscar(self.TIPO, id_cuenta)
        if cuenta is not None:
            return cuenta
        fila = self._ejecutar(select(t.cuentas).where(t.cuentas.c.id == id_cuenta)).mappings().first()
        if fila is None:
            return None
        cuenta = tr.cuenta_desde(fila, self._uow.socios.obtener(fila["socio_id"]))
        return self._uow.registrar(self.TIPO, id_cuenta, cuenta, tr.fila_cuenta(cuenta))

    def _primera(self, condicion: Any) -> Cuenta | None:
        """Primera cuenta que cumple la condición, o None."""
        ids = self._claves(select(t.cuentas.c.id).where(condicion))
        return self.obtener(ids[0]) if ids else None

    def por_email(self, email: str) -> Cuenta | None:
        """Ver RepositorioCuentas.por_email."""
        return self._primera(t.cuentas.c.email == email)

    def de_socio(self, id_socio: int) -> Cuenta | None:
        """Ver RepositorioCuentas.de_socio."""
        return self._primera(t.cuentas.c.socio_id == id_socio)

    def del_personal(self) -> tuple[Cuenta, ...]:
        """Ver RepositorioCuentas.del_personal."""
        ids = self._claves(select(t.cuentas.c.id).where(t.cuentas.c.socio_id.is_(None)).order_by(t.cuentas.c.id))
        return tuple(_guardada(self.obtener(i)) for i in ids)

    def _filas(self, objeto: Cuenta) -> dict[str, Any]:
        """Ver _RepositorioSql._filas."""
        return tr.fila_cuenta(objeto)

    def _actualizar(self, clave: Hashable, antes: dict[str, Any], ahora: dict[str, Any]) -> None:
        """Ver _RepositorioSql._actualizar."""
        self._ejecutar(update(t.cuentas).where(t.cuentas.c.id == clave).values(**ahora))


# ===================== Códigos de acceso =====================
class RepositorioCodigosAccesoSql(_RepositorioSql):
    """Códigos de acceso en la tabla codigos_acceso."""

    TIPO = "codigo_acceso"

    def agregar(self, codigo: CodigoAcceso) -> None:
        """Ver RepositorioCodigosAcceso.agregar."""
        self._sin_id(codigo, "El código de acceso")
        fila = tr.fila_codigo_acceso(codigo)
        codigo.asignar_id(self._ejecutar(insert(t.codigos_acceso).values(**fila)).inserted_primary_key[0])
        self._uow.registrar(self.TIPO, codigo.id, codigo, fila, nuevo=True)

    def abiertos_de(self, id_socio: int) -> tuple[CodigoAcceso, ...]:
        """Ver RepositorioCodigosAcceso.abiertos_de."""
        c = t.codigos_acceso.c
        filas = (
            self._ejecutar(
                select(t.codigos_acceso)
                .where(c.socio_id == id_socio, c.usado.is_(None), c.anulado.is_(False))
                .order_by(c.id.desc())
            )
            .mappings()
            .all()
        )
        return tuple(self._cargar(fila) for fila in filas)

    def _cargar(self, fila: Any) -> CodigoAcceso:
        """Devuelve el código de una fila, del mapa de identidad si ya estaba cargado."""
        codigo = self._uow.buscar(self.TIPO, fila["id"])
        if codigo is not None:
            return codigo
        creado_por = None if fila["creado_por"] is None else self._uow.cuentas.obtener(fila["creado_por"])
        codigo = tr.codigo_acceso_desde(fila, _guardada(self._uow.socios.obtener(fila["socio_id"])), creado_por)
        return self._uow.registrar(self.TIPO, codigo.id, codigo, tr.fila_codigo_acceso(codigo))

    def _filas(self, objeto: CodigoAcceso) -> dict[str, Any]:
        """Ver _RepositorioSql._filas."""
        return tr.fila_codigo_acceso(objeto)

    def _actualizar(self, clave: Hashable, antes: dict[str, Any], ahora: dict[str, Any]) -> None:
        """Ver _RepositorioSql._actualizar."""
        self._ejecutar(update(t.codigos_acceso).where(t.codigos_acceso.c.id == clave).values(**ahora))


class RepositorioNotificacionesSql(_RepositorioSql):
    """Registro de avisos en la tabla notificaciones."""

    TIPO = "notificacion"

    def agregar(self, notificacion: Notificacion) -> None:
        """Ver RepositorioNotificaciones.agregar."""
        self._sin_id(notificacion, "La notificación")
        if self.existe(notificacion.clave):
            raise ValueError(f"El aviso {notificacion.clave} ya está apuntado")
        fila = tr.fila_notificacion(notificacion)
        notificacion.asignar_id(self._ejecutar(insert(t.notificaciones).values(**fila)).inserted_primary_key[0])
        self._uow.registrar(self.TIPO, notificacion.id, notificacion, fila, nuevo=True)

    def existe(self, clave: str) -> bool:
        """Ver RepositorioNotificaciones.existe."""
        return bool(self._claves(select(t.notificaciones.c.id).where(t.notificaciones.c.clave == clave)))

    def obtener(self, id_notificacion: int) -> Notificacion | None:
        """Ver RepositorioNotificaciones.obtener."""
        notificacion = self._uow.buscar(self.TIPO, id_notificacion)
        if notificacion is not None:
            return notificacion
        fila = (
            self._ejecutar(select(t.notificaciones).where(t.notificaciones.c.id == id_notificacion)).mappings().first()
        )
        if fila is None:
            return None
        notificacion = tr.notificacion_desde(fila, _guardada(self._uow.socios.obtener(fila["socio_id"])))
        return self._uow.registrar(self.TIPO, notificacion.id, notificacion, tr.fila_notificacion(notificacion))

    def pendientes(self, hasta: datetime, limite: int) -> tuple[Notificacion, ...]:
        """Ver RepositorioNotificaciones.pendientes."""
        c = t.notificaciones.c
        ids = self._claves(
            select(c.id)
            .where(c.estado == EstadoAviso.PENDIENTE.name, c.proximo_intento <= hasta)
            .order_by(c.proximo_intento, c.id)
            .limit(limite)
        )
        return tuple(_guardada(self.obtener(i)) for i in ids)

    @staticmethod
    def _filtro(
        consulta: Select, estado: EstadoAviso | None, id_socio: int | None, creadas_desde: datetime | None = None
    ) -> Select:
        c = t.notificaciones.c
        if estado is not None:
            consulta = consulta.where(c.estado == estado.name)
        if id_socio is not None:
            consulta = consulta.where(c.socio_id == id_socio)
        if creadas_desde is not None:
            consulta = consulta.where(c.creada >= creadas_desde)
        return consulta

    def listar(
        self, estado: EstadoAviso | None = None, id_socio: int | None = None, desde: int = 0, limite: int | None = None
    ) -> tuple[Notificacion, ...]:
        """Ver RepositorioNotificaciones.listar."""
        consulta = self._filtro(select(t.notificaciones.c.id), estado, id_socio).order_by(t.notificaciones.c.id.desc())
        return tuple(_guardada(self.obtener(i)) for i in self._pagina(consulta, desde, limite))

    def contar(
        self, estado: EstadoAviso | None = None, id_socio: int | None = None, creadas_desde: datetime | None = None
    ) -> int:
        """Ver RepositorioNotificaciones.contar."""
        return self._contar(self._filtro(select(t.notificaciones.c.id), estado, id_socio, creadas_desde))

    def borrar_anteriores(self, instante: datetime) -> int:
        """Ver RepositorioNotificaciones.borrar_anteriores."""
        c = t.notificaciones.c
        ids = self._claves(select(c.id).where(c.creada < instante, c.estado != EstadoAviso.PENDIENTE.name))
        if ids:
            self._ejecutar(delete(t.notificaciones).where(c.id.in_(ids)))
            for i in ids:
                self._uow.olvidar(self.TIPO, i)
        return len(ids)

    def _filas(self, objeto: Notificacion) -> dict[str, Any]:
        """Ver _RepositorioSql._filas."""
        return tr.fila_notificacion(objeto)

    def _actualizar(self, clave: Hashable, antes: dict[str, Any], ahora: dict[str, Any]) -> None:
        """Ver _RepositorioSql._actualizar."""
        self._ejecutar(update(t.notificaciones).where(t.notificaciones.c.id == clave).values(**ahora))


class RepositorioSuscripcionesPushSql(_RepositorioSql):
    """Suscripciones push en la tabla suscripciones_push (no cambian: se crean y se borran)."""

    TIPO = "suscripcion_push"

    def agregar(self, suscripcion: SuscripcionPush) -> None:
        """Ver RepositorioSuscripcionesPush.agregar."""
        self._sin_id(suscripcion, "La suscripción")
        if self.por_endpoint(suscripcion.endpoint) is not None:
            raise ValueError("Ese dispositivo ya está suscrito")
        fila = tr.fila_suscripcion(suscripcion)
        suscripcion.asignar_id(self._ejecutar(insert(t.suscripciones_push).values(**fila)).inserted_primary_key[0])
        self._uow.registrar(self.TIPO, suscripcion.id, suscripcion, nuevo=True)

    def _cargar(self, fila: Any) -> SuscripcionPush:
        suscripcion = self._uow.buscar(self.TIPO, fila["id"])
        if suscripcion is not None:
            return suscripcion
        suscripcion = tr.suscripcion_desde(fila, _guardada(self._uow.socios.obtener(fila["socio_id"])))
        return self._uow.registrar(self.TIPO, suscripcion.id, suscripcion)

    def por_endpoint(self, endpoint: str) -> SuscripcionPush | None:
        """Ver RepositorioSuscripcionesPush.por_endpoint."""
        self._uow.volcar()
        fila = (
            self._ejecutar(select(t.suscripciones_push).where(t.suscripciones_push.c.endpoint == endpoint))
            .mappings()
            .first()
        )
        return None if fila is None else self._cargar(fila)

    def de_socio(self, id_socio: int) -> tuple[SuscripcionPush, ...]:
        """Ver RepositorioSuscripcionesPush.de_socio."""
        self._uow.volcar()
        c = t.suscripciones_push.c
        filas = self._ejecutar(select(t.suscripciones_push).where(c.socio_id == id_socio).order_by(c.id)).mappings()
        return tuple(self._cargar(f) for f in filas.all())

    def quitar(self, suscripcion: SuscripcionPush) -> None:
        """Ver RepositorioSuscripcionesPush.quitar."""
        self._ejecutar(delete(t.suscripciones_push).where(t.suscripciones_push.c.id == suscripcion.id))
        self._uow.olvidar(self.TIPO, suscripcion.id)


class RepositorioConfigAvisosSql(_RepositorioSql):
    """Ajustes (una fila) y textos editados de los avisos."""

    TIPO = "config_avisos"

    def ajustes(self) -> AjustesAvisos:
        """Ver RepositorioConfigAvisos.ajustes."""
        ajustes = self._uow.buscar(self.TIPO, "ajustes")
        if ajustes is not None:
            return ajustes
        fila = self._ejecutar(select(t.ajustes_avisos).where(t.ajustes_avisos.c.id == 1)).mappings().first()
        if fila is None:
            # Primera vez: los de fábrica; la foto vacía hace que se inserten al confirmar.
            return self._uow.registrar(self.TIPO, "ajustes", AjustesAvisos(), {}, nuevo=True)
        ajustes = tr.ajustes_desde(fila)
        return self._uow.registrar(self.TIPO, "ajustes", ajustes, tr.fila_ajustes(ajustes))

    def plantilla(self, tipo: TipoAviso) -> PlantillaAviso:
        """Ver RepositorioConfigAvisos.plantilla."""
        guardada = self._uow.buscar(self.TIPO, tipo)
        if guardada is not None:
            return guardada
        fila = (
            self._ejecutar(select(t.plantillas_aviso).where(t.plantillas_aviso.c.tipo == tipo.name)).mappings().first()
        )
        if fila is None:
            return PlantillaAviso.por_defecto(tipo)
        plantilla = tr.plantilla_desde(fila)
        return self._uow.registrar(self.TIPO, tipo, plantilla, tr.fila_plantilla(plantilla))

    def personalizada(self, tipo: TipoAviso) -> bool:
        """Ver RepositorioConfigAvisos.personalizada."""
        return bool(self._claves(select(t.plantillas_aviso.c.tipo).where(t.plantillas_aviso.c.tipo == tipo.name)))

    def guardar_plantilla(self, plantilla: PlantillaAviso) -> None:
        """Ver RepositorioConfigAvisos.guardar_plantilla."""
        if self._uow.buscar(self.TIPO, plantilla.tipo) is plantilla:
            return  # Ya guardada: sus cambios se escriben al confirmar.
        self.restaurar_plantilla(plantilla.tipo)
        fila = tr.fila_plantilla(plantilla)
        self._ejecutar(insert(t.plantillas_aviso).values(**fila))
        self._uow.registrar(self.TIPO, plantilla.tipo, plantilla, fila, nuevo=True)

    def restaurar_plantilla(self, tipo: TipoAviso) -> None:
        """Ver RepositorioConfigAvisos.restaurar_plantilla."""
        self._ejecutar(delete(t.plantillas_aviso).where(t.plantillas_aviso.c.tipo == tipo.name))
        self._uow.olvidar(self.TIPO, tipo)

    def _filas(self, objeto: AjustesAvisos | PlantillaAviso) -> dict[str, Any]:
        """Ver _RepositorioSql._filas."""
        return tr.fila_ajustes(objeto) if isinstance(objeto, AjustesAvisos) else tr.fila_plantilla(objeto)

    def _actualizar(self, clave: Any, antes: dict[str, Any], ahora: dict[str, Any]) -> None:
        """Ver _RepositorioSql._actualizar."""
        if clave == "ajustes":
            if antes:
                self._ejecutar(update(t.ajustes_avisos).where(t.ajustes_avisos.c.id == 1).values(**ahora))
            else:
                self._ejecutar(insert(t.ajustes_avisos).values(**ahora))
        else:
            self._ejecutar(update(t.plantillas_aviso).where(t.plantillas_aviso.c.tipo == clave.name).values(**ahora))


# ===================== Protección de datos =====================
LOTE = 500  # Filas por sentencia en las operaciones por lotes (IN con muchos valores).


def _lotes(valores: list[Any]) -> list[list[Any]]:
    """Parte una lista en trozos de LOTE elementos."""
    return [valores[i : i + LOTE] for i in range(0, len(valores), LOTE)]


class RepositorioPrivacidadSql(_RepositorioSql):
    """Plazos en ajustes_privacidad; el resto son operaciones sobre las tablas de los socios."""

    TIPO = "privacidad"
    _AJUSTES = "ajustes"

    def ajustes(self) -> AjustesPrivacidad:
        """Ver RepositorioPrivacidad.ajustes."""
        ajustes = self._uow.buscar(self.TIPO, self._AJUSTES)
        if ajustes is not None:
            return ajustes
        fila = self._ejecutar(select(t.ajustes_privacidad).where(t.ajustes_privacidad.c.id == 1)).mappings().first()
        if fila is None:
            # Primera vez: los de fábrica; la foto vacía hace que se inserten al confirmar.
            return self._uow.registrar(self.TIPO, self._AJUSTES, AjustesPrivacidad(), {}, nuevo=True)
        ajustes = tr.ajustes_privacidad_desde(fila)
        return self._uow.registrar(self.TIPO, self._AJUSTES, ajustes, tr.fila_ajustes_privacidad(ajustes))

    def _socios(self, *condiciones: Any, orden: tuple[Any, ...] = (t.socios.c.id,)) -> tuple[Socio, ...]:
        """Socios que cumplen las condiciones, en el orden pedido."""
        ids = self._claves(select(t.socios.c.id).where(*condiciones).order_by(*orden))
        return tuple(_guardada(self._uow.socios.obtener(i)) for i in ids)

    def lector_anonimo(self, tramo: TipoSocio) -> Socio | None:
        """Ver RepositorioPrivacidad.lector_anonimo."""
        c = t.socios.c
        lectores = self._socios(c.anonimizado_el.is_not(None), c.nombre == NOMBRE_LECTOR, c.tramo == tramo.name)
        return lectores[0] if lectores else None

    def borrar_rastros(self, socio: Socio) -> None:
        """Ver RepositorioPrivacidad.borrar_rastros."""
        self._uow.volcar()
        id_socio = socio.id
        for tabla in (
            t.codigos_acceso,
            t.cuentas,
            t.suscripciones_push,
            t.notificaciones,
            t.movimientos_puntos,
            t.sellos_temporada,
        ):
            self._ejecutar(delete(tabla).where(tabla.c.socio_id == id_socio))
        suyas = select(t.inscripciones.c.id).where(t.inscripciones.c.socio_id == id_socio)
        self._ejecutar(update(t.valoraciones).where(t.valoraciones.c.inscripcion_id.in_(suyas)).values(comentario=None))

        def de_el(objeto: Any) -> bool:
            return getattr(getattr(objeto, "socio", None), "id", None) == id_socio

        for tipo in ("cuenta", "codigo_acceso", "notificacion", "suscripcion_push"):
            self._uow.olvidar_donde(tipo, de_el)
        self._uow.olvidar_donde("fidelidad", lambda o: isinstance(o, MovimientoPuntos) and de_el(o))
        self._uow.olvidar_donde("temporada", lambda o: isinstance(o, Sello) and de_el(o))
        self._uow.olvidar_donde("actividad", lambda o: isinstance(o, Valoracion) and de_el(o))

    def bajas_para_anonimizar(self, baja_hasta: date) -> tuple[Socio, ...]:
        """Ver RepositorioPrivacidad.bajas_para_anonimizar."""
        c = t.socios.c
        return self._socios(c.anonimizado_el.is_(None), c.baja_el <= baja_hasta)

    def caducados_hasta(self, caducidad_hasta: date) -> tuple[Socio, ...]:
        """Ver RepositorioPrivacidad.caducados_hasta."""
        c = t.socios.c
        return self._socios(c.baja_el.is_(None), c.caducidad_carnet <= caducidad_hasta)

    def anonimizados_desde(self, fecha: date) -> tuple[Socio, ...]:
        """Ver RepositorioPrivacidad.anonimizados_desde."""
        c = t.socios.c
        return self._socios(
            c.anonimizado_el >= fecha, c.nombre != NOMBRE_LECTOR, orden=(c.anonimizado_el.desc(), c.id.desc())
        )

    def desligar_historial(self, devueltos_antes: date, lectores: Mapping[TipoSocio, Socio]) -> int:
        """Ver RepositorioPrivacidad.desligar_historial."""
        self._uow.volcar()
        p, s = t.prestamos.c, t.socios.c
        filas = self._ejecutar(
            select(p.id, p.fecha_salida, s.fecha_nacimiento)
            .join_from(t.prestamos, t.socios, p.socio_id == s.id)
            .where(p.fecha_devolucion < devueltos_antes, s.anonimizado_el.is_(None))
        ).all()
        por_tramo: dict[TipoSocio, list[int]] = defaultdict(list)
        for id_prestamo, salida, nacimiento in filas:
            por_tramo[TipoSocio.para_edad(anios_cumplidos(nacimiento, salida))].append(id_prestamo)
        movidos: set[int] = set()
        for tramo, ids in por_tramo.items():
            lector = lectores[tramo]
            for lote in _lotes(ids):
                self._ejecutar(update(t.prestamos).where(p.id.in_(lote)).values(socio_id=lector.id))
                self._ejecutar(delete(t.movimientos_puntos).where(t.movimientos_puntos.c.prestamo_id.in_(lote)))
            for id_prestamo in ids:
                cargado = self._uow.buscar(self._uow.prestamos.TIPO, id_prestamo)
                if cargado is not None:  # Mismo cambio en el objeto, sin volver a escribirlo.
                    cargado.desligar(lector)
                    self._uow.registrar(self._uow.prestamos.TIPO, id_prestamo, cargado, tr.fila_prestamo(cargado))
            movidos.update(ids)
        self._uow.olvidar_donde(
            "fidelidad",
            lambda o: (
                isinstance(o, MovimientoPuntos)
                and o.prestamo is not None
                and self._uow.clave_de(self._uow.prestamos.TIPO, o.prestamo) in movidos
            ),
        )
        return len(movidos)

    def borrar_codigos(self, antes: datetime) -> int:
        """Ver RepositorioPrivacidad.borrar_codigos."""
        c = t.codigos_acceso.c
        ids = self._claves(select(c.id).where(c.caduca < antes))
        for lote in _lotes(ids):
            self._ejecutar(delete(t.codigos_acceso).where(c.id.in_(lote)))
        for i in ids:
            self._uow.olvidar(self._uow.codigos_acceso.TIPO, i)
        return len(ids)

    def _filas(self, objeto: AjustesPrivacidad) -> dict[str, Any]:
        """Ver _RepositorioSql._filas."""
        return tr.fila_ajustes_privacidad(objeto)

    def _actualizar(self, clave: Hashable, antes: dict[str, Any], ahora: dict[str, Any]) -> None:
        """Ver _RepositorioSql._actualizar."""
        if antes:
            self._ejecutar(update(t.ajustes_privacidad).where(t.ajustes_privacidad.c.id == 1).values(**ahora))
        else:
            self._ejecutar(insert(t.ajustes_privacidad).values(**ahora))


# ===================== Auditoría =====================
class RepositorioAuditoriaSql(_RepositorioSql):
    """Apuntes de auditoría en la tabla auditoria. Son inmutables: no pasan por el mapa de identidad."""

    TIPO = "auditoria"

    def agregar(self, apunte: ApunteAuditoria) -> None:
        """Ver RepositorioAuditoria.agregar."""
        self._ejecutar(insert(t.auditoria).values(**tr.fila_apunte(apunte)))

    @staticmethod
    def _filtro(consulta: Select, filtro: FiltroAuditoria) -> Select:
        c = t.auditoria.c
        if filtro.cuenta_id is not None:
            consulta = consulta.where(c.cuenta_id == filtro.cuenta_id)
        if filtro.ruta is not None:
            consulta = consulta.where(func.lower(c.ruta).contains(filtro.ruta.lower(), autoescape=True))
        if filtro.desde is not None:
            consulta = consulta.where(c.instante >= filtro.desde)
        if filtro.hasta is not None:
            consulta = consulta.where(c.instante < filtro.hasta)
        if filtro.solo_hechos:
            consulta = consulta.where(c.estado.between(200, 299))
        return consulta

    def listar(self, filtro: FiltroAuditoria, desde: int = 0, limite: int | None = None) -> tuple[ApunteAuditoria, ...]:
        """Ver RepositorioAuditoria.listar."""
        consulta = self._filtro(select(t.auditoria), filtro).order_by(t.auditoria.c.id.desc())
        if desde or limite is not None:
            consulta = consulta.offset(desde).limit(limite)
        return tuple(tr.apunte_desde(f) for f in self._ejecutar(consulta).mappings())

    def contar(self, filtro: FiltroAuditoria) -> int:
        """Ver RepositorioAuditoria.contar."""
        return self._contar(self._filtro(select(t.auditoria.c.id), filtro))

    def borrar_anteriores(self, instante: datetime) -> int:
        """Ver RepositorioAuditoria.borrar_anteriores."""
        return self._ejecutar(delete(t.auditoria).where(t.auditoria.c.instante < instante)).rowcount
