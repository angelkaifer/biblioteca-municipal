"""Socios de la biblioteca: datos personales, tipo según la edad, estado del carnet y deuda.

Las reglas que dependen solo del socio (baja, suspensión, carnet, multas) viven aquí;
las que dependen de sus préstamos (límite, edad frente a la obra) las aplica la Biblioteca.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import Enum

from . import limites
from .contacto import Contacto
from .entidad import Editable, EntidadConId
from .errores import ReglaIncumplida
from .identificadores import Documento, como_identificador
from .utilidades import anios_cumplidos, fecha_o_hoy, formatear_euros, hoy, redondear, sumar_anios
from .validaciones import validar_decimal, validar_fecha, validar_opcional, validar_texto, validar_tipo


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


@dataclass(frozen=True, slots=True)
class Tutor:
    """Persona que responde por un socio menor de 14 años (art. 7 LOPDGDD).

    Args:
        nombre: Nombre y apellidos.
        documento: DNI o NIE, como Documento o texto.
        relacion: Madre, padre, tutor legal...
        contacto: Dónde recibe los avisos del menor, o None (entonces van al contacto del socio).

    Raises:
        TypeError: Si algún dato no es del tipo esperado.
        ValueError: Si un texto está vacío o el documento no es válido.
    """

    nombre: str
    documento: Documento
    relacion: str
    contacto: Contacto | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "nombre", validar_texto(self.nombre, "El nombre del tutor", limites.NOMBRE_TUTOR))
        object.__setattr__(self, "documento", como_identificador(self.documento, Documento, "El documento del tutor"))
        object.__setattr__(self, "relacion", validar_texto(self.relacion, "La relación con el menor", limites.RELACION))
        validar_opcional(self.contacto, validar_tipo, Contacto, "El contacto del tutor")


NOMBRE_ANONIMO = "Socio anónimo"
NOMBRE_LECTOR = "Lector anónimo"  # Recibe el historial antiguo de los socios activos (uno por tramo de edad).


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
        tutor: Quién responde por el socio si es menor de 14 años. Opcional aquí; la Biblioteca lo
            exige al inscribir a un menor.

    Raises:
        TypeError: Si algún argumento no es del tipo esperado.
        ValueError: Si un texto está vacío, el documento no es válido o alguna fecha
            no es coherente.
    """

    ANIOS_VALIDEZ_CARNET = 5
    EDAD_MAXIMA = 120
    # Datos personales: se vacían al anonimizar.
    _documento: Documento | None
    _fecha_nacimiento: date | None
    _contacto: Contacto | None
    _tutor: Tutor | None
    # Renovar el carnet = nueva caducidad. Estado y multas solo cambian con sus reglas.
    CAMPOS_EDITABLES = frozenset({"nombre", "apellidos", "fecha_nacimiento", "contacto", "caducidad_carnet", "tutor"})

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
        tutor: Tutor | None = None,
    ) -> None:
        self._anonimizado_el: date | None = None  # Antes que nada: los setters lo consultan.
        self._tramo: TipoSocio | None = None
        self.nombre = nombre
        self.apellidos = apellidos
        self.documento = documento
        self.fecha_nacimiento = fecha_nacimiento
        self.contacto = contacto
        self._fecha_alta = fecha_o_hoy(fecha_alta)  # Solo lectura: es un hecho histórico.
        self.caducidad_carnet = (
            sumar_anios(self._fecha_alta, self.ANIOS_VALIDEZ_CARNET) if caducidad_carnet is None else caducidad_carnet
        )
        self._id = None  # Lo asigna el repositorio al inscribirlo (ver EntidadConId).
        self._estado = EstadoSocio.ACTIVO  # Solo cambia con suspender / reactivar / dar_de_baja.
        self._suspendido_hasta: date | None = None
        self._multas_pendientes = Decimal("0.00")  # Solo cambia con cargar_multa / abonar.
        self._recordatorios = True  # Avisos opcionales (vence pronto, recoger mañana); los decide el socio.
        self.tutor = tutor
        self._baja_el: date | None = None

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
    def documento(self) -> Documento | None:
        """DNI o NIE (None si el socio está anonimizado).

        Raises:
            TypeError: Si se asigna algo que no es Documento ni texto.
            ValueError: Si el documento no es válido.
        """
        return self._documento

    @documento.setter
    def documento(self, valor: Documento | str) -> None:
        self._exigir_no_anonimizado()
        self._documento = como_identificador(valor, Documento, "El documento")

    @property
    def fecha_nacimiento(self) -> date | None:
        """Fecha de nacimiento (None si el socio está anonimizado).

        Raises:
            TypeError: Si se asigna algo que no es una fecha.
            ValueError: Si es futura o implica más de 120 años.
        """
        return self._fecha_nacimiento

    @fecha_nacimiento.setter
    def fecha_nacimiento(self, valor: date) -> None:
        self._exigir_no_anonimizado()
        valor = validar_fecha(valor, "La fecha de nacimiento")
        if valor > hoy():
            raise ValueError("La fecha de nacimiento no puede ser futura")
        if sumar_anios(valor, self.EDAD_MAXIMA) < hoy():
            raise ValueError(f"La fecha de nacimiento implica más de {self.EDAD_MAXIMA} años")
        self._fecha_nacimiento = valor

    @property
    def contacto(self) -> Contacto | None:
        """Datos de contacto; para cambiarlos se asigna otro Contacto. None si está anonimizado.

        Raises:
            TypeError: Si se asigna algo que no es un Contacto.
        """
        return self._contacto  # Inmutable: para cambiarlo se asigna otro Contacto.

    @contacto.setter
    def contacto(self, valor: Contacto) -> None:
        self._exigir_no_anonimizado()
        self._contacto = validar_tipo(valor, Contacto, "El contacto")

    @property
    def tutor(self) -> Tutor | None:
        """Quién responde por el socio menor de 14 años, o None.

        Raises:
            TypeError: Si se asigna algo que no es un Tutor ni None.
        """
        return self._tutor

    @tutor.setter
    def tutor(self, valor: Tutor | None) -> None:
        self._exigir_no_anonimizado()
        self._tutor = validar_opcional(valor, validar_tipo, Tutor, "El tutor")

    def necesita_tutor(self, fecha: date | None = None) -> bool:
        """True si es menor de 14 años y no tiene tutor registrado.

        Args:
            fecha: Día de referencia. Por defecto, hoy en Madrid.

        Returns:
            Si falta el tutor.
        """
        return not self.anonimizado and self._tutor is None and self.tipo(fecha) is TipoSocio.INFANTIL

    def contacto_avisos(self, fecha: date | None = None) -> Contacto | None:
        """Dónde se le avisa: al tutor (si tiene contacto) mientras sea menor de 14; si no, al socio.

        Args:
            fecha: Día de referencia. Por defecto, hoy en Madrid.

        Returns:
            El contacto, o None si está anonimizado.
        """
        if self.anonimizado:
            return None
        if self._tutor is not None and self._tutor.contacto is not None and self.tipo(fecha) is TipoSocio.INFANTIL:
            return self._tutor.contacto
        return self._contacto

    def email_avisos(self, fecha: date | None = None) -> str:
        """Email al que se le avisa: el de `contacto_avisos`.

        Args:
            fecha: Día de referencia. Por defecto, hoy en Madrid.

        Returns:
            El email del tutor (menor de 14 con tutor localizable) o el del socio.

        Raises:
            ReglaIncumplida: Si el socio está anonimizado y ya no tiene datos de contacto.
        """
        contacto = self.contacto_avisos(fecha)
        if contacto is None:
            raise ReglaIncumplida(f"{self.nombre_completo} está anonimizado: no tiene email")
        return contacto.email

    def edad(self, fecha: date | None = None) -> int:
        """Calcula la edad en años cumplidos.

        Args:
            fecha: Día de referencia. Por defecto, hoy en Madrid.

        Returns:
            Años cumplidos en `fecha`.

        Raises:
            TypeError: Si `fecha` no es una fecha.
            ReglaIncumplida: Si está anonimizado (ya no se sabe su fecha de nacimiento).
        """
        if self._fecha_nacimiento is None:
            raise ReglaIncumplida(f"{self.nombre_completo} está anonimizado: no consta su edad")
        return anios_cumplidos(self._fecha_nacimiento, fecha_o_hoy(fecha))

    def tipo(self, fecha: date | None = None) -> TipoSocio:
        """Calcula el tipo de socio según su edad.

        Args:
            fecha: Día de referencia. Por defecto, hoy en Madrid.

        Returns:
            El TipoSocio de esa edad, con su límite de préstamos. Si está anonimizado, el que tenía
            al anonimizarlo.

        Raises:
            TypeError: Si `fecha` no es una fecha.
        """
        if self._tramo is not None:
            return self._tramo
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

    def dar_de_baja(self, fecha: date | None = None) -> None:
        """Da de baja al socio. Irreversible: él y sus préstamos siguen en el histórico.

        Args:
            fecha: Día de la baja (cuenta el plazo para anonimizarlo). Por defecto, hoy en Madrid.
        """
        self._estado = EstadoSocio.BAJA
        self._suspendido_hasta = None
        self._baja_el = fecha_o_hoy(fecha)

    @property
    def baja_el(self) -> date | None:
        """Día de la baja, o None si no está de baja."""
        return self._baja_el

    # --- protección de datos ---
    @property
    def anonimizado(self) -> bool:
        """True si ya no tiene datos que identifiquen a la persona."""
        return self._anonimizado_el is not None

    @property
    def anonimizado_el(self) -> date | None:
        """Día en que se anonimizó, o None."""
        return self._anonimizado_el

    def _exigir_no_anonimizado(self) -> None:
        if getattr(self, "_anonimizado_el", None) is not None:
            raise ReglaIncumplida("Un socio anonimizado no tiene datos personales que cambiar")

    def anonimizar(self, fecha: date | None = None) -> None:
        """Borra los datos que identifican a la persona; se queda el tramo de edad. Irreversible.

        Conserva el id, la fecha de alta y el estado: sus préstamos y pagos siguen contando en las
        estadísticas y la contabilidad sin que se sepa de quién eran.

        Args:
            fecha: Día de la anonimización. Por defecto, hoy en Madrid.

        Raises:
            ReglaIncumplida: Si no está de baja, ya está anonimizado o debe dinero.
        """
        fecha = fecha_o_hoy(fecha)
        if self.anonimizado:
            raise ReglaIncumplida(f"{self.nombre_completo} ya está anonimizado")
        if self._estado is not EstadoSocio.BAJA:
            raise ReglaIncumplida(f"{self.nombre_completo} tiene que estar de baja para anonimizarlo")
        if self.tiene_multas:
            raise ReglaIncumplida(
                f"{self.nombre_completo} debe {formatear_euros(self._multas_pendientes)}: "
                "primero tiene que pagar o hay que condonar la deuda"
            )
        self._tramo = self.tipo(fecha)
        self._nombre, self._apellidos = NOMBRE_ANONIMO, f"nº {self.numero_carnet or 'sin carnet'}"
        self._documento = self._fecha_nacimiento = self._contacto = self._tutor = None
        self._recordatorios = False
        self._anonimizado_el = fecha

    @classmethod
    def anonimo(
        cls,
        nombre: str,
        apellidos: str,
        tramo: TipoSocio,
        *,
        fecha_alta: date,
        caducidad_carnet: date,
        baja_el: date | None,
        anonimizado_el: date,
    ) -> Socio:
        """Reconstruye un socio ya anonimizado (o crea un lector anónimo) sin datos personales.

        Args:
            nombre: NOMBRE_ANONIMO o NOMBRE_LECTOR.
            apellidos: Lo que lo distingue ("nº 000042" o el tramo).
            tramo: Tramo de edad que se conserva.
            fecha_alta: Día de alta.
            caducidad_carnet: Caducidad que tenía.
            baja_el: Día de la baja, si se conoce.
            anonimizado_el: Día de la anonimización.

        Returns:
            El socio, de baja y anonimizado (sin id).
        """
        socio = cls.__new__(cls)
        socio._id = None
        socio._nombre = validar_texto(nombre, "El nombre", limites.NOMBRE)
        socio._apellidos = validar_texto(apellidos, "Los apellidos", limites.APELLIDOS)
        socio._documento = socio._fecha_nacimiento = socio._contacto = socio._tutor = None
        socio._tramo = validar_tipo(tramo, TipoSocio, "El tramo")
        socio._fecha_alta = validar_fecha(fecha_alta, "La fecha de alta")
        socio._caducidad_carnet = validar_fecha(caducidad_carnet, "La caducidad del carnet")
        socio._estado, socio._suspendido_hasta = EstadoSocio.BAJA, None
        socio._multas_pendientes, socio._recordatorios = Decimal("0.00"), False
        socio._baja_el = validar_opcional(baja_el, validar_fecha, "La fecha de baja")
        socio._anonimizado_el = validar_fecha(anonimizado_el, "La fecha de anonimización")
        return socio

    @classmethod
    def lector_anonimo(cls, tramo: TipoSocio, fecha: date | None = None) -> Socio:
        """Lector anónimo de un tramo: titular de los préstamos antiguos que dejan de ser de su socio.

        Args:
            tramo: Tramo de edad.
            fecha: Día de creación. Por defecto, hoy en Madrid.

        Returns:
            El lector anónimo, sin id.
        """
        fecha = fecha_o_hoy(fecha)
        return cls.anonimo(
            NOMBRE_LECTOR,
            tramo.etiqueta,
            tramo,
            fecha_alta=fecha,
            caducidad_carnet=fecha,
            baja_el=fecha,
            anonimizado_el=fecha,
        )

    @property
    def es_lector_anonimo(self) -> bool:
        """True si es uno de los lectores anónimos (no una persona que fue socia)."""
        return self.anonimizado and self._nombre == NOMBRE_LECTOR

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
                f"Pago de {formatear_euros(importe)} supera la deuda de {formatear_euros(self._multas_pendientes)}"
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
