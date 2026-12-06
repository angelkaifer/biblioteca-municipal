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
from enum import Enum
from types import TracebackType
from typing import Protocol, runtime_checkable

from ..dominio.cuentas import CodigoAcceso, Cuenta
from ..dominio.ejemplares import Ejemplar
from ..dominio.identificadores import Documento
from ..dominio.obras import Obra
from ..dominio.pagos import Pago
from ..dominio.prestamos import Prestamo
from ..dominio.reservas import AvisoReserva
from ..dominio.secciones import Seccion
from ..dominio.socios import Socio


class CampoBusqueda(Enum):
    """En qué datos de la obra se busca."""

    TITULO = "título"
    AUTOR = "autor"
    MATERIA = "materia"
    TODO = "título, autor o materia"


TIPOS_OBRA = ("libro", "revista", "audiovisual")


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

    def obtener(self, id_obra: int) -> Obra | None:
        """Busca una obra por id.

        Args:
            id_obra: Id de la obra.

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

    def obtener(self, id_socio: int) -> Socio | None:
        """Busca un socio por id.

        Args:
            id_socio: Id del socio.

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
        """Devuelve los socios, o una página de ellos.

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
            Número de socios inscritos (también los de baja).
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
    """Copias apartadas para un socio, pendientes de su decisión. Una por copia como mucho."""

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


@runtime_checkable
class UnidadDeTrabajo(Protocol):
    """Agrupa los repositorios y guarda los cambios de una operación todos juntos o ninguno.

    Uso: ``with uow: ...``. Al salir sin error se confirma; con error se deshace.
    Los bloques anidados forman parte de la transacción más externa.
    """

    obras: RepositorioObras
    secciones: RepositorioSecciones
    ejemplares: RepositorioEjemplares
    socios: RepositorioSocios
    prestamos: RepositorioPrestamos
    esperas: RepositorioEsperas
    avisos: RepositorioAvisos
    pagos: RepositorioPagos
    cuentas: RepositorioCuentas
    codigos_acceso: RepositorioCodigosAcceso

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
