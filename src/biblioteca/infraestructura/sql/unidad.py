"""Unidad de trabajo sobre una base de datos: transacción real y mapa de identidad.

- Transacción: ``with uow:`` abre (o se une a) una transacción; al salir sin error hace
  COMMIT y con error ROLLBACK. Los bloques anidados forman parte del más externo.
- Mapa de identidad: cada fila se carga como un único objeto mientras dure la unidad de
  trabajo, así "el mismo socio" es siempre el mismo objeto.
- Seguimiento de cambios: al confirmar (y antes de cada consulta) se comparan los objetos
  cargados con cómo se guardaron y se escriben solo los que cambiaron.
"""

from __future__ import annotations

from types import TracebackType
from typing import Any, Callable, Hashable

from sqlalchemy import Connection, Engine

from ...dominio.entidad import EntidadConId
from .repositorios import (
    RepositorioActividadesSql,
    RepositorioAuditoriaSql,
    RepositorioAvisosSql,
    RepositorioCodigosAccesoSql,
    RepositorioConfigAvisosSql,
    RepositorioCuentasSql,
    RepositorioEjemplaresSql,
    RepositorioEsperasSql,
    RepositorioFidelidadSql,
    RepositorioNotificacionesSql,
    RepositorioObrasSql,
    RepositorioPagosSql,
    RepositorioPrestamosSql,
    RepositorioPrivacidadSql,
    RepositorioSeccionesSql,
    RepositorioSociosSql,
    RepositorioSuscripcionesPushSql,
    RepositorioTemporadasSql,
    _RepositorioSql,
)

Clave = tuple[str, Hashable]


class UnidadDeTrabajoSql:
    """Unidad de trabajo sobre SQLAlchemy Core.

    Args:
        motor: Motor de SQLAlchemy (ver conexion.crear_motor).
    """

    def __init__(self, motor: Engine) -> None:
        self._motor = motor
        self._conexion: Connection | None = None
        self._profundidad = 0
        self._objetos: dict[Clave, Any] = {}
        self._fotos: dict[Clave, Any] = {}  # Cómo está guardado cada objeto que puede cambiar.
        self._nuevos: list[Clave] = []  # Altas de la transacción abierta (se olvidan al deshacer).
        self.obras = RepositorioObrasSql(self)
        self.secciones = RepositorioSeccionesSql(self)
        self.ejemplares = RepositorioEjemplaresSql(self)
        self.socios = RepositorioSociosSql(self)
        self.prestamos = RepositorioPrestamosSql(self)
        self.esperas = RepositorioEsperasSql(self)
        self.avisos = RepositorioAvisosSql(self)
        self.pagos = RepositorioPagosSql(self)
        self.fidelidad = RepositorioFidelidadSql(self)
        self.actividades = RepositorioActividadesSql(self)
        self.temporadas = RepositorioTemporadasSql(self)
        self.cuentas = RepositorioCuentasSql(self)
        self.codigos_acceso = RepositorioCodigosAccesoSql(self)
        self.notificaciones = RepositorioNotificacionesSql(self)
        self.suscripciones_push = RepositorioSuscripcionesPushSql(self)
        self.config_avisos = RepositorioConfigAvisosSql(self)
        self.privacidad = RepositorioPrivacidadSql(self)
        self.auditoria = RepositorioAuditoriaSql(self)
        self._por_tipo: dict[str, _RepositorioSql] = {
            r.TIPO: r
            for r in (
                self.obras,
                self.secciones,
                self.ejemplares,
                self.socios,
                self.prestamos,
                self.avisos,
                self.pagos,
                self.fidelidad,
                self.actividades,
                self.temporadas,
                self.cuentas,
                self.codigos_acceso,
                self.notificaciones,
                self.suscripciones_push,
                self.config_avisos,
                self.privacidad,
            )
        }

    # --- conexión y transacción ---
    @property
    def conexion(self) -> Connection:
        """Conexión abierta (se abre la primera vez que se usa)."""
        if self._conexion is None:
            self._conexion = self._motor.connect()
        return self._conexion

    def __enter__(self) -> UnidadDeTrabajoSql:
        """Ver UnidadDeTrabajo.__enter__."""
        if self._profundidad == 0 and not self.conexion.in_transaction():
            self.conexion.begin()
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
        """Escribe los cambios pendientes y hace COMMIT."""
        self.volcar()
        self.conexion.commit()
        self._nuevos.clear()

    def deshacer(self) -> None:
        """Hace ROLLBACK y olvida los objetos dados de alta en la transacción."""
        self.conexion.rollback()
        for clave in self._nuevos:
            objeto = self._objetos.pop(clave, None)
            self._fotos.pop(clave, None)
            if isinstance(objeto, EntidadConId):
                objeto.quitar_id()  # El alta no llegó a guardarse: el objeto vuelve a "sin guardar".
        self._nuevos.clear()

    def cerrar(self) -> None:
        """Cierra la conexión. Lo pendiente sin confirmar se descarta."""
        if self._conexion is not None:
            self._conexion.close()
            self._conexion = None

    # --- mapa de identidad (lo usan los repositorios) ---
    def buscar(self, tipo: str, clave: Hashable) -> Any | None:
        """Objeto ya cargado, o None.

        Args:
            tipo: Tipo de objeto ("obra", "socio"...).
            clave: Su clave en la base de datos.

        Returns:
            El objeto, o None si no se ha cargado.
        """
        return self._objetos.get((tipo, clave))

    def registrar(self, tipo: str, clave: Hashable, objeto: Any, foto: Any = None, *, nuevo: bool = False) -> Any:
        """Anota un objeto cargado o recién guardado.

        Args:
            tipo: Tipo de objeto.
            clave: Su clave en la base de datos.
            objeto: El objeto.
            foto: Cómo quedó guardado; None si el objeto no cambia nunca.
            nuevo: True si se acaba de dar de alta en esta transacción.

        Returns:
            El objeto.
        """
        self._objetos[(tipo, clave)] = objeto
        if foto is not None:
            self._fotos[(tipo, clave)] = foto
        if nuevo:
            self._nuevos.append((tipo, clave))
        return objeto

    def clave_de(self, tipo: str, objeto: Any) -> Hashable | None:
        """Clave en la base de datos de un objeto cargado (para objetos sin id propio, como un préstamo).

        Args:
            tipo: Tipo de objeto.
            objeto: El objeto.

        Returns:
            Su clave, o None si no está en el mapa.
        """
        return next((clave for (t, clave), o in self._objetos.items() if t == tipo and o is objeto), None)

    def olvidar(self, tipo: str, clave: Hashable) -> None:
        """Quita un objeto del mapa (se ha borrado su fila).

        Args:
            tipo: Tipo de objeto.
            clave: Su clave en la base de datos.
        """
        self._objetos.pop((tipo, clave), None)
        self._fotos.pop((tipo, clave), None)

    def olvidar_donde(self, tipo: str, condicion: Callable[[Any], bool]) -> None:
        """Quita del mapa los objetos de un tipo que cumplen una condición (se han borrado sus filas).

        Args:
            tipo: Tipo de objeto.
            condicion: Recibe el objeto y devuelve True si hay que olvidarlo.
        """
        for (t, clave), objeto in list(self._objetos.items()):
            if t == tipo and condicion(objeto):
                self.olvidar(t, clave)

    def volcar(self) -> None:
        """Escribe en la base de datos los objetos cargados que han cambiado."""
        for (tipo, clave), foto in list(self._fotos.items()):
            repo = self._por_tipo[tipo]
            actual = repo._filas(self._objetos[(tipo, clave)])
            if actual != foto:
                repo._actualizar(clave, foto, actual)
                self._fotos[(tipo, clave)] = actual
