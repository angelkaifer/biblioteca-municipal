"""Préstamo de un ejemplar concreto a un socio.

La multa queda registrada al cerrarse, así el total acumulado sale del histórico y no
se pierde aunque el socio pague. El estado físico al devolver también queda guardado.
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from .ejemplares import Ejemplar, EstadoFisico
from .errores import ReglaIncumplida
from .obras import Obra
from .socios import Socio
from .utilidades import fecha_o_hoy, formatear_euros
from .validaciones import validar_decimal, validar_entero, validar_fecha, validar_opcional, validar_tipo

# Renovaciones que puede llegar a tener un préstamo (la de siempre más las de un nivel de fidelidad).
MAX_RENOVACIONES = 5


class Prestamo:
    """Une ejemplar y socio con sus fechas. Una vez cerrado no cambia.

    El plazo lo fija el tipo de obra en el momento de prestar.

    Args:
        ejemplar: Copia que se presta.
        socio: Socio que se la lleva.
        fecha_salida: Día del préstamo; None para hoy en Madrid.
        desde_lista: True si es la recogida de una copia apartada al llegarle el turno de la
            lista de espera (para informes).

    Raises:
        TypeError: Si algún argumento no es del tipo esperado.
    """

    def __init__(self, ejemplar: Ejemplar, socio: Socio, fecha_salida: date, *, desde_lista: bool = False) -> None:
        self._ejemplar = validar_tipo(ejemplar, Ejemplar, "El ejemplar")
        self._socio = validar_tipo(socio, Socio, "El socio")
        self._fecha_salida = fecha_o_hoy(fecha_salida)
        # El plazo se fija al prestar: si luego cambia la regla, no afecta a préstamos abiertos.
        self._plazo = ejemplar.obra.plazo_prestamo
        self._fecha_limite = self._fecha_salida + timedelta(days=self._plazo)
        self._fecha_devolucion: date | None = None
        self._multa: Decimal | None = None
        self._estado_al_devolver: EstadoFisico | None = None
        self._renovaciones = 0  # Cuántas permite lo deciden las condiciones del socio.
        self._desde_lista = validar_tipo(desde_lista, bool, "Desde la lista")

    @classmethod
    def restaurar(
        cls,
        ejemplar: Ejemplar,
        socio: Socio,
        fecha_salida: date,
        *,
        plazo: int,
        fecha_limite: date,
        renovaciones: int,
        fecha_devolucion: date | None,
        multa: Decimal | None,
        estado_al_devolver: EstadoFisico | None,
        desde_lista: bool = False,
    ) -> Prestamo:
        """Reconstruye un préstamo guardado, con su estado tal como quedó.

        Lo usan los almacenes de datos: el plazo y el cargo se respetan como se fijaron
        entonces, aunque hoy las tarifas sean otras.

        Args:
            ejemplar: Copia prestada.
            socio: Socio del préstamo.
            fecha_salida: Día del préstamo.
            plazo: Días de plazo fijados al prestar.
            fecha_limite: Fecha límite vigente (incluida la renovación).
            renovaciones: Veces que se ha renovado.
            fecha_devolucion: Día de devolución, o None si sigue abierto.
            multa: Cargo fijado al cerrar, o None si sigue abierto.
            estado_al_devolver: Estado al devolver, o None si sigue abierto.
            desde_lista: Si vino de un turno de la lista de espera.

        Returns:
            El préstamo reconstruido.

        Raises:
            TypeError: Si algún dato no es del tipo esperado.
            ValueError: Si los datos no son coherentes (fechas anteriores a la salida,
                renovaciones fuera de 0..5, cargo negativo o datos de cierre incompletos).
        """
        prestamo = cls(ejemplar, socio, fecha_salida, desde_lista=desde_lista)
        plazo = validar_entero(plazo, "El plazo", minimo=1)
        fecha_limite = validar_fecha(fecha_limite, "La fecha límite")
        if fecha_limite < prestamo._fecha_salida:
            raise ValueError("La fecha límite no puede ser anterior a la salida")
        renovaciones = validar_entero(renovaciones, "Las renovaciones", minimo=0, maximo=MAX_RENOVACIONES)
        cierre = (fecha_devolucion, multa, estado_al_devolver)
        if any(dato is None for dato in cierre) and any(dato is not None for dato in cierre):
            raise ValueError("Un préstamo cerrado necesita fecha de devolución, cargo y estado")
        if fecha_devolucion is not None:
            fecha_devolucion = validar_fecha(fecha_devolucion, "La fecha de devolución")
            if fecha_devolucion < prestamo._fecha_salida:
                raise ValueError("La devolución no puede ser anterior a la salida")
            multa = validar_decimal(multa, "El cargo", minimo=Decimal("0"))
            estado_al_devolver = validar_tipo(estado_al_devolver, EstadoFisico, "El estado al devolver")
        prestamo._plazo = plazo
        prestamo._fecha_limite = fecha_limite
        prestamo._renovaciones = renovaciones
        prestamo._fecha_devolucion = fecha_devolucion
        prestamo._multa = multa
        prestamo._estado_al_devolver = estado_al_devolver
        return prestamo

    @property
    def desde_lista(self) -> bool:
        """True si es la recogida de una copia apartada por un turno de la lista de espera."""
        return self._desde_lista

    @property
    def plazo(self) -> int:
        """Días de préstamo fijados al prestar."""
        return self._plazo

    @property
    def ejemplar(self) -> Ejemplar:
        """Copia prestada."""
        return self._ejemplar

    @property
    def obra(self) -> Obra:
        """Obra del ejemplar prestado."""
        return self._ejemplar.obra

    @property
    def socio(self) -> Socio:
        """Socio que tiene el préstamo."""
        return self._socio

    @property
    def fecha_salida(self) -> date:
        """Día en que salió el ejemplar."""
        return self._fecha_salida

    @property
    def fecha_limite(self) -> date:
        """Último día para devolver sin multa; cambia si se renueva."""
        return self._fecha_limite

    @property
    def fecha_devolucion(self) -> date | None:
        """Día de devolución, o None si sigue abierto."""
        return self._fecha_devolucion

    @property
    def multa(self) -> Decimal | None:
        """Cargo fijado al cerrar (multa o reposición), o None si sigue abierto."""
        return self._multa

    @property
    def estado_al_devolver(self) -> EstadoFisico | None:
        """Estado físico al devolverlo, o None si sigue abierto."""
        return self._estado_al_devolver

    @property
    def activo(self) -> bool:
        """True mientras no se haya devuelto."""
        return self._fecha_devolucion is None

    def desligar(self, lector: Socio) -> None:
        """Pasa un préstamo devuelto a un lector anónimo: deja de constar quién lo leyó.

        Args:
            lector: Lector anónimo del tramo de edad que tenía el socio al llevárselo.

        Raises:
            TypeError: Si `lector` no es un Socio.
            ReglaIncumplida: Si el préstamo sigue abierto o `lector` no es un lector anónimo.
        """
        lector = validar_tipo(lector, Socio, "El lector")
        if self.activo:
            raise ReglaIncumplida("Un préstamo sin devolver sigue siendo de su socio")
        if not lector.es_lector_anonimo:
            raise ReglaIncumplida(f"{lector.nombre_completo} no es un lector anónimo")
        self._socio = lector

    @property
    def renovaciones(self) -> int:
        """Veces que se ha renovado (0 si nunca)."""
        return self._renovaciones

    def dias_retraso(self, fecha: date) -> int:
        """Calcula los días de retraso respecto a la fecha límite.

        Args:
            fecha: Día de referencia.

        Returns:
            Días de retraso; 0 si `fecha` no pasa de la fecha límite.
        """
        return max(0, (fecha - self._fecha_limite).days)

    def retraso(self, fecha: date | None = None) -> int:
        """Calcula el retraso del préstamo.

        Args:
            fecha: Día de referencia si sigue abierto. Por defecto, hoy en Madrid.
                Si está cerrado se ignora y se usa la fecha de devolución.

        Returns:
            Días de retraso, 0 o más.

        Raises:
            TypeError: Si `fecha` no es una fecha.
        """
        if self._fecha_devolucion is not None:
            return self.dias_retraso(self._fecha_devolucion)
        return self.dias_retraso(fecha_o_hoy(fecha))

    def _validar_operacion(self, fecha: date, operacion: str) -> None:
        """Regla común a renovar y cerrar: préstamo abierto y fecha no anterior a la salida."""
        if not self.activo:
            raise ReglaIncumplida(f"El préstamo de {self._ejemplar} ya está cerrado")
        if fecha < self._fecha_salida:
            raise ValueError(f"La {operacion} no puede ser anterior a la salida")

    def validar_renovacion(self, fecha: date, permitidas: int) -> None:
        """Comprueba, sin modificar nada, que el préstamo se puede renovar en esa fecha.

        Args:
            fecha: Día de la renovación.
            permitidas: Renovaciones que permiten las condiciones del socio (0 a 5).

        Raises:
            TypeError: Si `permitidas` no es un entero.
            ValueError: Si está cerrado, ya agotó sus renovaciones, ha vencido o `fecha` es
                anterior a la salida.
        """
        permitidas = validar_entero(permitidas, "Las renovaciones permitidas", minimo=0, maximo=MAX_RENOVACIONES)
        self._validar_operacion(fecha, "renovación")
        if permitidas == 0:
            raise ReglaIncumplida(f"Las condiciones de {self._socio.nombre_completo} no permiten renovar")
        if self._renovaciones >= permitidas:
            veces = "una vez" if self._renovaciones == 1 else f"{self._renovaciones} veces"
            raise ReglaIncumplida(f"El préstamo de {self._ejemplar} ya se renovó {veces}, el máximo permitido")
        # Decisión: un préstamo vencido no se renueva; antes hay que devolverlo y pagar.
        if fecha > self._fecha_limite:
            raise ReglaIncumplida(
                f"El préstamo de {self._ejemplar} venció el "
                f"{self._fecha_limite:%d/%m/%Y} y ya no se puede renovar"
            )

    def renovar(self, fecha: date | None = None, permitidas: int = 1) -> date:
        """Suma otro plazo a la fecha límite, si le quedan renovaciones.

        Args:
            fecha: Día de la renovación. Por defecto, hoy en Madrid.
            permitidas: Renovaciones que permiten las condiciones del socio. Por defecto, 1.

        Returns:
            La nueva fecha límite.

        Raises:
            TypeError: Si `fecha` no es una fecha.
            ValueError: Si no se puede renovar (ver `validar_renovacion`).
        """
        fecha = fecha_o_hoy(fecha)
        self.validar_renovacion(fecha, permitidas)
        # Se suma al límite, no a la fecha de renovación: renovar pronto no hace perder días.
        self._fecha_limite += timedelta(days=self._plazo)
        self._renovaciones += 1
        return self._fecha_limite

    def validar_cierre(self, fecha_devolucion: date, estado: EstadoFisico | None = None) -> None:
        """Comprueba, sin modificar nada, que el préstamo se puede cerrar así.

        Args:
            fecha_devolucion: Día de la devolución.
            estado: Estado físico con el que vuelve; None si no cambia.

        Raises:
            TypeError: Si `estado` no es un EstadoFisico.
            ValueError: Si está cerrado, la fecha es anterior a la salida o el estado
                es mejor que con el que salió.
        """
        self._validar_operacion(fecha_devolucion, "devolución")
        estado = validar_opcional(estado, validar_tipo, EstadoFisico, "El estado al devolver")
        # Un ejemplar no mejora con el uso: evita "arreglar" su estado por error al devolverlo.
        if estado is not None and estado.value > self._ejemplar.estado_fisico.value:
            raise ValueError(
                f"{self._ejemplar} salió {self._ejemplar.estado_fisico.etiqueta.lower()} "
                f"y no puede volver {estado.etiqueta.lower()}"
            )

    def cerrar(self, fecha_devolucion: date, estado: EstadoFisico | None = None) -> Decimal:
        """Cierra el préstamo y fija el cargo.

        Args:
            fecha_devolucion: Día de la devolución; None para hoy en Madrid.
            estado: Estado físico con el que vuelve; None si no cambia.

        Returns:
            El cargo: el valor de reposición si vuelve dañado; si no, la multa por
            retraso (0 si llega a tiempo).

        Raises:
            TypeError: Si la fecha o el estado no son del tipo esperado.
            ValueError: Si no se puede cerrar (ver `validar_cierre`).
        """
        fecha_devolucion = fecha_o_hoy(fecha_devolucion)
        self.validar_cierre(fecha_devolucion, estado)
        estado = self._ejemplar.estado_fisico if estado is None else estado
        if estado is EstadoFisico.DANADO:
            # Reponerlo cubre cualquier retraso: el tope de la multa ya es el valor de reposición.
            cargo = self._ejemplar.valor_reposicion
        else:
            cargo = self._ejemplar.calcular_multa(self.dias_retraso(fecha_devolucion))
        self._fecha_devolucion = fecha_devolucion
        self._estado_al_devolver = estado
        self._multa = cargo
        return cargo

    def __str__(self) -> str:
        texto = (
            f"{self._ejemplar} -> {self._socio.nombre_completo} | "
            f"salida {self._fecha_salida:%d/%m/%Y}, límite {self._fecha_limite:%d/%m/%Y}"
        )
        if self._renovaciones:
            texto += " (renovado)" if self._renovaciones == 1 else f" (renovado {self._renovaciones} veces)"
        if self._fecha_devolucion is not None and self._multa is not None:
            texto += f", devuelto {self._fecha_devolucion:%d/%m/%Y}, cargo {formatear_euros(self._multa)}"
            if self._estado_al_devolver is EstadoFisico.DANADO:
                texto += " (dañado: reposición)"
        return texto
