"""Socios de la biblioteca: datos personales, tipo según la edad, estado del carnet y deuda.

Las reglas que dependen solo del socio (baja, suspensión, carnet, multas) viven aquí;
las que dependen de sus préstamos (límite, edad frente a la obra) las aplica la Biblioteca.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from enum import Enum

from . import limites
from .contacto import Contacto
from .entidad import Editable, EntidadConId
from .errores import ReglaIncumplida
from .identificadores import Documento, como_identificador
from .utilidades import fecha_o_hoy, formatear_euros, hoy, redondear
from .validaciones import validar_decimal, validar_fecha, validar_texto, validar_tipo


class TipoSocio(Enum):
    """Tipo de socio. Se deduce de la edad: así nunca queda desactualizado al cumplir años.

    Attributes:
        etiqueta: Nombre para mostrar.
        edad_desde: Edad mínima del tramo.
        edad_hasta: Edad máxima del tramo.
        limite_prestamos: Préstamos abiertos que puede tener a la vez.
    """

    INFANTIL = ("Infantil", 0, 13, 3)
    ADULTO = ("Adulto", 14, 64, 5)
    MAYOR = ("Mayor", 65, 200, 5)

    def __init__(self, etiqueta: str, edad_desde: int, edad_hasta: int, limite_prestamos: int) -> None:
        self.etiqueta = etiqueta
        self.edad_desde = edad_desde
        self.edad_hasta = edad_hasta
        self.limite_prestamos = limite_prestamos

    @classmethod
    def para_edad(cls, edad: int) -> TipoSocio:
        """Devuelve el tipo que corresponde a una edad.

        Args:
            edad: Edad en años, entre 0 y 200.

        Returns:
            INFANTIL (hasta 13), ADULTO (14 a 64) o MAYOR (65 o más).

        Raises:
            ValueError: Si la edad está fuera de 0-200.
        """
        tipo = next((t for t in cls if t.edad_desde <= edad <= t.edad_hasta), None)
        if tipo is None:
            raise ValueError(f"No hay tipo de socio para {edad} años")
        return tipo


class EstadoSocio(Enum):
    """Situación administrativa del socio."""

    ACTIVO = "Activo"
    SUSPENDIDO = "Suspendido"
    BAJA = "Baja"


def _sumar_anios(fecha: date, anios: int) -> date:
    try:
        return fecha.replace(year=fecha.year + anios)
    except ValueError:  # 29 de febrero en un año no bisiesto.
        return fecha.replace(year=fecha.year + anios, day=28)


class Socio(EntidadConId, Editable):
    """Persona inscrita en la biblioteca.

    El carnet caduca a los 5 años del alta salvo que se indique otra fecha.

    Args:
        nombre: Nombre.
        apellidos: Apellidos.
        documento: DNI o NIE, como Documento o texto.
        fecha_nacimiento: Fecha de nacimiento; no futura ni de hace más de 120 años.
        contacto: Datos de contacto.
        fecha_alta: Día de alta. Por defecto, hoy.
        caducidad_carnet: Día en que caduca el carnet. Por defecto, alta + 5 años.

    Raises:
        TypeError: Si algún argumento no es del tipo esperado.
        ValueError: Si un texto está vacío, el documento no es válido o alguna fecha
            no es coherente.
    """

    ANIOS_VALIDEZ_CARNET = 5
    EDAD_MAXIMA = 120
    # Renovar el carnet = nueva caducidad. Estado y multas solo cambian con sus reglas.
    CAMPOS_EDITABLES = frozenset({"nombre", "apellidos", "fecha_nacimiento", "contacto", "caducidad_carnet"})

    def __init__(
        self,
        nombre: str,
        apellidos: str,
        documento: Documento | str,
        fecha_nacimiento: date,
        contacto: Contacto,
        *,
        fecha_alta: date | None = None,
        caducidad_carnet: date | None = None,
    ) -> None:
        self.nombre = nombre
        self.apellidos = apellidos
        self.documento = documento
        self.fecha_nacimiento = fecha_nacimiento
        self.contacto = contacto
        self._fecha_alta = fecha_o_hoy(fecha_alta)  # Solo lectura: es un hecho histórico.
        self.caducidad_carnet = (
            _sumar_anios(self._fecha_alta, self.ANIOS_VALIDEZ_CARNET) if caducidad_carnet is None else caducidad_carnet
        )
        self._id = None  # Lo asigna el repositorio al inscribirlo (ver EntidadConId).
        self._estado = EstadoSocio.ACTIVO  # Solo cambia con suspender / reactivar / dar_de_baja.
        self._suspendido_hasta: date | None = None
        self._multas_pendientes = Decimal("0.00")  # Solo cambia con cargar_multa / abonar.
        self._recordatorios = True  # Avisos opcionales (vence pronto, recoger mañana); los decide el socio.

    # --- identidad ---
    @property
    def numero_carnet(self) -> str | None:
        """Número de carnet: el id con 6 cifras (p. ej. "000001"), o None si no está inscrito."""
        return None if self._id is None else f"{self._id:06d}"

    @property
    def nombre(self) -> str:
        """Nombre.

        Raises:
            TypeError: Si se asigna algo que no es texto.
            ValueError: Si se asigna un texto vacío.
        """
        return self._nombre

    @nombre.setter
    def nombre(self, valor: str) -> None:
        self._nombre = validar_texto(valor, "El nombre", limites.NOMBRE)

    @property
    def apellidos(self) -> str:
        """Apellidos.

        Raises:
            TypeError: Si se asigna algo que no es texto.
            ValueError: Si se asigna un texto vacío.
        """
        return self._apellidos

    @apellidos.setter
    def apellidos(self, valor: str) -> None:
        self._apellidos = validar_texto(valor, "Los apellidos", limites.APELLIDOS)

    @property
    def nombre_completo(self) -> str:
        """Nombre y apellidos."""
        return f"{self._nombre} {self._apellidos}"

    @property
    def documento(self) -> Documento:
        """DNI o NIE.

        Raises:
            TypeError: Si se asigna algo que no es Documento ni texto.
            ValueError: Si el documento no es válido.
        """
        return self._documento

    @documento.setter
    def documento(self, valor: Documento | str) -> None:
        self._documento = como_identificador(valor, Documento, "El documento")

    @property
    def fecha_nacimiento(self) -> date:
        """Fecha de nacimiento.

        Raises:
            TypeError: Si se asigna algo que no es una fecha.
            ValueError: Si es futura o implica más de 120 años.
        """
        return self._fecha_nacimiento

    @fecha_nacimiento.setter
    def fecha_nacimiento(self, valor: date) -> None:
        valor = validar_fecha(valor, "La fecha de nacimiento")
        if valor > hoy():
            raise ValueError("La fecha de nacimiento no puede ser futura")
        if _sumar_anios(valor, self.EDAD_MAXIMA) < hoy():
            raise ValueError(f"La fecha de nacimiento implica más de {self.EDAD_MAXIMA} años")
        self._fecha_nacimiento = valor

    @property
    def contacto(self) -> Contacto:
        """Datos de contacto; para cambiarlos se asigna otro Contacto.

        Raises:
            TypeError: Si se asigna algo que no es un Contacto.
        """
        return self._contacto  # Inmutable: para cambiarlo se asigna otro Contacto.

    @contacto.setter
    def contacto(self, valor: Contacto) -> None:
        self._contacto = validar_tipo(valor, Contacto, "El contacto")

    def edad(self, fecha: date | None = None) -> int:
        """Calcula la edad en años cumplidos.

        Args:
            fecha: Día de referencia. Por defecto, hoy en Madrid.

        Returns:
            Años cumplidos en `fecha`.

        Raises:
            TypeError: Si `fecha` no es una fecha.
        """
        fecha = fecha_o_hoy(fecha)
        nacimiento = self._fecha_nacimiento
        cumplidos = (fecha.month, fecha.day) >= (nacimiento.month, nacimiento.day)
        return fecha.year - nacimiento.year - (0 if cumplidos else 1)

    def tipo(self, fecha: date | None = None) -> TipoSocio:
        """Calcula el tipo de socio según su edad.

        Args:
            fecha: Día de referencia. Por defecto, hoy en Madrid.

        Returns:
            El TipoSocio de esa edad, con su límite de préstamos.

        Raises:
            TypeError: Si `fecha` no es una fecha.
        """
        return TipoSocio.para_edad(self.edad(fecha))

    # --- carnet y estado ---
    @property
    def fecha_alta(self) -> date:
        """Día de alta. Solo lectura."""
        return self._fecha_alta

    @property
    def caducidad_carnet(self) -> date:
        """Día en que caduca el carnet (incluido).

        Raises:
            TypeError: Si se asigna algo que no es una fecha.
            ValueError: Si es anterior al alta.
        """
        return self._caducidad_carnet

    @caducidad_carnet.setter
    def caducidad_carnet(self, valor: date) -> None:
        valor = validar_fecha(valor, "La caducidad del carnet")
        if valor < self._fecha_alta:
            raise ValueError("El carnet no puede caducar antes del alta")
        self._caducidad_carnet = valor

    def carnet_vigente(self, fecha: date | None = None) -> bool:
        """Indica si el carnet está en vigor.

        Args:
            fecha: Día de referencia. Por defecto, hoy en Madrid.

        Returns:
            True si `fecha` no pasa de la caducidad.

        Raises:
            TypeError: Si `fecha` no es una fecha.
        """
        return fecha_o_hoy(fecha) <= self._caducidad_carnet

    @property
    def estado(self) -> EstadoSocio:
        """Estado del socio. Solo cambia con suspender, reactivar o dar_de_baja."""
        return self._estado

    @property
    def suspendido_hasta(self) -> date | None:
        """Último día de la suspensión, o None si no está suspendido."""
        return self._suspendido_hasta

    def _exigir_no_baja(self) -> None:
        if self._estado is EstadoSocio.BAJA:
            raise ReglaIncumplida(f"{self.nombre_completo} figura de baja como socio")

    def suspender(self, hasta: date) -> None:
        """Suspende al socio: hasta esa fecha (incluida) no puede llevarse nada.

        Args:
            hasta: Último día de la suspensión. Pasado ese día vence sola.

        Raises:
            TypeError: Si `hasta` no es una fecha.
            ValueError: Si el socio está de baja.
        """
        self._exigir_no_baja()
        self._suspendido_hasta = validar_fecha(hasta, "La fecha de fin de la suspensión")
        self._estado = EstadoSocio.SUSPENDIDO

    def reactivar(self) -> None:
        """Levanta la suspensión antes de tiempo.

        Raises:
            ValueError: Si el socio está de baja.
        """
        self._exigir_no_baja()
        self._estado = EstadoSocio.ACTIVO
        self._suspendido_hasta = None

    def dar_de_baja(self) -> None:
        """Da de baja al socio. Irreversible: él y sus préstamos siguen en el histórico."""
        self._estado = EstadoSocio.BAJA
        self._suspendido_hasta = None

    def esta_suspendido(self, fecha: date | None = None) -> bool:
        """Indica si la suspensión sigue en vigor.

        Args:
            fecha: Día de referencia. Por defecto, hoy en Madrid.

        Returns:
            True si está suspendido y `fecha` no pasa del último día de la suspensión.

        Raises:
            TypeError: Si `fecha` no es una fecha.
        """
        # La suspensión vence sola: pasada la fecha no hace falta reactivar a mano.
        return (
            self._estado is EstadoSocio.SUSPENDIDO
            and self._suspendido_hasta is not None
            and fecha_o_hoy(fecha) <= self._suspendido_hasta
        )

    # --- multas ---
    # --- avisos ---
    @property
    def recordatorios(self) -> bool:
        """Si quiere los avisos opcionales (préstamo que vence pronto, recoger mañana).

        Los de retraso, copia apartada y cargo se envían siempre: tienen consecuencias.

        Raises:
            TypeError: Al asignar, si no es bool.
        """
        return self._recordatorios

    @recordatorios.setter
    def recordatorios(self, valor: bool) -> None:
        self._recordatorios = validar_tipo(valor, bool, "Recordatorios")

    @property
    def multas_pendientes(self) -> Decimal:
        """Deuda pendiente en euros. Solo cambia con cargar_multa y abonar."""
        return self._multas_pendientes

    @property
    def tiene_multas(self) -> bool:
        """True si debe algo."""
        return self._multas_pendientes > 0

    @staticmethod
    def _validar_importe(importe: Decimal) -> Decimal:
        return redondear(validar_decimal(importe, "El importe", minimo=Decimal("0")))

    def cargar_multa(self, importe: Decimal) -> None:
        """Suma un cargo a la deuda.

        Args:
            importe: Cargo en euros, 0 o más; se redondea a céntimos.

        Raises:
            TypeError: Si `importe` no es un número.
            ValueError: Si es negativo.
        """
        self._multas_pendientes += self._validar_importe(importe)

    def comprobar_abono(self, importe: Decimal) -> Decimal:
        """Valida un pago sin aplicarlo.

        Args:
            importe: Cantidad a pagar.

        Returns:
            El importe redondeado a céntimos.

        Raises:
            TypeError: Si `importe` no es un número.
            ValueError: Si es 0 o negativo, o supera la deuda.
        """
        importe = self._validar_importe(importe)
        if importe == 0:
            raise ValueError("El pago debe ser mayor que 0")
        if importe > self._multas_pendientes:
            raise ReglaIncumplida(
                f"Pago de {formatear_euros(importe)} supera la deuda de "
                f"{formatear_euros(self._multas_pendientes)}"
            )
        return importe

    def abonar(self, importe: Decimal) -> Decimal:
        """Resta un pago de la deuda. Usa Biblioteca.pagar_multa para que quede el recibo.

        Args:
            importe: Cantidad pagada.

        Returns:
            La deuda que queda.

        Raises:
            TypeError: Si `importe` no es un número.
            ValueError: Si es 0 o negativo, o supera la deuda.
        """
        self._multas_pendientes -= self.comprobar_abono(importe)
        return self._multas_pendientes

    # --- reglas propias del socio ---
    def motivo_para_no_prestar(self, fecha: date | None = None) -> str | None:
        """Explica por qué el socio no puede llevarse nada.

        Solo revisa reglas del socio; el límite de préstamos y la edad mínima de la
        obra los comprueba la Biblioteca.

        Args:
            fecha: Día de referencia. Por defecto, hoy en Madrid.

        Returns:
            El motivo (baja, suspensión, carnet caducado o multas), o None si puede.

        Raises:
            TypeError: Si `fecha` no es una fecha.
        """
        fecha = fecha_o_hoy(fecha)
        if self._estado is EstadoSocio.BAJA:
            return f"{self.nombre_completo} figura de baja como socio"
        if self.esta_suspendido(fecha):
            return f"{self.nombre_completo} tiene el carnet suspendido hasta el {self._suspendido_hasta:%d/%m/%Y}"
        if not self.carnet_vigente(fecha):
            return f"El carnet de {self.nombre_completo} caducó el {self._caducidad_carnet:%d/%m/%Y}"
        if self.tiene_multas:
            return f"{self.nombre_completo} tiene multas pendientes de {formatear_euros(self._multas_pendientes)}"
        return None

    def __str__(self) -> str:
        carnet = "" if self.numero_carnet is None else f"[{self.numero_carnet}] "
        return f"{carnet}{self.nombre_completo}"

    def __repr__(self) -> str:
        return f"Socio({self.nombre!r}, {self.apellidos!r})"
