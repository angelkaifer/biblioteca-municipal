"""Contratos (puertos) que la aplicación necesita del almacén de datos.

La Biblioteca solo conoce estos Protocol: cualquier clase con estos métodos los cumple,
sin heredar de nada. Así el almacén (memoria, SQLite, Postgres...) se cambia sin tocar
una sola regla de negocio.

Convenciones comunes:
- ``obtener`` devuelve None si no existe: decidir si eso es un error es una regla de negocio.
- Las colecciones se devuelven como tuplas: nadie modifica el almacén por la puerta de atrás.
- Los cambios en objetos ya guardados (devolver un préstamo, cobrar una multa) no necesitan
  un método ``guardar``: la unidad de trabajo los confirma junto con todo lo demás.
- Los listados que crecen sin límite (obras, socios, préstamos) admiten ``desde`` y
  ``limite`` y tienen su ``contar``: así una página no obliga a cargar la tabla entera.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from enum import Enum
from types import TracebackType
from typing import Mapping, Protocol, runtime_checkable

from ..dominio.actividades import Actividad, Inscripcion, Valoracion
from ..dominio.auditoria import ApunteAuditoria, FiltroAuditoria
from ..dominio.cuentas import CodigoAcceso, Cuenta
from ..dominio.ejemplares import Ejemplar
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


class CampoBusqueda(Enum):
    """En qué datos de la obra se busca."""

    TITULO = "título"
    AUTOR = "autor"
    MATERIA = "materia"
    TODO = "título, autor o materia"


@dataclass(frozen=True)
class FiltroObras:
    """Criterios para listar el catálogo. Todos son opcionales y se combinan (Y).

    Attributes:
        texto: Texto a buscar (ya validado, no vacío), o None para no filtrar por texto.
        en: Dónde se busca el texto.
        tipo: "libro", "revista" o "audiovisual", o None para todos.
        solo_disponibles: Solo obras con alguna copia que se pueda llevar ahora mismo
            (en catálogo, prestable, ni prestada ni apartada).
        recientes_primero: Ordenar de la última dada de alta a la primera (por defecto, al revés).
    """

    texto: str | None = None
    en: CampoBusqueda = CampoBusqueda.TODO
    tipo: str | None = None
    solo_disponibles: bool = False
    recientes_primero: bool = False


class RepositorioObras(Protocol):
    """Obras del catálogo."""

    def agregar(self, obra: Obra) -> None:
        """Guarda una obra nueva y le asigna su id.

        Args:
            obra: Obra sin id.

        Raises:
            ValueError: Si la obra ya tiene id.
        """
        ...

    def obtener(self, id_obra: int | None) -> Obra | None:
        """Busca una obra por id.

        Args:
            id_obra: Id de la obra; None (entidad sin guardar) nunca encuentra nada.

        Returns:
            La obra, o None si no existe.
        """
        ...

    def ya_catalogada(self, obra: Obra) -> Obra | None:
        """Busca una obra guardada con la misma clave de catálogo (ver Obra.clave_catalogo).

        Args:
            obra: Obra a comprobar.

        Returns:
            La obra guardada con esa clave, o None.
        """
        ...

    def todas(self, desde: int = 0, limite: int | None = None) -> tuple[Obra, ...]:
        """Devuelve las obras, o una página de ellas.

        Args:
            desde: Cuántos saltar desde el principio (paginación).
            limite: Cuántos devolver como mucho. None = todos.

        Returns:
            Obras en orden de alta.
        """
        ...

    def contar(self) -> int:
        """Cuenta las obras.

        Returns:
            Número de obras del catálogo.
        """
        ...

    def materias(self) -> tuple[tuple[str, int], ...]:
        """Lista las materias del catálogo con cuántas obras tiene cada una.

        Returns:
            Pares (materia, número de obras), por orden alfabético.
        """
        ...

    def filtrar(self, filtro: FiltroObras, desde: int = 0, limite: int | None = None) -> tuple[Obra, ...]:
        """Lista las obras que cumplen todos los criterios del filtro.

        Args:
            filtro: Criterios (texto, tipo, disponibilidad, orden).
            desde: Cuántas saltar desde el principio (paginación).
            limite: Cuántas devolver como mucho. None = todas.

        Returns:
            Las obras, en orden de alta (o al revés si se pide).
        """
        ...

    def contar_filtradas(self, filtro: FiltroObras) -> int:
        """Cuenta las obras que cumplen el filtro (ver `filtrar`).

        Args:
            filtro: Criterios.

        Returns:
            Número de obras.
        """
        ...


class RepositorioEjemplares(Protocol):
    """Copias físicas, identificadas por su código de barras."""

    def agregar(self, ejemplar: Ejemplar) -> None:
        """Guarda una copia nueva.

        Args:
            ejemplar: Copia cuyo código no existe aún.
        """
        ...

    def obtener(self, codigo: str) -> Ejemplar | None:
        """Busca una copia por código de barras.

        Args:
            codigo: Código en mayúsculas.

        Returns:
            La copia, o None si no existe.
        """
        ...

    def de_obra(self, id_obra: int) -> tuple[Ejemplar, ...]:
        """Lista las copias de una obra.

        Args:
            id_obra: Id de la obra.

        Returns:
            Copias ordenadas por código de barras.
        """
        ...

    def todos(self) -> tuple[Ejemplar, ...]:
        """Devuelve todas las copias.

        Returns:
            Copias ordenadas por código de barras.
        """
        ...

    def copias_por_seccion(self) -> dict[str, int]:
        """Cuenta las copias en el catálogo (sin las dadas de baja) de cada sección.

        Returns:
            Código de sección -> número de copias. Las secciones sin copias no aparecen.
        """
        ...


class RepositorioSecciones(Protocol):
    """Secciones de la biblioteca, identificadas por su código."""

    def agregar(self, seccion: Seccion) -> None:
        """Guarda una sección nueva.

        Args:
            seccion: Sección cuyo código no existe aún.
        """
        ...

    def obtener(self, codigo: str) -> Seccion | None:
        """Busca una sección por código.

        Args:
            codigo: Código en mayúsculas.

        Returns:
            La sección, o None si no existe.
        """
        ...

    def todas(self) -> tuple[Seccion, ...]:
        """Devuelve todas las secciones, también las retiradas.

        Returns:
            Secciones ordenadas por orden y código.
        """
        ...


class RepositorioSocios(Protocol):
    """Personas inscritas."""

    def agregar(self, socio: Socio) -> None:
        """Inscribe a un socio nuevo y le asigna su id (su número de carnet).

        Args:
            socio: Socio sin id.

        Raises:
            ValueError: Si el socio ya tiene id.
        """
        ...

    def obtener(self, id_socio: int | None) -> Socio | None:
        """Busca un socio por id.

        Args:
            id_socio: Id del socio; None (entidad sin guardar) nunca encuentra nada.

        Returns:
            El socio, o None si no existe.
        """
        ...

    def por_documento(self, documento: Documento) -> Socio | None:
        """Busca un socio por su DNI/NIE.

        Args:
            documento: Documento del socio.

        Returns:
            El socio, o None si no hay ninguno con ese documento.
        """
        ...

    def todos(self, desde: int = 0, limite: int | None = None) -> tuple[Socio, ...]:
        """Devuelve los socios, o una página de ellos. Los anonimizados no salen (siguen en ``obtener``).

        Args:
            desde: Cuántos saltar desde el principio (paginación).
            limite: Cuántos devolver como mucho. None = todos.

        Returns:
            Socios en orden de alta.
        """
        ...

    def contar(self) -> int:
        """Cuenta los socios.

        Returns:
            Número de socios inscritos (también los de baja, no los anonimizados).
        """
        ...


class RepositorioPrestamos(Protocol):
    """Todos los préstamos, abiertos y cerrados: también es el histórico."""

    def agregar(self, prestamo: Prestamo) -> None:
        """Registra un préstamo nuevo (abierto).

        Args:
            prestamo: Préstamo recién creado.
        """
        ...

    def activo_de(self, codigo: str) -> Prestamo | None:
        """Busca el préstamo abierto de una copia.

        Args:
            codigo: Código de barras de la copia.

        Returns:
            El préstamo abierto, o None si la copia no está prestada.
        """
        ...

    def ultima_devolucion(self, codigo: str) -> date | None:
        """Día en que la copia se devolvió por última vez.

        Args:
            codigo: Código de barras de la copia.

        Returns:
            La fecha de devolución más reciente, o None si nunca se ha devuelto.
        """
        ...

    def activos(self) -> tuple[Prestamo, ...]:
        """Devuelve los préstamos abiertos.

        Returns:
            Préstamos sin devolver, en orden de salida.
        """
        ...

    def activos_de(self, id_socio: int) -> tuple[Prestamo, ...]:
        """Lista los préstamos abiertos de un socio.

        Args:
            id_socio: Id del socio.

        Returns:
            Sus préstamos sin devolver, en orden de salida.
        """
        ...

    def de_socio(self, id_socio: int) -> tuple[Prestamo, ...]:
        """Lista todos los préstamos de un socio, abiertos y cerrados.

        Args:
            id_socio: Id del socio.

        Returns:
            Sus préstamos, en orden de alta.
        """
        ...

    def devueltos_desde(self, fecha: date) -> tuple[Prestamo, ...]:
        """Préstamos devueltos desde un día (incluido).

        Args:
            fecha: Primer día.

        Returns:
            Los préstamos cerrados ese día o después, por fecha de devolución.
        """
        ...

    def todos(self, desde: int = 0, limite: int | None = None) -> tuple[Prestamo, ...]:
        """Devuelve los préstamos, o una página de ellos.

        Args:
            desde: Cuántos saltar desde el principio (paginación).
            limite: Cuántos devolver como mucho. None = todos.

        Returns:
            Préstamos abiertos y cerrados, en orden de alta.
        """
        ...

    def contar(self) -> int:
        """Cuenta los préstamos.

        Returns:
            Número de préstamos, abiertos y cerrados.
        """
        ...


class RepositorioEsperas(Protocol):
    """Listas de espera: una cola por obra, en orden de llegada."""

    def en_cola(self, id_obra: int) -> tuple[Socio, ...]:
        """Muestra la cola de una obra.

        Args:
            id_obra: Id de la obra.

        Returns:
            Socios en espera; el primero es el siguiente. Vacía si no hay cola.
        """
        ...

    def poner(self, id_obra: int, socio: Socio) -> int:
        """Añade un socio al final de la cola.

        Args:
            id_obra: Id de la obra.
            socio: Socio que no está ya en esa cola.

        Returns:
            Su posición, desde 1.
        """
        ...

    def quitar(self, id_obra: int, socio: Socio) -> None:
        """Saca a un socio de la cola.

        Args:
            id_obra: Id de la obra.
            socio: Socio que está en esa cola.
        """
        ...

    def sacar_primero(self, id_obra: int) -> Socio | None:
        """Saca al primero de la cola.

        Args:
            id_obra: Id de la obra.

        Returns:
            El socio que estaba primero, o None si no había cola.
        """
        ...

    def obras_de(self, id_socio: int) -> tuple[int, ...]:
        """Lista las obras en cuya cola está un socio.

        Args:
            id_socio: Id del socio.

        Returns:
            Ids de esas obras, de menor a mayor.
        """
        ...


class RepositorioAvisos(Protocol):
    """Copias apartadas al llegar el turno de la lista de espera (una por copia como mucho) y sus plazos."""

    def ajustes(self) -> AjustesReservas:
        """Los plazos guardados, o los de fábrica si nunca se guardaron (se guardan al confirmar).

        Returns:
            Los plazos de la lista de espera.
        """
        ...

    def agregar(self, aviso: AvisoReserva) -> None:
        """Aparta una copia con un aviso.

        Args:
            aviso: Aviso de una copia que no tiene otro.
        """
        ...

    def de_ejemplar(self, codigo: str) -> AvisoReserva | None:
        """Busca el aviso de una copia.

        Args:
            codigo: Código de barras de la copia.

        Returns:
            El aviso, o None si la copia no está apartada.
        """
        ...

    def quitar(self, codigo: str) -> None:
        """Retira el aviso de una copia.

        Args:
            codigo: Código de barras de una copia apartada.
        """
        ...

    def todos(self) -> tuple[AvisoReserva, ...]:
        """Devuelve los avisos pendientes.

        Returns:
            Avisos ordenados por fecha y código de la copia.
        """
        ...

    def de_socio(self, id_socio: int) -> tuple[AvisoReserva, ...]:
        """Lista los avisos de un socio.

        Args:
            id_socio: Id del socio.

        Returns:
            Sus avisos, ordenados por fecha y código de la copia.
        """
        ...


class RepositorioPagos(Protocol):
    """Recibos de pago. Solo se añaden: un recibo no se edita."""

    def agregar(self, pago: Pago) -> None:
        """Guarda un recibo.

        Args:
            pago: Recibo nuevo.
        """
        ...

    def todos(self) -> tuple[Pago, ...]:
        """Devuelve todos los recibos.

        Returns:
            Recibos en orden de alta.
        """
        ...

    def de_socio(self, id_socio: int) -> tuple[Pago, ...]:
        """Lista los recibos de un socio.

        Args:
            id_socio: Id del socio.

        Returns:
            Sus recibos, en orden de alta.
        """
        ...


class RepositorioFidelidad(Protocol):
    """Reglas del plan de fidelidad y apuntes de puntos de uso (solo se añaden)."""

    def ajustes(self) -> AjustesFidelidad:
        """Las reglas guardadas, o las de fábrica si nunca se guardaron (se guardan al confirmar).

        Returns:
            Puntos, topes y niveles del plan.
        """
        ...

    def agregar(self, movimiento: MovimientoPuntos) -> None:
        """Guarda un apunte de puntos.

        Args:
            movimiento: Apunte nuevo.
        """
        ...

    def de_socio(self, id_socio: int, desde: date | None = None) -> tuple[MovimientoPuntos, ...]:
        """Lista los apuntes de un socio.

        Args:
            id_socio: Id del socio.
            desde: Solo los de ese día en adelante. None = todos.

        Returns:
            Sus apuntes, del más antiguo al más reciente.
        """
        ...


class RepositorioTemporadas(Protocol):
    """Temporadas (con sus rutas, retos y premios) y los sellos ganados."""

    def agregar(self, temporada: Temporada) -> None:
        """Guarda una temporada nueva y le asigna id.

        Args:
            temporada: Temporada sin id.
        """
        ...

    def obtener(self, id_temporada: int) -> Temporada | None:
        """Busca una temporada.

        Args:
            id_temporada: Id.

        Returns:
            La temporada, o None.
        """
        ...

    def todas(self) -> tuple[Temporada, ...]:
        """Todas las temporadas, de la más reciente a la más antigua.

        Returns:
            Las temporadas.
        """
        ...

    def en_curso(self, fecha: date) -> Temporada | None:
        """Temporada de ese día, o None.

        Args:
            fecha: Día.

        Returns:
            La temporada, o None.
        """
        ...

    def agregar_sello(self, sello: Sello) -> None:
        """Guarda un sello ganado.

        Args:
            sello: Sello.
        """
        ...

    def sellos_de(self, id_socio: int) -> tuple[Sello, ...]:
        """Sellos de temporada de un socio, del más antiguo al más reciente.

        Args:
            id_socio: Id del socio.

        Returns:
            Sus sellos.
        """
        ...


class RepositorioActividades(Protocol):
    """Actividades, sus inscripciones y sus valoraciones."""

    def agregar(self, actividad: Actividad) -> None:
        """Guarda una actividad nueva y le asigna id.

        Args:
            actividad: Actividad sin id.
        """
        ...

    def obtener(self, id_actividad: int) -> Actividad | None:
        """Busca una actividad.

        Args:
            id_actividad: Id.

        Returns:
            La actividad, o None si no existe.
        """
        ...

    def entre(
        self,
        desde: datetime | None = None,
        hasta: datetime | None = None,
        *,
        al_reves: bool = False,
        saltar: int = 0,
        limite: int | None = None,
    ) -> tuple[Actividad, ...]:
        """Actividades que empiezan en un intervalo, ordenadas por comienzo.

        Args:
            desde: Comienzo mínimo (incluido). None = sin mínimo.
            hasta: Comienzo máximo (excluido). None = sin máximo.
            al_reves: True para la más reciente primero.
            saltar: Cuántas saltar (paginación).
            limite: Cuántas como mucho. None = todas.

        Returns:
            Las actividades.
        """
        ...

    def contar_entre(self, desde: datetime | None = None, hasta: datetime | None = None) -> int:
        """Cuántas actividades empiezan en el intervalo (ver ``entre``).

        Args:
            desde: Comienzo mínimo (incluido).
            hasta: Comienzo máximo (excluido).

        Returns:
            El número.
        """
        ...

    def canceladas_desde(self, instante: datetime) -> tuple[Actividad, ...]:
        """Actividades canceladas en ese instante o después.

        Args:
            instante: Desde cuándo.

        Returns:
            Las actividades.
        """
        ...

    def categorias(self) -> tuple[str, ...]:
        """Categorías usadas, por orden alfabético (para proponerlas al crear otra).

        Returns:
            Las categorías.
        """
        ...

    def agregar_inscripcion(self, inscripcion: Inscripcion) -> None:
        """Guarda una inscripción nueva y le asigna id.

        Args:
            inscripcion: Inscripción sin id.
        """
        ...

    def inscripcion(self, id_inscripcion: int) -> Inscripcion | None:
        """Busca una inscripción por id.

        Args:
            id_inscripcion: Id.

        Returns:
            La inscripción, o None.
        """
        ...

    def inscripcion_de(self, id_actividad: int, id_socio: int) -> Inscripcion | None:
        """La inscripción de un socio en una actividad (una como mucho, de cualquier estado).

        Args:
            id_actividad: Id de la actividad.
            id_socio: Id del socio.

        Returns:
            La inscripción, o None si nunca se apuntó.
        """
        ...

    def inscripciones(self, id_actividad: int) -> tuple[Inscripcion, ...]:
        """Inscripciones de una actividad, por orden de llegada (creada, id).

        Args:
            id_actividad: Id de la actividad.

        Returns:
            Todas, de cualquier estado.
        """
        ...

    def inscripciones_de_socio(self, id_socio: int) -> tuple[Inscripcion, ...]:
        """Inscripciones de un socio, por comienzo de la actividad.

        Args:
            id_socio: Id del socio.

        Returns:
            Todas, de cualquier estado.
        """
        ...

    def con_plaza_desde(self, instante: datetime) -> tuple[Inscripcion, ...]:
        """Inscripciones que tienen plaza desde ese instante o después (para avisar).

        Args:
            instante: Desde cuándo.

        Returns:
            Las inscripciones, por momento de la plaza.
        """
        ...

    def agregar_valoracion(self, valoracion: Valoracion) -> None:
        """Guarda una valoración.

        Args:
            valoracion: Valoración nueva (una por inscripción).
        """
        ...

    def valoracion_de(self, id_inscripcion: int) -> Valoracion | None:
        """La valoración de una inscripción.

        Args:
            id_inscripcion: Id de la inscripción.

        Returns:
            La valoración, o None si no valoró.
        """
        ...

    def valoraciones(self, id_actividad: int | None = None) -> tuple[Valoracion, ...]:
        """Valoraciones de una actividad, o de todas.

        Args:
            id_actividad: Id de la actividad; None = todas.

        Returns:
            Las valoraciones, de la más antigua a la más reciente.
        """
        ...


class RepositorioCuentas(Protocol):
    """Cuentas de acceso (bibliotecarios y socios)."""

    def agregar(self, cuenta: Cuenta) -> None:
        """Guarda una cuenta nueva y le asigna su id.

        Args:
            cuenta: Cuenta sin id.

        Raises:
            ValueError: Si la cuenta ya tiene id.
        """
        ...

    def obtener(self, id_cuenta: int) -> Cuenta | None:
        """Busca una cuenta por id.

        Args:
            id_cuenta: Id de la cuenta.

        Returns:
            La cuenta, o None si no existe.
        """
        ...

    def por_email(self, email: str) -> Cuenta | None:
        """Busca una cuenta por email.

        Args:
            email: Email en minúsculas.

        Returns:
            La cuenta, o None si no hay ninguna con ese email.
        """
        ...

    def de_socio(self, id_socio: int) -> Cuenta | None:
        """Busca la cuenta de un socio.

        Args:
            id_socio: Id del socio.

        Returns:
            Su cuenta, o None si no tiene.
        """
        ...

    def del_personal(self) -> tuple[Cuenta, ...]:
        """Cuentas del personal (bibliotecarios y administradores), activas o no.

        Returns:
            Las cuentas, en cualquier orden.
        """
        ...


class RepositorioCodigosAcceso(Protocol):
    """Códigos de acceso de un solo uso que el mostrador entrega a los socios."""

    def agregar(self, codigo: CodigoAcceso) -> None:
        """Guarda un código nuevo y le asigna su id.

        Args:
            codigo: Código sin id.

        Raises:
            ValueError: Si el código ya tiene id.
        """
        ...

    def abiertos_de(self, id_socio: int) -> tuple[CodigoAcceso, ...]:
        """Códigos de un socio que no se han usado ni anulado (pueden estar caducados).

        Args:
            id_socio: Id del socio.

        Returns:
            Sus códigos abiertos, el más reciente primero.
        """
        ...


class RepositorioNotificaciones(Protocol):
    """Registro de avisos al socio (bandeja de salida): lo que hay que enviar y lo enviado."""

    def agregar(self, notificacion: Notificacion) -> None:
        """Apunta una notificación nueva y le asigna su id.

        Args:
            notificacion: Notificación sin id.

        Raises:
            ValueError: Si ya tiene id o su clave ya está apuntada (ver ``existe``).
        """
        ...

    def existe(self, clave: str) -> bool:
        """Indica si un aviso ya está apuntado.

        Args:
            clave: Clave única del aviso en su canal.

        Returns:
            True si ya hay una notificación con esa clave.
        """
        ...

    def obtener(self, id_notificacion: int) -> Notificacion | None:
        """Busca una notificación.

        Args:
            id_notificacion: Su id.

        Returns:
            La notificación, o None si no existe.
        """
        ...

    def pendientes(self, hasta: datetime, limite: int) -> tuple[Notificacion, ...]:
        """Notificaciones pendientes cuyo próximo intento ya ha llegado.

        Args:
            hasta: Instante actual.
            limite: Cuántas como mucho.

        Returns:
            Las más antiguas primero (por próximo intento).
        """
        ...

    def listar(
        self, estado: EstadoAviso | None = None, id_socio: int | None = None, desde: int = 0, limite: int | None = None
    ) -> tuple[Notificacion, ...]:
        """Lista el registro, la más reciente primero.

        Args:
            estado: Solo las de ese estado, o todas.
            id_socio: Solo las de ese socio, o de todos.
            desde: Cuántas saltar.
            limite: Cuántas como mucho. None = todas.

        Returns:
            La página.
        """
        ...

    def contar(
        self, estado: EstadoAviso | None = None, id_socio: int | None = None, creadas_desde: datetime | None = None
    ) -> int:
        """Cuenta notificaciones.

        Args:
            estado: Solo las de ese estado, o todas.
            id_socio: Solo las de ese socio, o de todos.
            creadas_desde: Solo las apuntadas desde ese instante, o todas.

        Returns:
            El número.
        """
        ...

    def borrar_anteriores(self, instante: datetime) -> int:
        """Borra las ya resueltas (no pendientes) apuntadas antes de un instante.

        Args:
            instante: Límite: se borran las creadas antes.

        Returns:
            Cuántas se han borrado.
        """
        ...


class RepositorioSuscripcionesPush(Protocol):
    """Dispositivos en los que los socios activaron las notificaciones."""

    def agregar(self, suscripcion: SuscripcionPush) -> None:
        """Guarda una suscripción nueva y le asigna su id.

        Args:
            suscripcion: Suscripción sin id.

        Raises:
            ValueError: Si ya tiene id.
        """
        ...

    def por_endpoint(self, endpoint: str) -> SuscripcionPush | None:
        """Busca la suscripción de un endpoint.

        Args:
            endpoint: Dirección del servicio push.

        Returns:
            La suscripción, o None.
        """
        ...

    def de_socio(self, id_socio: int) -> tuple[SuscripcionPush, ...]:
        """Suscripciones de un socio.

        Args:
            id_socio: Id del socio.

        Returns:
            Sus suscripciones, la más antigua primero.
        """
        ...

    def quitar(self, suscripcion: SuscripcionPush) -> None:
        """Borra una suscripción.

        Args:
            suscripcion: Suscripción guardada.
        """
        ...


class RepositorioConfigAvisos(Protocol):
    """Ajustes y textos de los avisos de la biblioteca."""

    def ajustes(self) -> AjustesAvisos:
        """Los ajustes guardados, o los de fábrica si nunca se guardaron (se guardan al confirmar).

        Returns:
            Los ajustes.
        """
        ...

    def plantilla(self, tipo: TipoAviso) -> PlantillaAviso:
        """El texto de un tipo de aviso: el editado por la biblioteca o el original.

        Args:
            tipo: Tipo de aviso.

        Returns:
            La plantilla. Si es la original, cambiarla no se guarda hasta ``guardar_plantilla``.
        """
        ...

    def personalizada(self, tipo: TipoAviso) -> bool:
        """Indica si la biblioteca ha cambiado el texto original de un tipo.

        Args:
            tipo: Tipo de aviso.

        Returns:
            True si hay un texto guardado.
        """
        ...

    def guardar_plantilla(self, plantilla: PlantillaAviso) -> None:
        """Guarda un texto editado (si ya estaba guardado, sus cambios se confirman solos).

        Args:
            plantilla: Plantilla.
        """
        ...

    def restaurar_plantilla(self, tipo: TipoAviso) -> None:
        """Borra el texto editado: vuelve el original.

        Args:
            tipo: Tipo de aviso.
        """
        ...


class RepositorioPrivacidad(Protocol):
    """Plazos de conservación y operaciones de protección de datos que tocan varias tablas.

    Las que trabajan por lotes (historial, códigos) lo hacen en la base de datos sin cargar
    cada fila como objeto: pueden ser miles.
    """

    def ajustes(self) -> AjustesPrivacidad:
        """Plazos y texto informativo (los de fábrica si nunca se cambiaron).

        Returns:
            Los ajustes; sus cambios se guardan al confirmar.
        """
        ...

    def lector_anonimo(self, tramo: TipoSocio) -> Socio | None:
        """Lector anónimo de un tramo de edad, si ya existe.

        Args:
            tramo: Tramo de edad.

        Returns:
            El socio, o None.
        """
        ...

    def borrar_rastros(self, socio: Socio) -> None:
        """Borra lo que solo sirve a la persona: cuenta, códigos de acceso, dispositivos, avisos,
        puntos y sellos; deja sin comentario sus valoraciones (las estrellas se quedan).

        Args:
            socio: Socio que se está anonimizando.
        """
        ...

    def bajas_para_anonimizar(self, baja_hasta: date) -> tuple[Socio, ...]:
        """Socios de baja, aún sin anonimizar, cuya baja fue ese día o antes.

        Args:
            baja_hasta: Fecha de corte (incluida).

        Returns:
            Los socios, por id.
        """
        ...

    def caducados_hasta(self, caducidad_hasta: date) -> tuple[Socio, ...]:
        """Socios que no están de baja con el carnet caducado ese día o antes.

        Args:
            caducidad_hasta: Fecha de corte (incluida).

        Returns:
            Los socios, por id.
        """
        ...

    def anonimizados_desde(self, fecha: date) -> tuple[Socio, ...]:
        """Socios anonimizados ese día o después (sin contar los lectores anónimos).

        Args:
            fecha: Primer día.

        Returns:
            Los socios, del más reciente al más antiguo.
        """
        ...

    def desligar_historial(self, devueltos_antes: date, lectores: Mapping[TipoSocio, Socio]) -> int:
        """Pasa a los lectores anónimos los préstamos devueltos antes de una fecha que aún son de un
        socio no anonimizado. El tramo es la edad del socio el día del préstamo. Borra los puntos
        ligados a esos préstamos (ya no cuentan para el nivel).

        Args:
            devueltos_antes: Fecha de corte (excluida).
            lectores: Lector anónimo de cada tramo, ya guardado.

        Returns:
            Cuántos préstamos se han desligado.
        """
        ...

    def borrar_codigos(self, antes: datetime) -> int:
        """Borra los códigos de acceso que caducaron antes de un instante (se usaran o no).

        Args:
            antes: Instante de corte.

        Returns:
            Cuántos se han borrado.
        """
        ...


class RepositorioAuditoria(Protocol):
    """Registro de auditoría: apuntes de las operaciones que cambian algo."""

    def agregar(self, apunte: ApunteAuditoria) -> None:
        """Guarda un apunte.

        Args:
            apunte: Apunte nuevo.
        """
        ...

    def listar(self, filtro: FiltroAuditoria, desde: int = 0, limite: int | None = None) -> tuple[ApunteAuditoria, ...]:
        """Apuntes que cumplen el filtro, el más reciente primero.

        Args:
            filtro: Qué apuntes.
            desde: Cuántos saltar.
            limite: Cuántos como mucho. None = todos.

        Returns:
            La página.
        """
        ...

    def contar(self, filtro: FiltroAuditoria) -> int:
        """Cuenta los apuntes que cumplen el filtro.

        Args:
            filtro: Qué apuntes.

        Returns:
            El número.
        """
        ...

    def borrar_anteriores(self, instante: datetime) -> int:
        """Borra los apuntes de antes de un instante (plazo de conservación).

        Args:
            instante: Límite: se borran los anteriores.

        Returns:
            Cuántos se han borrado.
        """
        ...


@runtime_checkable
class UnidadDeTrabajo(Protocol):
    """Agrupa los repositorios y guarda los cambios de una operación todos juntos o ninguno.

    Uso: ``with uow: ...``. Al salir sin error se confirma; con error se deshace.
    Los bloques anidados forman parte de la transacción más externa.
    """

    # Solo lectura: cada implementación expone sus propios repositorios (subtipos de estos contratos).
    @property
    def obras(self) -> RepositorioObras:
        """Obras del catálogo."""
        ...

    @property
    def secciones(self) -> RepositorioSecciones:
        """Secciones de la biblioteca."""
        ...

    @property
    def ejemplares(self) -> RepositorioEjemplares:
        """Ejemplares (copias físicas)."""
        ...

    @property
    def socios(self) -> RepositorioSocios:
        """Socios."""
        ...

    @property
    def prestamos(self) -> RepositorioPrestamos:
        """Préstamos."""
        ...

    @property
    def esperas(self) -> RepositorioEsperas:
        """Listas de espera."""
        ...

    @property
    def avisos(self) -> RepositorioAvisos:
        """Copias apartadas para un socio."""
        ...

    @property
    def pagos(self) -> RepositorioPagos:
        """Pagos de multas."""
        ...

    @property
    def fidelidad(self) -> RepositorioFidelidad:
        """Puntos del plan de fidelidad."""
        ...

    @property
    def actividades(self) -> RepositorioActividades:
        """Actividades e inscripciones."""
        ...

    @property
    def temporadas(self) -> RepositorioTemporadas:
        """Temporadas, rutas y sellos."""
        ...

    @property
    def cuentas(self) -> RepositorioCuentas:
        """Cuentas de acceso."""
        ...

    @property
    def codigos_acceso(self) -> RepositorioCodigosAcceso:
        """Códigos de acceso de un uso."""
        ...

    @property
    def notificaciones(self) -> RepositorioNotificaciones:
        """Bandeja de salida de avisos."""
        ...

    @property
    def suscripciones_push(self) -> RepositorioSuscripcionesPush:
        """Suscripciones a notificaciones push."""
        ...

    @property
    def config_avisos(self) -> RepositorioConfigAvisos:
        """Ajustes y plantillas de los avisos."""
        ...

    @property
    def privacidad(self) -> RepositorioPrivacidad:
        """Ajustes y consultas de protección de datos."""
        ...

    @property
    def auditoria(self) -> RepositorioAuditoria:
        """Registro de auditoría."""
        ...

    def __enter__(self) -> UnidadDeTrabajo:
        """Abre la transacción (o se une a la que ya está abierta).

        Returns:
            La propia unidad de trabajo.
        """
        ...

    def __exit__(
        self,
        tipo: type[BaseException] | None,
        error: BaseException | None,
        traza: TracebackType | None,
    ) -> None:
        """Cierra la transacción: confirma si no hubo error y deshace si lo hubo.

        Args:
            tipo: Tipo de la excepción, o None.
            error: Excepción, o None.
            traza: Traza de la excepción, o None.
        """
        ...

    def confirmar(self) -> None:
        """Guarda todos los cambios pendientes."""
        ...

    def deshacer(self) -> None:
        """Descarta todos los cambios pendientes."""
        ...
