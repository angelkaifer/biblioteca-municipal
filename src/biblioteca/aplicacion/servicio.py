"""Biblioteca: reglas de negocio del catálogo, socios, préstamos, reservas y pagos.

- La Biblioteca es la única que decide el estado "prestado" y "apartado" de cada ejemplar;
  los datos viven en el almacén que recibe (unidad de trabajo), que no aplica reglas.
- Atomicidad: cada operación valida todo antes de modificar nada y se guarda en una sola
  transacción (``with self._uow``): o se guarda entera o no se guarda nada.
- La lista de espera es por obra: quien reserva El Quijote recibe la primera copia que quede libre.
- No imprime ni lee de teclado: los informes se delegan a informes.py y devuelven texto.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal
from enum import Enum
from typing import Any, Callable, TypeVar

from ..dominio.condiciones import Condiciones, PoliticaPorTipo, PoliticaSocio
from ..dominio.contacto import Contacto, Direccion
from ..dominio.ejemplares import Ejemplar, EstadoFisico
from ..dominio.errores import Duplicado, NoEncontrado, ReglaIncumplida
from ..dominio.fidelidad import AjustesFidelidad, MotivoPuntos, MovimientoPuntos, PoliticaFidelidad, Puntuacion
from ..dominio.historico import Historico
from ..dominio.identificadores import Documento
from ..dominio.obras import TIPOS_OBRA, Obra
from ..dominio.pagos import Pago
from ..dominio.prestamos import Prestamo
from ..dominio.reservas import AjustesReservas, AvisoReserva
from ..dominio.secciones import Seccion
from ..dominio.socios import EstadoSocio, Socio, TipoSocio
from ..dominio.utilidades import fecha_o_hoy
from ..dominio.validaciones import validar_fecha, validar_opcional, validar_texto, validar_tipo
from . import informes
from .paginacion import LIMITE_POR_DEFECTO, Pagina, validar_pagina
from .puertos import CampoBusqueda, FiltroObras, UnidadDeTrabajo
from .temporadas import revisar_ruta

T = TypeVar("T")

DIAS_SIN_CONEXION = 7  # Una operación hecha sin conexión se puede registrar hasta una semana después.


def fecha_sin_conexion(fecha: date | None, dia: date | None = None) -> date | None:
    """Comprueba el día real de una operación que el mostrador hizo sin conexión con el servidor.

    El mostrador guarda los préstamos y devoluciones en el navegador mientras no llega al
    servidor y los envía al volver con su día real: así el plazo y la multa se cuentan desde
    ese día y no desde el de la sincronización.

    Args:
        fecha: Día real de la operación, o None si se hace ahora.
        dia: Día de hoy. Por defecto, hoy en Madrid.

    Returns:
        La fecha validada, o None.

    Raises:
        TypeError: Si no es una fecha.
        ValueError: Si es futura o tiene más de ``DIAS_SIN_CONEXION`` días.
    """
    if fecha is None:
        return None
    fecha = validar_fecha(fecha, "La fecha de la operación")
    dia = fecha_o_hoy(dia)
    if fecha > dia:
        raise ValueError("La fecha de la operación no puede ser futura")
    if (dia - fecha).days > DIAS_SIN_CONEXION:
        raise ValueError(
            f"Solo se pueden registrar operaciones de los últimos {DIAS_SIN_CONEXION} días: "
            "regístrala a mano con el día de hoy"
        )
    return fecha


@dataclass(frozen=True, slots=True)
class ReservaDeSocio:
    """Una lista de espera en la que está un socio, vista desde el socio.

    Args:
        obra: Obra que espera.
        posicion: Su puesto en la cola (1 = el siguiente).
        en_cola: Cuántos socios esperan esa obra en total.
    """

    obra: Obra
    posicion: int
    en_cola: int


class SituacionEjemplar(Enum):
    """Dónde está una copia ahora mismo, tal como la ve quien la busca."""

    DISPONIBLE = "disponible"
    PRESTADO = "prestado"
    APARTADO = "apartado para un socio"
    SOLO_SALA = "solo consulta en sala"
    EN_REPARACION = "dañado, en reparación"
    BAJA = "dado de baja"


class Biblioteca:
    """Biblioteca municipal: catálogo, socios, préstamos, listas de espera y pagos.

    Args:
        nombre: Nombre de la biblioteca.
        municipio: Municipio donde está.
        direccion: Dirección postal. Opcional.
        uow: Almacén de datos (unidad de trabajo). Quien crea la Biblioteca decide cuál:
            en memoria, SQLite, Postgres...
        politica: Quién decide las condiciones de cada socio (límite de préstamos y
            renovaciones). Por defecto, las de su tipo de socio más los beneficios de su
            nivel en el plan de fidelidad.

    Raises:
        TypeError: Si algún argumento no es del tipo esperado.
        ValueError: Si el nombre o el municipio están vacíos.
    """

    def __init__(
        self,
        nombre: str,
        municipio: str,
        direccion: Direccion | None = None,
        *,
        uow: UnidadDeTrabajo,
        politica: PoliticaSocio | None = None,
    ) -> None:
        self.nombre = nombre
        self.municipio = municipio
        self.direccion = direccion
        # Se recibe, no se crea: así la aplicación no depende de ningún almacén concreto.
        self._uow = validar_tipo(uow, UnidadDeTrabajo, "La unidad de trabajo")
        # Igual con las condiciones: el plan de fidelidad envuelve la política de siempre, sin tocar las reglas.
        self._politica = validar_tipo(
            politica or PoliticaFidelidad(PoliticaPorTipo(), self._puntuacion), PoliticaSocio, "La política"
        )

    # --- datos de la biblioteca ---
    @property
    def nombre(self) -> str:
        """Nombre de la biblioteca.

        Raises:
            TypeError: Si se asigna algo que no es texto.
            ValueError: Si se asigna un texto vacío.
        """
        return self._nombre

    @nombre.setter
    def nombre(self, valor: str) -> None:
        self._nombre = validar_texto(valor, "El nombre de la biblioteca")

    @property
    def municipio(self) -> str:
        """Municipio.

        Raises:
            TypeError: Si se asigna algo que no es texto.
            ValueError: Si se asigna un texto vacío.
        """
        return self._municipio

    @municipio.setter
    def municipio(self, valor: str) -> None:
        self._municipio = validar_texto(valor, "El municipio")

    @property
    def direccion(self) -> Direccion | None:
        """Dirección postal, o None.

        Raises:
            TypeError: Si se asigna algo que no es Direccion ni None.
        """
        return self._direccion

    @direccion.setter
    def direccion(self, valor: Direccion | None) -> None:
        self._direccion = validar_opcional(valor, validar_tipo, Direccion, "La dirección")

    # --- comprobaciones comunes ---
    @staticmethod
    def _comprobar(valor: T, tipo: type[T], campo: str, buscar: Callable[[T], object], error: Callable[[T], str]) -> T:
        """Tipo correcto y guardado en esta biblioteca (el mismo objeto, no uno igual)."""
        validar_tipo(valor, tipo, campo)
        if buscar(valor) is not valor:
            raise NoEncontrado(error(valor))
        return valor

    def _comprobar_obra(self, obra: Obra) -> Obra:
        return self._comprobar(
            obra,
            Obra,
            "La obra",
            lambda o: self._uow.obras.obtener(o.id),
            lambda o: f"'{o.titulo}' no pertenece al catálogo",
        )

    def _comprobar_ejemplar(self, ejemplar: Ejemplar) -> Ejemplar:
        return self._comprobar(
            ejemplar,
            Ejemplar,
            "El ejemplar",
            lambda e: self._uow.ejemplares.obtener(e.codigo_barras),
            lambda e: f"El ejemplar {e.codigo_barras} no pertenece al catálogo",
        )

    def _comprobar_seccion(self, seccion: Seccion) -> Seccion:
        return self._comprobar(
            seccion,
            Seccion,
            "La sección",
            lambda s: self._uow.secciones.obtener(s.codigo),
            lambda s: f"La sección {s.codigo} no existe en esta biblioteca",
        )

    def _comprobar_seccion_activa(self, seccion: Seccion) -> Seccion:
        """Sección de esta biblioteca que admite copias (para dar de alta o mover una copia)."""
        self._comprobar_seccion(seccion)
        if not seccion.activa:
            raise ReglaIncumplida(f"La sección {seccion} está retirada: elige otra o reactívala")
        return seccion

    def _comprobar_socio(self, socio: Socio) -> Socio:
        return self._comprobar(
            socio,
            Socio,
            "El socio",
            lambda s: self._uow.socios.obtener(s.id),
            lambda s: f"{s.nombre_completo} no está registrado como socio",
        )

    # --- catálogo: obras ---
    def agregar_obras(self, *obras: Obra) -> None:
        """Da de alta varias obras en el catálogo. Atómico: o entran todas o ninguna.

        Args:
            *obras: Obras a añadir.

        Raises:
            TypeError: Si algún elemento no es una Obra.
            ValueError: Si no se indica ninguna, alguna ya está en el catálogo o repite
                identificador (ISBN; ISSN y número; EAN) con otra.
        """
        nuevas: list[Obra] = []
        for obra in obras:
            validar_tipo(obra, Obra, "Cada obra del lote")
            # Con id ya está guardada (aquí o en otro catálogo).
            if obra.id is not None or any(o is obra for o in nuevas):
                raise Duplicado(f"'{obra.titulo}' ya está en el catálogo")
            # Mismo ISBN (o ISSN y número, o EAN) = misma obra: se añaden ejemplares, no otra ficha.
            if self._uow.obras.ya_catalogada(obra) is not None or any(
                o.clave_catalogo == obra.clave_catalogo for o in nuevas
            ):
                raise Duplicado(f"Ya hay una obra con el identificador {obra.identificador} en el catálogo")
            nuevas.append(obra)
        if not nuevas:
            raise ValueError("No se ha indicado ninguna obra")
        with self._uow:
            for obra in nuevas:
                self._uow.obras.agregar(obra)

    def agregar_obra(self, obra: Obra) -> None:
        """Da de alta una obra en el catálogo.

        Args:
            obra: Obra a añadir.

        Raises:
            TypeError: Si `obra` no es una Obra.
            ValueError: Si ya está en el catálogo.
        """
        self.agregar_obras(obra)

    @property
    def obras(self) -> tuple[Obra, ...]:
        """Obras del catálogo, en orden de alta."""
        return self._uow.obras.todas()

    def obtener_obra(self, id_obra: int) -> Obra:
        """Busca una obra por su id.

        Args:
            id_obra: Id de la obra.

        Returns:
            La obra.

        Raises:
            ValueError: Si no hay ninguna obra con ese id.
        """
        obra = self._uow.obras.obtener(id_obra)
        if obra is None:
            raise NoEncontrado(f"No existe la obra con id {id_obra}")
        return obra

    def materias(self) -> tuple[tuple[str, int], ...]:
        """Materias del catálogo con cuántas obras tiene cada una, por orden alfabético."""
        return self._uow.obras.materias()

    def catalogo_con_copias(self) -> tuple[tuple[Obra, tuple[Ejemplar, ...]], ...]:
        """Todo el catálogo con sus copias, sin las de baja (copia local del quiosco).

        Returns:
            Cada obra, por orden de alta, con sus copias en el catálogo.
        """
        copias: dict[int, list[Ejemplar]] = {}
        for ejemplar in self._uow.ejemplares.todos():
            if not ejemplar.de_baja:
                copias.setdefault(ejemplar.obra.id_guardado, []).append(ejemplar)
        return tuple((obra, tuple(copias.get(obra.id_guardado, ()))) for obra in self._uow.obras.todas())

    def modificar_obra(self, obra: Obra, **cambios: Any) -> Obra:
        """Corrige datos de una obra (ver CAMPOS_EDITABLES de su clase).

        El identificador (ISBN, ISSN y número, EAN) no se cambia: es la identidad de la obra.

        Args:
            obra: Obra del catálogo.
            **cambios: Campo y valor nuevo (p. ej. ``titulo=...``, ``materias=[...]``).

        Returns:
            La obra modificada.

        Raises:
            TypeError: Si algún valor no es del tipo esperado.
            NoEncontrado: Si la obra no está en el catálogo.
            ValueError: Si no hay cambios, algún campo no es editable o algún valor no es válido.
        """
        self._comprobar_obra(obra)
        with self._uow:
            obra.editar(**cambios)
        return obra

    def _buscar(self, texto: str, en: CampoBusqueda) -> tuple[Obra, ...]:
        """Valida el texto y delega la búsqueda en el almacén (en SQL la resuelve la base de datos)."""
        texto = validar_texto(texto, f"El texto de búsqueda por {en.value}")
        return self._uow.obras.filtrar(FiltroObras(texto, en))

    def buscar_por_titulo(self, texto: str) -> tuple[Obra, ...]:
        """Busca obras por título o subtítulo, sin distinguir mayúsculas.

        Args:
            texto: Texto a buscar; basta con que esté contenido.

        Returns:
            Obras que coinciden, en orden de alta.

        Raises:
            TypeError: Si `texto` no es texto.
            ValueError: Si `texto` está vacío.
        """
        return self._buscar(texto, CampoBusqueda.TITULO)

    def buscar_por_autor(self, texto: str) -> tuple[Obra, ...]:
        """Busca obras por nombre de cualquier persona que participe, sin distinguir mayúsculas.

        Args:
            texto: Texto a buscar; basta con que esté contenido.

        Returns:
            Obras que coinciden, en orden de alta.

        Raises:
            TypeError: Si `texto` no es texto.
            ValueError: Si `texto` está vacío.
        """
        return self._buscar(texto, CampoBusqueda.AUTOR)

    def buscar_por_materia(self, texto: str) -> tuple[Obra, ...]:
        """Busca obras por materia, sin distinguir mayúsculas.

        Args:
            texto: Texto a buscar; basta con que esté contenido.

        Returns:
            Obras que coinciden, en orden de alta.

        Raises:
            TypeError: Si `texto` no es texto.
            ValueError: Si `texto` está vacío.
        """
        return self._buscar(texto, CampoBusqueda.MATERIA)

    # --- catálogo: secciones ---
    def agregar_secciones(self, *secciones: Seccion) -> None:
        """Da de alta varias secciones. Atómico: o entran todas o ninguna.

        Args:
            *secciones: Secciones nuevas.

        Raises:
            TypeError: Si algún elemento no es una Seccion.
            ValueError: Si no se indica ninguna.
            Duplicado: Si algún código ya existe o se repite en el lote.
        """
        nuevas: dict[str, Seccion] = {}
        for seccion in secciones:
            validar_tipo(seccion, Seccion, "Cada sección del lote")
            if self._uow.secciones.obtener(seccion.codigo) is not None or seccion.codigo in nuevas:
                raise Duplicado(f"Ya existe la sección {seccion.codigo}")
            nuevas[seccion.codigo] = seccion
        if not nuevas:
            raise ValueError("No se ha indicado ninguna sección")
        with self._uow:
            for seccion in nuevas.values():
                self._uow.secciones.agregar(seccion)

    def agregar_seccion(self, seccion: Seccion) -> None:
        """Da de alta una sección (ver `agregar_secciones`).

        Args:
            seccion: Sección nueva.

        Raises:
            TypeError: Si `seccion` no es una Seccion.
            Duplicado: Si su código ya existe.
        """
        self.agregar_secciones(seccion)

    def secciones(self, incluir_retiradas: bool = False) -> tuple[Seccion, ...]:
        """Lista las secciones en su orden (campo `orden` y luego código).

        Args:
            incluir_retiradas: True para ver también las retiradas.

        Returns:
            Las secciones.

        Raises:
            TypeError: Si `incluir_retiradas` no es bool.
        """
        validar_tipo(incluir_retiradas, bool, "Incluir retiradas")
        return tuple(s for s in self._uow.secciones.todas() if incluir_retiradas or s.activa)

    def obtener_seccion(self, codigo: str) -> Seccion:
        """Busca una sección por su código.

        Args:
            codigo: Código; no distingue mayúsculas.

        Returns:
            La sección.

        Raises:
            TypeError: Si el código no es texto.
            ValueError: Si está vacío.
            NoEncontrado: Si no existe.
        """
        codigo = validar_texto(codigo, "El código de sección").upper()
        seccion = self._uow.secciones.obtener(codigo)
        if seccion is None:
            raise NoEncontrado(f"No existe la sección {codigo}")
        return seccion

    def copias_por_seccion(self) -> dict[str, int]:
        """Cuántas copias en el catálogo (sin las de baja) hay en cada sección.

        Returns:
            Código -> número de copias; las secciones vacías no aparecen.
        """
        return self._uow.ejemplares.copias_por_seccion()

    def modificar_seccion(self, seccion: Seccion, **cambios: Any) -> Seccion:
        """Cambia nombre, planta, lugar u orden. Todas sus copias lo muestran al momento.

        Args:
            seccion: Sección de esta biblioteca.
            **cambios: Campo y valor nuevo (ver Seccion.CAMPOS_EDITABLES).

        Returns:
            La sección modificada.

        Raises:
            TypeError: Si algún valor no es del tipo esperado.
            NoEncontrado: Si la sección no es de esta biblioteca.
            ValueError: Si no hay cambios, algún campo no es editable o algún valor no es válido.
        """
        self._comprobar_seccion(seccion)
        with self._uow:
            seccion.editar(**cambios)
        return seccion

    def retirar_seccion(self, seccion: Seccion) -> Seccion:
        """Retira una sección vacía: deja de ofrecerse para copias nuevas. No se borra.

        Args:
            seccion: Sección de esta biblioteca.

        Returns:
            La sección retirada.

        Raises:
            NoEncontrado: Si la sección no es de esta biblioteca.
            ReglaIncumplida: Si ya está retirada o aún tiene copias (primero hay que moverlas).
        """
        self._comprobar_seccion(seccion)
        copias = self.copias_por_seccion().get(seccion.codigo, 0)
        if copias:
            raise ReglaIncumplida(
                f"La sección {seccion} tiene {copias} copia{'s' if copias > 1 else ''}: "
                "muévelas a otra sección antes de retirarla"
            )
        with self._uow:
            seccion.retirar()
        return seccion

    def reactivar_seccion(self, seccion: Seccion) -> Seccion:
        """Vuelve a admitir copias en una sección retirada.

        Args:
            seccion: Sección de esta biblioteca.

        Returns:
            La sección activa.

        Raises:
            NoEncontrado: Si la sección no es de esta biblioteca.
            ReglaIncumplida: Si ya estaba activa.
        """
        self._comprobar_seccion(seccion)
        with self._uow:
            seccion.reactivar()
        return seccion

    # --- catálogo: ejemplares ---
    def agregar_ejemplares(self, *ejemplares: Ejemplar) -> None:
        """Da de alta varias copias. Atómico: o entran todas o ninguna.

        Si la obra de una copia prestable tiene lista de espera, la copia se ofrece
        al primero de la cola.

        Args:
            *ejemplares: Copias a añadir.

        Raises:
            TypeError: Si algún elemento no es un Ejemplar.
            ValueError: Si no se indica ninguna, un código ya existe o su obra o su
                sección no son de esta biblioteca.
            ReglaIncumplida: Si alguna va a una sección retirada.
        """
        nuevos: dict[str, Ejemplar] = {}
        for ejemplar in ejemplares:
            validar_tipo(ejemplar, Ejemplar, "Cada ejemplar del lote")
            codigo = ejemplar.codigo_barras
            if self._uow.ejemplares.obtener(codigo) is not None or codigo in nuevos:
                raise Duplicado(f"El código {codigo} ya está en el catálogo")
            self._comprobar_obra(ejemplar.obra)
            self._comprobar_seccion_activa(ejemplar.seccion)
            nuevos[codigo] = ejemplar
        if not nuevos:
            raise ValueError("No se ha indicado ningún ejemplar")
        with self._uow:
            for ejemplar in nuevos.values():
                self._uow.ejemplares.agregar(ejemplar)
            for ejemplar in nuevos.values():
                if ejemplar.prestable:
                    self._ofrecer_al_siguiente(ejemplar, ejemplar.fecha_alta)

    def agregar_ejemplar(self, ejemplar: Ejemplar) -> None:
        """Da de alta una copia (ver `agregar_ejemplares`).

        Args:
            ejemplar: Copia a añadir.

        Raises:
            TypeError: Si `ejemplar` no es un Ejemplar.
            ValueError: Si el código ya existe o su obra no está en el catálogo.
        """
        self.agregar_ejemplares(ejemplar)

    @property
    def ejemplares(self) -> tuple[Ejemplar, ...]:
        """Copias del catálogo, en orden de alta."""
        return self._uow.ejemplares.todos()

    def obtener_ejemplar(self, codigo_barras: str) -> Ejemplar:
        """Busca una copia por su código de barras.

        Args:
            codigo_barras: Código; no distingue mayúsculas.

        Returns:
            La copia.

        Raises:
            TypeError: Si el código no es texto.
            ValueError: Si está vacío o no existe ninguna copia con ese código.
        """
        codigo = validar_texto(codigo_barras, "El código de barras").upper()
        ejemplar = self._uow.ejemplares.obtener(codigo)
        if ejemplar is None:
            raise NoEncontrado(f"No existe el ejemplar {codigo}")
        return ejemplar

    def modificar_ejemplar(self, ejemplar: Ejemplar, **cambios: Any) -> Ejemplar:
        """Cambia sección, signatura, estado, "solo sala" o valor de reposición de una copia.

        Si con el cambio vuelve a poder prestarse (p. ej. tras repararla) y está libre,
        se ofrece al primero de la lista de espera de su obra.

        Args:
            ejemplar: Copia del catálogo.
            **cambios: Campo y valor nuevo (ver Ejemplar.CAMPOS_EDITABLES).

        Returns:
            La copia modificada.

        Raises:
            TypeError: Si algún valor no es del tipo esperado.
            NoEncontrado: Si la copia no está en el catálogo.
            ValueError: Si no hay cambios, algún campo no es editable o algún valor no es válido.
            ReglaIncumplida: Si se mueve a una sección retirada.
        """
        self._comprobar_ejemplar(ejemplar)
        nueva = cambios.get("seccion")
        if isinstance(nueva, Seccion) and nueva is not ejemplar.seccion:
            self._comprobar_seccion_activa(nueva)
        antes = ejemplar.prestable
        with self._uow:
            ejemplar.editar(**cambios)
            if not antes and ejemplar.prestable and not self._ocupado(ejemplar.codigo_barras):
                self._ofrecer_al_siguiente(ejemplar, fecha_o_hoy(None))
        return ejemplar

    def dar_de_baja_ejemplar(self, ejemplar: Ejemplar) -> Ejemplar:
        """Da de baja una copia perdida o retirada. Irreversible; sigue en el histórico.

        Args:
            ejemplar: Copia del catálogo.

        Returns:
            La copia dada de baja.

        Raises:
            TypeError: Si `ejemplar` no es un Ejemplar.
            NoEncontrado: Si la copia no está en el catálogo.
            ReglaIncumplida: Si ya está de baja, prestada o apartada para un socio.
        """
        self._comprobar_ejemplar(ejemplar)
        if ejemplar.de_baja:
            raise ReglaIncumplida(f"{ejemplar} ya está dado de baja")
        # Primero se cierra lo pendiente: así el préstamo o el aviso no quedan colgados.
        if self._uow.prestamos.activo_de(ejemplar.codigo_barras) is not None:
            raise ReglaIncumplida(f"{ejemplar} está prestado: regístralo como devuelto antes de darlo de baja")
        aviso = self._uow.avisos.de_ejemplar(ejemplar.codigo_barras)
        if aviso is not None:
            raise ReglaIncumplida(f"{ejemplar} está apartado para {aviso.socio.nombre_completo}")
        with self._uow:
            ejemplar.dar_de_baja()
        return ejemplar

    def situacion(self, ejemplar: Ejemplar) -> SituacionEjemplar:
        """Dónde está una copia ahora mismo (lo que ve quien la busca en el catálogo).

        Args:
            ejemplar: Copia del catálogo.

        Returns:
            Su situación. La baja manda sobre todo; después, prestado o apartado; después,
            si solo se consulta en sala o está dañada.

        Raises:
            TypeError: Si `ejemplar` no es un Ejemplar.
            NoEncontrado: Si la copia no está en el catálogo.
        """
        self._comprobar_ejemplar(ejemplar)
        codigo = ejemplar.codigo_barras
        if ejemplar.de_baja:
            return SituacionEjemplar.BAJA
        if self._uow.prestamos.activo_de(codigo) is not None:
            return SituacionEjemplar.PRESTADO
        if self._uow.avisos.de_ejemplar(codigo) is not None:
            return SituacionEjemplar.APARTADO
        if ejemplar.solo_sala:
            return SituacionEjemplar.SOLO_SALA
        if ejemplar.estado_fisico is EstadoFisico.DANADO:
            return SituacionEjemplar.EN_REPARACION
        return SituacionEjemplar.DISPONIBLE

    def ejemplares_de(self, obra: Obra) -> tuple[Ejemplar, ...]:
        """Lista todas las copias de una obra, prestables o no.

        Args:
            obra: Obra del catálogo.

        Returns:
            Sus copias, en orden de alta.

        Raises:
            TypeError: Si `obra` no es una Obra.
            ValueError: Si la obra no está en el catálogo.
        """
        self._comprobar_obra(obra)
        return self._uow.ejemplares.de_obra(obra.id_guardado)

    def disponibles(self, obra: Obra) -> tuple[Ejemplar, ...]:
        """Lista las copias que se pueden llevar ahora mismo.

        Args:
            obra: Obra del catálogo.

        Returns:
            Copias prestables que no están prestadas ni apartadas.

        Raises:
            TypeError: Si `obra` no es una Obra.
            ValueError: Si la obra no está en el catálogo.
        """
        return tuple(e for e in self.ejemplares_de(obra) if e.prestable and not self._ocupado(e.codigo_barras))

    # --- socios ---
    def registrar_socio(self, socio: Socio) -> None:
        """Inscribe a un socio.

        Args:
            socio: Socio a inscribir.

        Raises:
            TypeError: Si `socio` no es un Socio.
            ValueError: Si ya está registrado o ya hay un socio con su documento.
            ReglaIncumplida: Si es menor de 14 años y no trae tutor (art. 7 LOPDGDD) o está anonimizado.
        """
        validar_tipo(socio, Socio, "El socio")
        if socio.id is not None:
            raise Duplicado(f"{socio.nombre_completo} ya está registrado")
        if socio.anonimizado:
            raise ReglaIncumplida("No se inscribe a un socio anonimizado")
        if socio.necesita_tutor():
            raise ReglaIncumplida(
                f"{socio.nombre_completo} tiene menos de 14 años: hacen falta los datos de su "
                "madre, padre o tutor legal"
            )
        # El documento identifica a la persona: no puede tener dos carnets.
        if socio.documento is not None and self._uow.socios.por_documento(socio.documento) is not None:
            raise Duplicado(f"Ya hay un socio con el documento {socio.documento}")
        with self._uow:
            self._uow.socios.agregar(socio)

    @property
    def socios(self) -> tuple[Socio, ...]:
        """Socios registrados, en orden de alta."""
        return self._uow.socios.todos()

    def obtener_socio(self, id_socio: int) -> Socio:
        """Busca un socio por su id (su número de carnet).

        Args:
            id_socio: Id del socio.

        Returns:
            El socio.

        Raises:
            NoEncontrado: Si no hay ningún socio con ese id.
        """
        socio = self._uow.socios.obtener(id_socio)
        if socio is None:
            raise NoEncontrado(f"No existe el socio con id {id_socio}")
        return socio

    def buscar_socio_por_documento(self, documento: str) -> Socio | None:
        """Busca un socio por su DNI o NIE.

        Args:
            documento: DNI o NIE, con o sin guiones ni espacios.

        Returns:
            El socio, o None si no hay ninguno con ese documento.

        Raises:
            TypeError: Si no es texto.
            ValueError: Si no es un DNI o NIE válido.
        """
        return self._uow.socios.por_documento(Documento(documento))

    def modificar_socio(self, socio: Socio, **cambios: Any) -> Socio:
        """Corrige datos del socio o renueva su carnet (ver Socio.CAMPOS_EDITABLES).

        Args:
            socio: Socio registrado.
            **cambios: Campo y valor nuevo (p. ej. ``contacto=...``, ``caducidad_carnet=...``).

        Returns:
            El socio modificado.

        Raises:
            TypeError: Si algún valor no es del tipo esperado.
            NoEncontrado: Si el socio no está registrado.
            ValueError: Si no hay cambios, algún campo no es editable o algún valor no es válido.
            ReglaIncumplida: Si está anonimizado o se quita el tutor a un menor de 14 años.
        """
        self._comprobar_socio(socio)
        if socio.anonimizado:
            raise ReglaIncumplida("Un socio anonimizado no tiene datos que corregir")
        if "tutor" in cambios and cambios["tutor"] is None and socio.tipo() is TipoSocio.INFANTIL:
            raise ReglaIncumplida(f"{socio.nombre_completo} tiene menos de 14 años: no se le puede quitar el tutor")
        with self._uow:
            socio.editar(**cambios)
        return socio

    def suspender_socio(self, socio: Socio, hasta: date, fecha: date | None = None) -> Socio:
        """Suspende a un socio hasta una fecha (incluida).

        Args:
            socio: Socio registrado.
            hasta: Último día de la suspensión; hoy o después.
            fecha: Día de la decisión. Por defecto, hoy en Madrid.

        Returns:
            El socio suspendido.

        Raises:
            TypeError: Si algún argumento no es del tipo esperado.
            NoEncontrado: Si el socio no está registrado.
            ValueError: Si `hasta` ya ha pasado.
            ReglaIncumplida: Si el socio está de baja.
        """
        fecha = fecha_o_hoy(fecha)
        self._comprobar_socio(socio)
        if validar_fecha(hasta, "La fecha de fin de la suspensión") < fecha:
            raise ValueError("La suspensión no puede terminar en el pasado")
        with self._uow:
            socio.suspender(hasta)
        return socio

    def reactivar_socio(self, socio: Socio) -> Socio:
        """Levanta la suspensión de un socio antes de tiempo.

        Args:
            socio: Socio registrado.

        Returns:
            El socio reactivado.

        Raises:
            TypeError: Si `socio` no es un Socio.
            NoEncontrado: Si el socio no está registrado.
            ReglaIncumplida: Si el socio está de baja.
        """
        self._comprobar_socio(socio)
        with self._uow:
            socio.reactivar()
        return socio

    def dar_de_baja_socio(self, socio: Socio, fecha: date | None = None) -> Socio:
        """Da de baja a un socio. Irreversible: sus préstamos y pagos siguen en el histórico.

        Sale de todas las listas de espera, sus copias apartadas pasan al siguiente de
        la cola y su cuenta de acceso queda desactivada. La deuda, si la hay, se conserva.

        Args:
            socio: Socio registrado.
            fecha: Día de la baja. Por defecto, hoy en Madrid.

        Returns:
            El socio dado de baja.

        Raises:
            TypeError: Si algún argumento no es del tipo esperado.
            NoEncontrado: Si el socio no está registrado.
            ReglaIncumplida: Si ya está de baja o tiene préstamos sin devolver.
        """
        fecha = fecha_o_hoy(fecha)
        self._comprobar_socio(socio)
        if socio.estado is EstadoSocio.BAJA:
            raise ReglaIncumplida(f"{socio.nombre_completo} ya figura de baja")
        activos = self.prestamos_activos_de(socio)
        if activos:
            raise ReglaIncumplida(f"{socio.nombre_completo} tiene {len(activos)} préstamos sin devolver")
        with self._uow:
            for id_obra in self._uow.esperas.obras_de(socio.id_guardado):
                self._uow.esperas.quitar(id_obra, socio)
            for aviso in self._uow.avisos.de_socio(socio.id_guardado):
                self._uow.avisos.quitar(aviso.ejemplar.codigo_barras)
                self._ofrecer_al_siguiente(aviso.ejemplar, fecha)
            socio.dar_de_baja(fecha)
            cuenta = self._uow.cuentas.de_socio(socio.id_guardado)
            if cuenta is not None:
                cuenta.desactivar()
        return socio

    # --- estado de los ejemplares ---
    def esta_prestado(self, ejemplar: Ejemplar) -> bool:
        """Indica si una copia está prestada.

        Args:
            ejemplar: Copia del catálogo.

        Returns:
            True si tiene un préstamo abierto.

        Raises:
            TypeError: Si `ejemplar` no es un Ejemplar.
            ValueError: Si la copia no está en el catálogo.
        """
        self._comprobar_ejemplar(ejemplar)
        return self._uow.prestamos.activo_de(ejemplar.codigo_barras) is not None

    def esta_apartado(self, ejemplar: Ejemplar) -> bool:
        """Indica si una copia está apartada para un socio con aviso.

        Args:
            ejemplar: Copia del catálogo.

        Returns:
            True si tiene un aviso de reserva pendiente.

        Raises:
            TypeError: Si `ejemplar` no es un Ejemplar.
            ValueError: Si la copia no está en el catálogo.
        """
        self._comprobar_ejemplar(ejemplar)
        return self._uow.avisos.de_ejemplar(ejemplar.codigo_barras) is not None

    def _ocupado(self, codigo: str) -> bool:
        """True si la copia está prestada o apartada."""
        return self._uow.prestamos.activo_de(codigo) is not None or self._uow.avisos.de_ejemplar(codigo) is not None

    def prestamo_activo(self, ejemplar: Ejemplar) -> Prestamo | None:
        """Busca el préstamo abierto de una copia.

        Args:
            ejemplar: Copia del catálogo.

        Returns:
            El préstamo abierto, o None si la copia no está prestada.

        Raises:
            TypeError: Si `ejemplar` no es un Ejemplar.
            ValueError: Si la copia no está en el catálogo.
        """
        self._comprobar_ejemplar(ejemplar)
        return self._uow.prestamos.activo_de(ejemplar.codigo_barras)

    @property
    def prestamos_activos(self) -> tuple[Prestamo, ...]:
        """Préstamos abiertos."""
        return self._uow.prestamos.activos()

    def condiciones(self, socio: Socio, fecha: date | None = None) -> Condiciones:
        """Condiciones del socio ese día, según la política de la biblioteca.

        Args:
            socio: Socio registrado.
            fecha: Día de la consulta. Por defecto, hoy en Madrid.

        Returns:
            Límite de préstamos y renovaciones.

        Raises:
            TypeError: Si el socio no es un Socio.
            NoEncontrado: Si no está registrado.
        """
        self._comprobar_socio(socio)
        return self._politica.condiciones(socio, fecha_o_hoy(fecha))

    def reservas_de(self, socio: Socio) -> tuple[ReservaDeSocio, ...]:
        """Listas de espera en las que está un socio, con su puesto en cada una.

        Args:
            socio: Socio registrado.

        Returns:
            Una entrada por obra, por título.

        Raises:
            TypeError: Si el socio no es un Socio.
            NoEncontrado: Si no está registrado.
        """
        self._comprobar_socio(socio)
        reservas = []
        for id_obra in self._uow.esperas.obras_de(socio.id_guardado):
            cola = self._uow.esperas.en_cola(id_obra)
            puesto = next(i for i, s in enumerate(cola, 1) if s.id == socio.id)
            reservas.append(ReservaDeSocio(self.obtener_obra(id_obra), puesto, len(cola)))
        return tuple(sorted(reservas, key=lambda r: r.obra.titulo.casefold()))

    def cambiar_contacto(self, socio: Socio, email: str, telefono: str | None) -> Socio:
        """Cambia el email y el teléfono del socio; la dirección se conserva.

        Lo que el socio puede corregir por sí mismo. Nombre, documento, nacimiento y dirección
        se comprueban con el documento en el mostrador (ver modificar_socio).

        Args:
            socio: Socio registrado.
            email: Email de contacto.
            telefono: Teléfono, o None para quitarlo.

        Returns:
            El socio modificado.

        Raises:
            TypeError: Si algún valor no es del tipo esperado.
            NoEncontrado: Si el socio no está registrado.
            ValueError: Si el email o el teléfono no son válidos, o no cambia nada.
        """
        self._comprobar_socio(socio)
        if socio.contacto is None:
            raise ReglaIncumplida("Un socio anonimizado no tiene datos de contacto")
        nuevo = Contacto(email, telefono, socio.contacto.direccion)
        return self.modificar_socio(socio, contacto=nuevo)

    def prestamos_activos_de(self, socio: Socio) -> tuple[Prestamo, ...]:
        """Lista los préstamos abiertos de un socio.

        Args:
            socio: Socio.

        Returns:
            Sus préstamos abiertos; vacío si no tiene.
        """
        return self._uow.prestamos.activos_de(socio.id) if socio.id is not None else ()

    # --- reglas para prestar ---
    def _motivo_para_no_prestar(self, socio: Socio, obra: Obra, fecha: date) -> str | None:
        """Todas las reglas del socio frente a una obra, en un solo sitio.

        Las usan prestar, la lista de espera y aceptar un aviso.
        """
        motivo = socio.motivo_para_no_prestar(fecha)  # baja, suspensión, carnet, multas
        if motivo is not None:
            return motivo
        condiciones = self._politica.condiciones(socio, fecha)
        activos = self.prestamos_activos_de(socio)
        if len(activos) >= condiciones.limite_prestamos:
            return (
                f"{socio.nombre_completo} ya tiene {condiciones.limite_prestamos} préstamos activos "
                f"(límite de {condiciones.motivo})"
            )
        if any(p.obra is obra for p in activos):
            return f"{socio.nombre_completo} ya tiene una copia de '{obra.titulo}'"
        return self._motivo_edad(socio, obra, fecha)

    @staticmethod
    def _motivo_edad(socio: Socio, obra: Obra, fecha: date) -> str | None:
        edad = socio.edad(fecha)
        if edad < obra.edad_minima:
            return f"{socio.nombre_completo} tiene {edad} años y '{obra.titulo}' es para mayores de {obra.edad_minima}"
        return None

    @staticmethod
    def _exigir(motivo: str | None) -> None:
        """Convierte un motivo de rechazo en error (patrón común a prestar, renovar y reservar)."""
        if motivo is not None:
            raise ReglaIncumplida(motivo)

    def _registrar_prestamo(self, socio: Socio, ejemplar: Ejemplar, fecha: date, desde_lista: bool = False) -> Prestamo:
        """Único punto que modifica el estado al prestar (ya validado)."""
        prestamo = Prestamo(ejemplar, socio, fecha, desde_lista=desde_lista)
        self._uow.prestamos.agregar(prestamo)
        return prestamo

    def prestar(self, socio: Socio, ejemplar: Ejemplar, fecha: date | None = None) -> Prestamo:
        """Presta una copia concreta. Todas las reglas se comprueban antes de modificar nada.

        Si la copia está apartada para este socio (le llegó el turno de la lista de espera),
        es la recogida: se cierra el aviso y el préstamo empieza hoy.

        Args:
            socio: Socio registrado.
            ejemplar: Copia del catálogo.
            fecha: Día del préstamo. Por defecto, hoy en Madrid.

        Returns:
            El préstamo creado.

        Raises:
            TypeError: Si algún argumento no es del tipo esperado.
            ValueError: Si el socio o la copia no son de esta biblioteca, la copia no es
                prestable, ya está prestada, se devolvió después de ``fecha``, está
                apartada para otro socio o se le pasó el plazo, o el socio no puede llevársela (baja, suspensión, carnet, multas,
                límite, ya tiene esa obra o edad).
        """
        fecha = fecha_o_hoy(fecha)
        self._comprobar_socio(socio)
        self._comprobar_ejemplar(ejemplar)
        self._exigir(ejemplar.motivo_no_prestable())
        if self._uow.prestamos.activo_de(ejemplar.codigo_barras) is not None:
            raise ReglaIncumplida(f"{ejemplar} ya está prestado: usa reservar()")
        devuelta = self._uow.prestamos.ultima_devolucion(ejemplar.codigo_barras)
        if devuelta is not None and fecha < devuelta:
            raise ReglaIncumplida(
                f"{ejemplar} se devolvió el {devuelta:%d/%m/%Y}: no se puede prestar con un día anterior"
            )
        aviso = self._uow.avisos.de_ejemplar(ejemplar.codigo_barras)
        if aviso is not None and aviso.socio is not socio:
            raise ReglaIncumplida(
                f"{ejemplar} está apartado para {aviso.socio.nombre_completo} hasta el {aviso.fecha_limite:%d/%m/%Y}"
            )
        if aviso is not None and aviso.caducado(fecha):
            raise ReglaIncumplida(
                f"El plazo de {ejemplar} para {socio.nombre_completo} acabó el {aviso.fecha_limite:%d/%m/%Y}"
            )
        self._exigir(self._motivo_para_no_prestar(socio, ejemplar.obra, fecha))
        with self._uow:
            if aviso is not None:
                # Se la lleva quien la tenía apartada: aceptada y recogida a la vez si aún no había aceptado.
                self._uow.avisos.quitar(ejemplar.codigo_barras)
            prestamo = self._registrar_prestamo(socio, ejemplar, fecha, desde_lista=aviso is not None)
            if aviso is not None:
                self._sumar_puntos(MotivoPuntos.RESERVA, prestamo, fecha)
            revisar_ruta(self._uow, socio, fecha)
            return prestamo

    # --- renovar (cuántas veces lo deciden las condiciones del socio) ---
    def renovar(self, ejemplar: Ejemplar, fecha: date | None = None) -> Prestamo:
        """Suma otro plazo al préstamo abierto de esa copia, si le quedan renovaciones.

        Args:
            ejemplar: Copia prestada.
            fecha: Día de la renovación. Por defecto, hoy en Madrid.

        Returns:
            El préstamo con la nueva fecha límite.

        Raises:
            TypeError: Si algún argumento no es del tipo esperado.
            ValueError: Si la copia no está prestada, su obra tiene lista de espera, el
                socio tiene impedimentos o el préstamo agotó sus renovaciones o ha vencido.
        """
        fecha = fecha_o_hoy(fecha)
        self._comprobar_ejemplar(ejemplar)
        prestamo = self._uow.prestamos.activo_de(ejemplar.codigo_barras)
        if prestamo is None:
            raise ReglaIncumplida(f"{ejemplar} no está prestado")
        self._exigir(self.motivo_para_no_renovar(prestamo, fecha))
        permitidas = self._politica.condiciones(prestamo.socio, fecha).renovaciones
        with self._uow:
            prestamo.renovar(fecha, permitidas)  # Valida (cerrado, agotadas, vencido) antes de modificar.
        return prestamo

    def motivo_para_no_renovar(self, prestamo: Prestamo, fecha: date | None = None) -> str | None:
        """Por qué no se puede renovar un préstamo ahora (para explicarlo antes de intentarlo).

        Args:
            prestamo: Préstamo.
            fecha: Día de la consulta. Por defecto, hoy en Madrid.

        Returns:
            El motivo, o None si se puede renovar.

        Raises:
            TypeError: Si el préstamo no es un Prestamo.
        """
        validar_tipo(prestamo, Prestamo, "El préstamo")
        fecha = fecha_o_hoy(fecha)
        try:
            # cerrado, sin renovaciones o agotadas, vencido
            prestamo.validar_renovacion(fecha, self._politica.condiciones(prestamo.socio, fecha).renovaciones)
        except ValueError as error:
            return str(error)
        # Decisión: si alguien espera la obra, renovar le quitaría el turno.
        if self._uow.esperas.en_cola(prestamo.ejemplar.obra.id_guardado):
            return f"'{prestamo.ejemplar.obra.titulo}' tiene socios en lista de espera"
        # Mismas reglas del socio que al pedir (baja, suspensión, carnet, multas).
        return prestamo.socio.motivo_para_no_prestar(fecha)

    # --- lista de espera por obra, con aviso ---
    def reservar(self, socio: Socio, obra: Obra, fecha: date | None = None) -> int:
        """Pone al socio en la lista de espera de una obra sin copias libres.

        Args:
            socio: Socio registrado.
            obra: Obra del catálogo.
            fecha: Día de la reserva (para comprobar la edad). Por defecto, hoy en Madrid.

        Returns:
            Posición en la cola, desde 1.

        Raises:
            TypeError: Si algún argumento no es del tipo esperado.
            ValueError: Si el socio u obra no son de esta biblioteca, la obra no tiene
                copias prestables o tiene alguna libre, el socio ya tiene o tiene apartada
                una copia, no llega a la edad mínima o ya está en la cola.
        """
        fecha = fecha_o_hoy(fecha)
        self._comprobar_socio(socio)
        self._comprobar_obra(obra)
        if not any(e.prestable for e in self.ejemplares_de(obra)):
            raise ReglaIncumplida(f"'{obra.titulo}' no tiene ejemplares para préstamo")
        if self.disponibles(obra):
            raise ReglaIncumplida(f"'{obra.titulo}' tiene copias disponibles: préstala directamente")
        if any(p.obra is obra for p in self.prestamos_activos_de(socio)):
            raise ReglaIncumplida(f"{socio.nombre_completo} ya tiene una copia de '{obra.titulo}'")
        if any(a.ejemplar.obra is obra for a in self._uow.avisos.de_socio(socio.id_guardado)):
            raise ReglaIncumplida(f"{socio.nombre_completo} ya tiene una copia de '{obra.titulo}' apartada")
        # La edad no cambia esperando unos días: mejor avisar ya que dejarle en una cola inútil.
        self._exigir(self._motivo_edad(socio, obra, fecha))
        if socio in self._uow.esperas.en_cola(obra.id_guardado):
            raise ReglaIncumplida(f"{socio.nombre_completo} ya está en la lista de espera de '{obra.titulo}'")
        with self._uow:
            return self._uow.esperas.poner(obra.id_guardado, socio)

    def cancelar_reserva(self, socio: Socio, obra: Obra) -> None:
        """Saca al socio de la lista de espera antes de que le llegue el turno.

        Args:
            socio: Socio registrado.
            obra: Obra del catálogo.

        Raises:
            TypeError: Si algún argumento no es del tipo esperado.
            ValueError: Si el socio u obra no son de esta biblioteca o el socio no está
                en la cola.
        """
        self._comprobar_socio(socio)
        self._comprobar_obra(obra)
        if socio not in self._uow.esperas.en_cola(obra.id_guardado):
            raise ReglaIncumplida(f"{socio.nombre_completo} no está en la lista de espera de '{obra.titulo}'")
        with self._uow:
            self._uow.esperas.quitar(obra.id_guardado, socio)

    def lista_espera(self, obra: Obra) -> tuple[Socio, ...]:
        """Muestra la lista de espera de una obra.

        Args:
            obra: Obra del catálogo.

        Returns:
            Socios en espera, el primero es el siguiente en recibir copia.

        Raises:
            TypeError: Si `obra` no es una Obra.
            ValueError: Si la obra no está en el catálogo.
        """
        self._comprobar_obra(obra)
        return self._uow.esperas.en_cola(obra.id_guardado)

    @property
    def avisos(self) -> tuple[AvisoReserva, ...]:
        """Todos los avisos pendientes de decisión."""
        return self._uow.avisos.todos()

    def avisos_por_caducidad(self) -> tuple[AvisoReserva, ...]:
        """Avisos pendientes, primero los que caducan antes."""
        return informes.por_caducidad(self._uow.avisos.todos())

    def avisos_de(self, socio: Socio) -> tuple[AvisoReserva, ...]:
        """Lista los avisos que hay que notificar a un socio.

        La capa de presentación decide cómo (pantalla, email...).

        Args:
            socio: Socio registrado.

        Returns:
            Sus avisos pendientes.

        Raises:
            TypeError: Si `socio` no es un Socio.
            ValueError: Si el socio no está registrado.
        """
        self._comprobar_socio(socio)
        return self._uow.avisos.de_socio(socio.id_guardado)

    def aviso_de_ejemplar(self, ejemplar: Ejemplar) -> AvisoReserva:
        """Busca el aviso pendiente de una copia apartada.

        Args:
            ejemplar: Copia del catálogo.

        Returns:
            El aviso.

        Raises:
            TypeError: Si `ejemplar` no es un Ejemplar.
            NoEncontrado: Si la copia no está en el catálogo o no está apartada.
        """
        self._comprobar_ejemplar(ejemplar)
        aviso = self._uow.avisos.de_ejemplar(ejemplar.codigo_barras)
        if aviso is None:
            raise NoEncontrado(f"{ejemplar} no está apartado para nadie")
        return aviso

    def _aviso_de(self, socio: Socio, ejemplar: Ejemplar, fecha: date) -> AvisoReserva:
        """Valida que el socio tiene un aviso para esa copia y que la fecha es posterior."""
        self._comprobar_socio(socio)
        self._comprobar_ejemplar(ejemplar)
        aviso = self._uow.avisos.de_ejemplar(ejemplar.codigo_barras)
        if aviso is None or aviso.socio is not socio:
            raise ReglaIncumplida(f"{socio.nombre_completo} no tiene {ejemplar} apartado")
        if fecha < aviso.fecha:
            raise ReglaIncumplida("La decisión no puede ser anterior al aviso")
        return aviso

    def aceptar_reserva(self, socio: Socio, ejemplar: Ejemplar, fecha: date | None = None) -> AvisoReserva:
        """El socio dice que quiere la copia apartada: se le guarda para que la recoja.

        No es un préstamo: el préstamo empieza cuando el mostrador se la entrega (``prestar``).
        Puede aceptar aunque tenga algún impedimento; tendrá que resolverlo para recogerla.

        Args:
            socio: Socio con el aviso.
            ejemplar: Copia apartada.
            fecha: Día de la decisión. Por defecto, hoy en Madrid.

        Returns:
            El aviso aceptado, con la fecha límite para recogerla.

        Raises:
            TypeError: Si algún argumento no es del tipo esperado.
            ValueError: Si no hay aviso para ese socio y copia, la fecha es anterior al
                aviso, ya lo aceptó o se le pasó el plazo.
        """
        fecha = fecha_o_hoy(fecha)
        aviso = self._aviso_de(socio, ejemplar, fecha)
        # Su nivel puede darle días extra para recogerla (si no tiene impedimentos).
        dias = self.plazos_reserva.dias_para_recoger + self._politica.condiciones(socio, fecha).dias_extra_recoger
        aceptado = aviso.aceptar(fecha, dias)  # Valida antes de tocar nada.
        with self._uow:
            self._uow.avisos.quitar(ejemplar.codigo_barras)
            self._uow.avisos.agregar(aceptado)
        return aceptado

    def impedimento_para_recoger(self, aviso: AvisoReserva, fecha: date | None = None) -> str | None:
        """Por qué el socio no podría llevarse hoy la copia apartada (multas, límite...).

        Args:
            aviso: Aviso pendiente.
            fecha: Día de la consulta. Por defecto, hoy en Madrid.

        Returns:
            El motivo, o None si puede recogerla.

        Raises:
            TypeError: Si `aviso` no es un AvisoReserva o la fecha no es una fecha.
        """
        validar_tipo(aviso, AvisoReserva, "El aviso")
        return self._motivo_para_no_prestar(aviso.socio, aviso.ejemplar.obra, fecha_o_hoy(fecha))

    @property
    def plazos_reserva(self) -> AjustesReservas:
        """Días para aceptar y para recoger una copia apartada (datos de la biblioteca)."""
        return self._uow.avisos.ajustes()

    def cambiar_plazos_reserva(self, **cambios: int) -> AjustesReservas:
        """Cambia los plazos de la lista de espera. Los avisos ya dados conservan los suyos.

        Args:
            **cambios: ``dias_para_aceptar`` y/o ``dias_para_recoger``.

        Returns:
            Los plazos nuevos.

        Raises:
            TypeError: Si algún valor no es un entero.
            ValueError: Si no hay cambios, algún campo no existe o un plazo no está entre 1 y 14.
        """
        with self._uow:
            ajustes = self._uow.avisos.ajustes()
            ajustes.editar(**cambios)
        return ajustes

    def renunciar_reserva(self, socio: Socio, ejemplar: Ejemplar, fecha: date | None = None) -> None:
        """El socio renuncia al aviso: la copia pasa al siguiente de la cola.

        Args:
            socio: Socio con el aviso.
            ejemplar: Copia apartada.
            fecha: Día de la decisión. Por defecto, hoy en Madrid.

        Raises:
            TypeError: Si algún argumento no es del tipo esperado.
            ValueError: Si no hay aviso para ese socio y copia o la fecha es anterior
                al aviso.
        """
        fecha = fecha_o_hoy(fecha)
        self._aviso_de(socio, ejemplar, fecha)
        with self._uow:
            self._uow.avisos.quitar(ejemplar.codigo_barras)
            self._ofrecer_al_siguiente(ejemplar, fecha)

    def liberar_avisos_caducados(self, fecha: date | None = None) -> tuple[AvisoReserva, ...]:
        """Retira los avisos caducados y pasa cada copia al siguiente de la cola.

        Pensado para lanzarse una vez al día como tarea programada.

        Args:
            fecha: Día de referencia. Por defecto, hoy en Madrid.

        Returns:
            Los avisos retirados.

        Raises:
            TypeError: Si `fecha` no es una fecha.
        """
        fecha = fecha_o_hoy(fecha)
        caducados = tuple(a for a in self._uow.avisos.todos() if a.caducado(fecha))
        with self._uow:
            for aviso in caducados:
                self._uow.avisos.quitar(aviso.ejemplar.codigo_barras)
                self._ofrecer_al_siguiente(aviso.ejemplar, fecha)
        return caducados

    def _ofrecer_al_siguiente(self, ejemplar: Ejemplar, fecha: date) -> None:
        """Aparta la copia libre para el primero de la cola de su obra. Sin cola, queda disponible.

        Decisión: nunca se presta sola. El socio puede no enterarse a tiempo y el plazo del
        préstamo correría con el libro en la estantería: se le aparta y decide en sus días.
        """
        socio = self._uow.esperas.sacar_primero(ejemplar.obra.id_guardado)
        if socio is None:
            return
        dias = self._uow.avisos.ajustes().dias_para_aceptar
        self._uow.avisos.agregar(AvisoReserva(ejemplar, socio, fecha, dias_para_aceptar=dias))

    # --- devoluciones ---
    def devolver(self, ejemplar: Ejemplar, fecha: date | None = None, estado: EstadoFisico | None = None) -> Prestamo:
        """Cierra el préstamo, carga el cargo al socio y actualiza el estado de la copia.

        Si vuelve dañada se cobra su valor de reposición y no se ofrece a la cola hasta
        que se repare. Si no, pasa al primero de la lista de espera, si lo hay.

        Args:
            ejemplar: Copia que se devuelve.
            fecha: Día de la devolución. Por defecto, hoy en Madrid.
            estado: Estado con el que vuelve. None si no cambia.

        Returns:
            El préstamo cerrado, con su cargo.

        Raises:
            TypeError: Si algún argumento no es del tipo esperado.
            ValueError: Si la copia no es del catálogo o no estaba prestada, la fecha es
                anterior a la salida o el estado es mejor que con el que salió.
        """
        fecha = fecha_o_hoy(fecha)
        self._comprobar_ejemplar(ejemplar)
        prestamo = self._uow.prestamos.activo_de(ejemplar.codigo_barras)
        if prestamo is None:
            raise ReglaIncumplida(f"{ejemplar} no estaba prestado")
        prestamo.validar_cierre(fecha, estado)  # Valida antes de tocar nada: atomicidad.
        with self._uow:
            cargo = prestamo.cerrar(fecha, estado)
            if estado is not None:
                ejemplar.estado_fisico = estado
            if cargo > 0:
                prestamo.socio.cargar_multa(cargo)
            elif prestamo.retraso() == 0:
                self._sumar_puntos(MotivoPuntos.DEVOLUCION, prestamo, fecha)
            if ejemplar.prestable:
                self._ofrecer_al_siguiente(ejemplar, fecha)
            revisar_ruta(self._uow, prestamo.socio, fecha)
        return prestamo

    # --- plan de fidelidad ---
    def _sumar_puntos(self, motivo: MotivoPuntos, prestamo: Prestamo, fecha: date) -> None:
        """Apunta los puntos de uso de un préstamo, dentro de la transacción que los produce."""
        puntos = self._uow.fidelidad.ajustes().puntos_por(motivo)
        if puntos > 0:  # 0 = la biblioteca no da puntos por ese motivo.
            self._uow.fidelidad.agregar(MovimientoPuntos(prestamo.socio, fecha, motivo, puntos, prestamo))

    def _puntuacion(self, socio: Socio, fecha: date) -> Puntuacion:
        """Puntuación sin comprobaciones (la usa la política de condiciones)."""
        ajustes = self._uow.fidelidad.ajustes()
        return ajustes.puntuacion(
            socio, self._uow.fidelidad.de_socio(socio.id_guardado, ajustes.inicio_uso(fecha)), fecha
        )

    def puntuacion(self, socio: Socio, fecha: date | None = None) -> Puntuacion:
        """Puntuación y nivel del socio en el plan de fidelidad: antigüedad más uso reciente.

        Args:
            socio: Socio registrado.
            fecha: Día del cálculo. Por defecto, hoy en Madrid.

        Returns:
            Su puntuación, nivel, siguiente nivel y sellos por años.

        Raises:
            TypeError: Si el socio no es un Socio.
            NoEncontrado: Si no está registrado.
        """
        self._comprobar_socio(socio)
        return self._puntuacion(socio, fecha_o_hoy(fecha))

    def movimientos_de(self, socio: Socio, desde: date | None = None) -> tuple[MovimientoPuntos, ...]:
        """Apuntes de puntos de uso del socio.

        Args:
            socio: Socio registrado.
            desde: Solo los de ese día en adelante. None = todos.

        Returns:
            Sus apuntes, del más antiguo al más reciente.

        Raises:
            TypeError: Si el socio no es un Socio o `desde` no es una fecha.
            NoEncontrado: Si no está registrado.
        """
        self._comprobar_socio(socio)
        desde = validar_opcional(desde, validar_fecha, "La fecha")
        return self._uow.fidelidad.de_socio(socio.id_guardado, desde)

    @property
    def ajustes_fidelidad(self) -> AjustesFidelidad:
        """Reglas del plan de fidelidad: puntos, topes y niveles (datos de la biblioteca)."""
        return self._uow.fidelidad.ajustes()

    def cambiar_fidelidad(self, **cambios: Any) -> AjustesFidelidad:
        """Cambia las reglas del plan de fidelidad. Se aplican al momento a todos los socios.

        Los apuntes ya hechos conservan sus puntos; las nuevas cantidades valen para los siguientes.

        Args:
            **cambios: Cualquier campo de ``AjustesFidelidad.CAMPOS_EDITABLES``.

        Returns:
            Las reglas nuevas.

        Raises:
            TypeError: Si algún valor no es del tipo esperado.
            ValueError: Si no hay cambios, algún campo no existe o algún valor no es válido.
            ReglaIncumplida: Si los meses de uso superan los de historial que se conservan.
        """
        historial = self._uow.privacidad.ajustes().meses_historial
        meses_uso = cambios.get("meses_uso")
        if isinstance(meses_uso, int) and historial is not None and meses_uso > historial:
            raise ReglaIncumplida(
                f"El historial de préstamos solo se conserva {historial} meses (Privacidad): el uso no puede contar más"
            )
        with self._uow:
            ajustes = self._uow.fidelidad.ajustes()
            ajustes.editar(**cambios)
        return ajustes

    @property
    def historico(self) -> Historico:
        """Foto inmutable de todos los préstamos: iterable y ordenable por retraso."""
        return Historico(self._uow.prestamos.todos())

    # --- pagos ---
    def pagar_multa(
        self, socio: Socio, importe: Decimal, fecha: date | None = None, concepto: str = "Multas por retraso"
    ) -> Pago:
        """Cobra un pago (total o parcial) de la deuda del socio y guarda el recibo.

        Args:
            socio: Socio registrado.
            importe: Cantidad pagada.
            fecha: Día del pago. Por defecto, hoy en Madrid.
            concepto: Texto del recibo.

        Returns:
            El recibo.

        Raises:
            TypeError: Si algún argumento no es del tipo esperado.
            ValueError: Si el socio no está registrado, el importe es 0 o supera la
                deuda, o el concepto está vacío.
        """
        fecha = fecha_o_hoy(fecha)
        self._comprobar_socio(socio)
        importe = socio.comprobar_abono(importe)  # Valida sin aplicar: atomicidad.
        pago = Pago(socio, importe, fecha, concepto)
        with self._uow:
            socio.abonar(importe)
            self._uow.pagos.agregar(pago)
        return pago

    @property
    def pagos(self) -> tuple[Pago, ...]:
        """Recibos de todos los pagos, en orden."""
        return self._uow.pagos.todos()

    def pagos_de(self, socio: Socio) -> tuple[Pago, ...]:
        """Lista los recibos de un socio.

        Args:
            socio: Socio registrado.

        Returns:
            Sus recibos, en orden.

        Raises:
            TypeError: Si `socio` no es un Socio.
            ValueError: Si el socio no está registrado.
        """
        self._comprobar_socio(socio)
        return self._uow.pagos.de_socio(socio.id_guardado)

    # --- listados por páginas ---
    @staticmethod
    def _paginar(
        desde: int, limite: int, cargar: Callable[[int, int], tuple[T, ...]], contar: Callable[[], int]
    ) -> Pagina[T]:
        """Valida la página y la pide al almacén (patrón común a todos los listados)."""
        desde, limite = validar_pagina(desde, limite)
        return Pagina(cargar(desde, limite), contar(), desde, limite)

    def pagina_obras(self, desde: int = 0, limite: int = LIMITE_POR_DEFECTO) -> Pagina[Obra]:
        """Una página del catálogo, en orden de alta.

        Args:
            desde: Cuántas obras saltar.
            limite: Tamaño de la página (máximo paginacion.LIMITE_MAXIMO).

        Returns:
            La página.

        Raises:
            TypeError: Si `desde` o `limite` no son enteros.
            ValueError: Si están fuera de rango.
        """
        return self._paginar(desde, limite, self._uow.obras.todas, self._uow.obras.contar)

    def filtrar_obras(self, filtro: FiltroObras, desde: int = 0, limite: int = LIMITE_POR_DEFECTO) -> Pagina[Obra]:
        """Una página del catálogo filtrado: texto, tipo, solo disponibles y orden.

        Args:
            filtro: Criterios; el texto se limpia de espacios y no puede quedar vacío.
            desde: Cuántas obras saltar.
            limite: Tamaño de la página.

        Returns:
            La página de resultados.

        Raises:
            TypeError: Si algún argumento no es del tipo esperado.
            ValueError: Si el texto está vacío, el tipo no existe o la página está fuera de rango.
        """
        validar_tipo(filtro, FiltroObras, "El filtro")
        if filtro.texto is not None:
            filtro = replace(filtro, texto=validar_texto(filtro.texto, "El texto a buscar"))
        validar_tipo(filtro.en, CampoBusqueda, "El campo de búsqueda")
        if filtro.tipo is not None and filtro.tipo not in TIPOS_OBRA:
            raise ValueError(f"Tipo de obra desconocido: {filtro.tipo} (usa {', '.join(TIPOS_OBRA)})")
        return self._paginar(
            desde,
            limite,
            lambda d, n: self._uow.obras.filtrar(filtro, d, n),
            lambda: self._uow.obras.contar_filtradas(filtro),
        )

    def pagina_socios(self, desde: int = 0, limite: int = LIMITE_POR_DEFECTO) -> Pagina[Socio]:
        """Una página de socios, en orden de alta.

        Args:
            desde: Cuántos saltar.
            limite: Tamaño de la página.

        Returns:
            La página.

        Raises:
            TypeError: Si `desde` o `limite` no son enteros.
            ValueError: Si están fuera de rango.
        """
        return self._paginar(desde, limite, self._uow.socios.todos, self._uow.socios.contar)

    def pagina_prestamos(
        self, desde: int = 0, limite: int = LIMITE_POR_DEFECTO, *, solo_activos: bool = False
    ) -> Pagina[Prestamo]:
        """Una página de préstamos en orden de alta: el histórico completo o solo los abiertos.

        Args:
            desde: Cuántos saltar.
            limite: Tamaño de la página.
            solo_activos: True para ver solo los que siguen sin devolver.

        Returns:
            La página.

        Raises:
            TypeError: Si `desde` o `limite` no son enteros.
            ValueError: Si están fuera de rango.
        """
        if solo_activos:
            # Los abiertos no pasan del número de copias: se recortan aquí sin coste.
            activos = self._uow.prestamos.activos()
            return self._paginar(desde, limite, lambda d, n: activos[d : d + n], lambda: len(activos))
        return self._paginar(desde, limite, self._uow.prestamos.todos, self._uow.prestamos.contar)

    def prestamos_de(self, socio: Socio) -> tuple[Prestamo, ...]:
        """Lista todos los préstamos de un socio, abiertos y cerrados.

        Args:
            socio: Socio registrado.

        Returns:
            Sus préstamos, en orden de alta.

        Raises:
            TypeError: Si `socio` no es un Socio.
            NoEncontrado: Si el socio no está registrado.
        """
        self._comprobar_socio(socio)
        return self._uow.prestamos.de_socio(socio.id_guardado)

    # --- informes en datos (para la API u otros formatos) ---
    def prestados_por_vencimiento(self) -> tuple[Prestamo, ...]:
        """Préstamos abiertos, primero los que vencen antes."""
        return informes.por_vencimiento(self._uow.prestamos.activos())

    def deudores(self) -> tuple[Socio, ...]:
        """Socios con deuda, de mayor a menor."""
        return informes.deudores(self._uow.socios.todos())

    def resumen_cargos(self) -> tuple[Decimal, Decimal]:
        """Cargos generados (pagados o no) y total cobrado.

        Returns:
            Tupla (cargos, cobrado) en euros.
        """
        return informes.multa_total(self._uow.prestamos.todos()), informes.total_cobrado(self._uow.pagos.todos())

    # --- informes: delegan en informes.py y devuelven texto ---
    def multa_total_acumulada(self) -> Decimal:
        """Suma todos los cargos generados, pagados o no.

        Returns:
            Total en euros.
        """
        return informes.multa_total(self._uow.prestamos.todos())

    def informe_prestados(self) -> str:
        """Informe de copias prestadas.

        Returns:
            Texto del informe.
        """
        return informes.informe_prestados(self._uow.prestamos.activos())

    def informe_deudores(self) -> str:
        """Informe de socios con deuda.

        Returns:
            Texto del informe.
        """
        return informes.informe_deudores(self._uow.socios.todos())

    def informe_avisos(self) -> str:
        """Informe de avisos de reserva pendientes.

        Returns:
            Texto del informe.
        """
        return informes.informe_avisos(self._uow.avisos.todos())

    def informe_multa_total(self) -> str:
        """Resumen de cargos generados y cobrados.

        Returns:
            Texto del informe.
        """
        return informes.informe_multa_total(self._uow.prestamos.todos(), self._uow.pagos.todos())

    def informe_completo(self) -> str:
        """Une todos los informes bajo una cabecera con el nombre de la biblioteca.

        Returns:
            Texto del informe.
        """
        return "\n\n".join(
            (
                f"=== {self.nombre} ({self.municipio}) ===",
                self.informe_prestados(),
                self.informe_avisos(),
                self.informe_deudores(),
                self.informe_multa_total(),
            )
        )

    def __str__(self) -> str:
        return (
            f"{self.nombre}: {len(self.obras)} obras, {len(self.ejemplares)} ejemplares, "
            f"{len(self.socios)} socios, {len(self.prestamos_activos)} préstamos activos"
        )
