"""Avisos al socio por email y en el móvil: qué toca enviar, con qué texto y cómo va el envío.

- ``Notificacion``: un aviso concreto para un socio por un canal, con su clave única (la que
  impide enviarlo dos veces) y el estado del envío (pendiente, enviado, fallido, descartado).
- ``PlantillaAviso``: el texto de cada tipo de aviso, con huecos ``{titulo}``; lo edita la biblioteca.
- ``AjustesAvisos``: plazos y hora de envío de cada biblioteca (datos, no código).
- ``SuscripcionPush``: un dispositivo en el que el socio activó las notificaciones.

El "aviso" de copia apartada que ya existía es ``AvisoReserva`` (reservas.py); aquí se llama
notificación a lo que se envía, para no confundirlos.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import date, datetime, timedelta
from enum import Enum
from types import MappingProxyType

from . import limites
from .entidad import Editable, EntidadConId
from .errores import ReglaIncumplida
from .socios import Socio
from .validaciones import (
    validar_entero,
    validar_fecha,
    validar_instante,
    validar_opcional,
    validar_patron,
    validar_texto,
    validar_tipo,
)

COMUNES = ("nombre", "biblioteca", "enlace_portal")
_HUECO = re.compile(r"\{([^{}]*)\}")


class TipoAviso(Enum):
    """Cada aviso que la biblioteca envía, con los huecos que admite su texto.

    Attributes:
        etiqueta: Nombre para mostrar.
        desactivable: Si el socio puede dejar de recibirlo (recordatorios).
        huecos: Datos que se pueden usar en el texto, además de los comunes.
    """

    VENCE_PRONTO = ("Préstamo que vence pronto", True, ("titulo", "fecha_limite", "dias"))
    RETRASO = ("Préstamo vencido", False, ("titulo", "fecha_limite", "dias_retraso", "multa"))
    COPIA_APARTADA = ("Te toca en la lista de espera", False, ("titulo", "fecha_limite", "dias"))
    RECORDATORIO_TURNO = ("Recordatorio para aceptar", False, ("titulo", "fecha_limite", "dias"))
    ULTIMO_DIA_TURNO = ("Último día para aceptar", False, ("titulo", "fecha_limite"))
    RECOGER_MANANA = ("Mañana acaba el plazo para recoger", True, ("titulo", "fecha_limite"))
    CARGO = ("Cargo al devolver", False, ("titulo", "importe", "motivo"))
    CODIGO_ACCESO = ("Código de acceso", False, ("codigo", "caduca"))
    ACTIVIDAD_INSCRITO = ("Inscripción en una actividad", False, ("titulo", "fecha", "hora", "lugar"))
    PLAZA_ACTIVIDAD = ("Plaza desde la lista de espera", False, ("titulo", "fecha", "hora", "lugar"))
    ACTIVIDAD_CANCELADA = ("Actividad cancelada", False, ("titulo", "fecha", "hora", "motivo"))
    RECUERDA_ACTIVIDAD = ("Actividad mañana", True, ("titulo", "fecha", "hora", "lugar"))
    VALORAR_ACTIVIDAD = ("¿Qué te pareció?", True, ("titulo", "fecha"))
    BAJA_INACTIVIDAD = ("Baja por carnet caducado", False, ("fecha_baja", "caducidad"))

    def __init__(self, etiqueta: str, desactivable: bool, huecos: tuple[str, ...]) -> None:
        self.etiqueta = etiqueta
        self.desactivable = desactivable
        self.huecos = COMUNES + huecos


class Canal(Enum):
    """Por dónde sale un aviso. Otros canales (p. ej. WhatsApp) se añaden aquí y con su adaptador."""

    EMAIL = "Email"
    PUSH = "Notificación en el móvil"


class EstadoAviso(Enum):
    """Cómo va el envío de una notificación."""

    PENDIENTE = "Pendiente"
    ENVIADA = "Enviada"
    FALLIDA = "Fallida"  # Agotó los reintentos: el personal puede reintentarla a mano.
    DESCARTADA = "Descartada"  # Ya no tenía sentido (p. ej. devolvió el libro antes del envío).


# ============================================================ Notificación
class Notificacion(EntidadConId):
    """Un aviso para un socio por un canal, y cómo va su envío.

    Los datos que rellenan el texto se toman al crearla: si se reintenta mañana, dice lo mismo.

    Args:
        socio: Destinatario.
        tipo: Tipo de aviso.
        canal: Canal por el que sale.
        clave: Clave única: el mismo aviso por el mismo canal no se apunta dos veces.
        datos: Valores de los huecos (texto) y referencias para comprobar si sigue vigente.
        destino: A dónde se envía (el email del momento o "dispositivos").
        creada: Instante en que se apunta, con zona horaria.

    Raises:
        TypeError: Si algún argumento no es del tipo esperado.
        ValueError: Si la clave, el destino o los datos no son válidos.
    """

    # Minutos de espera tras cada fallo; tras el último fallo queda FALLIDA.
    ESPERAS_MINUTOS = (1, 5, 30, 120)
    MAX_INTENTOS = len(ESPERAS_MINUTOS) + 1

    def __init__(
        self,
        socio: Socio,
        tipo: TipoAviso,
        canal: Canal,
        clave: str,
        datos: Mapping[str, str],
        destino: str,
        creada: datetime,
    ) -> None:
        self._socio = validar_tipo(socio, Socio, "El socio")
        self._tipo = validar_tipo(tipo, TipoAviso, "El tipo de aviso")
        self._canal = validar_tipo(canal, Canal, "El canal")
        self._clave = validar_texto(clave, "La clave del aviso", limites.CLAVE_AVISO)
        self._datos = _validar_datos(datos)
        self._destino = validar_texto(destino, "El destino", limites.EMAIL)
        self._creada = validar_instante(creada, "La creación")
        self._estado = EstadoAviso.PENDIENTE
        self._intentos = 0
        self._proximo_intento: datetime | None = self._creada
        self._ultimo_error: str | None = None
        self._enviada: datetime | None = None
        self._id = None

    @classmethod
    def restaurar(
        cls,
        socio: Socio,
        tipo: TipoAviso,
        canal: Canal,
        clave: str,
        datos: Mapping[str, str],
        destino: str,
        creada: datetime,
        *,
        estado: EstadoAviso,
        intentos: int,
        proximo_intento: datetime | None,
        ultimo_error: str | None,
        enviada: datetime | None,
    ) -> Notificacion:
        """Reconstruye una notificación guardada.

        Args:
            socio: Destinatario.
            tipo: Tipo de aviso.
            canal: Canal.
            clave: Clave única.
            datos: Datos del texto.
            destino: Destino.
            creada: Creación.
            estado: Estado del envío.
            intentos: Intentos fallidos.
            proximo_intento: Cuándo se vuelve a intentar (solo si está pendiente).
            ultimo_error: Último error, o None.
            enviada: Cuándo se envió, o None.

        Returns:
            La notificación, sin id (lo asigna el repositorio).

        Raises:
            TypeError: Si algún dato no es del tipo esperado.
            ValueError: Si algún dato no es válido.
        """
        n = cls(socio, tipo, canal, clave, datos, destino, creada)
        n._estado = validar_tipo(estado, EstadoAviso, "El estado")
        n._intentos = validar_entero(intentos, "Los intentos", minimo=0, maximo=cls.MAX_INTENTOS)
        n._proximo_intento = validar_opcional(proximo_intento, validar_instante, "El próximo intento")
        n._ultimo_error = validar_opcional(ultimo_error, validar_texto, "El error", limites.ERROR_ENVIO)
        n._enviada = validar_opcional(enviada, validar_instante, "El envío")
        return n

    @property
    def socio(self) -> Socio:
        """Destinatario."""
        return self._socio

    @property
    def tipo(self) -> TipoAviso:
        """Tipo de aviso."""
        return self._tipo

    @property
    def canal(self) -> Canal:
        """Canal por el que sale."""
        return self._canal

    @property
    def clave(self) -> str:
        """Clave única del aviso en su canal."""
        return self._clave

    @property
    def datos(self) -> Mapping[str, str]:
        """Datos que rellenan el texto (solo lectura)."""
        return MappingProxyType(self._datos)

    @property
    def destino(self) -> str:
        """A dónde se envía."""
        return self._destino

    @property
    def creada(self) -> datetime:
        """Cuándo se apuntó (UTC)."""
        return self._creada

    @property
    def estado(self) -> EstadoAviso:
        """Cómo va el envío."""
        return self._estado

    @property
    def intentos(self) -> int:
        """Intentos fallidos hasta ahora."""
        return self._intentos

    @property
    def proximo_intento(self) -> datetime | None:
        """Cuándo toca intentarlo (None si ya no está pendiente)."""
        return self._proximo_intento

    @property
    def ultimo_error(self) -> str | None:
        """Último error del envío, o None."""
        return self._ultimo_error

    @property
    def enviada(self) -> datetime | None:
        """Cuándo se entregó al canal, o None."""
        return self._enviada

    def toca_enviar(self, ahora: datetime) -> bool:
        """Indica si está pendiente y ya ha llegado su hora.

        Args:
            ahora: Instante actual, con zona horaria.

        Returns:
            True si hay que intentar enviarla ahora.
        """
        return (
            self._estado is EstadoAviso.PENDIENTE
            and self._proximo_intento is not None
            and self._proximo_intento <= validar_instante(ahora, "Ahora")
        )

    def _exigir_pendiente(self) -> None:
        if self._estado is not EstadoAviso.PENDIENTE:
            raise ReglaIncumplida(f"La notificación ya está {self._estado.value.lower()}")

    def marcar_enviada(self, ahora: datetime) -> None:
        """Anota que el canal la aceptó.

        Args:
            ahora: Instante del envío, con zona horaria.

        Raises:
            ReglaIncumplida: Si no estaba pendiente.
        """
        self._exigir_pendiente()
        self._enviada = validar_instante(ahora, "El envío")
        self._estado = EstadoAviso.ENVIADA
        self._proximo_intento = None

    def anotar_fallo(self, error: str, ahora: datetime, *, definitivo: bool = False) -> None:
        """Anota un intento fallido y programa el siguiente, o la da por fallida.

        Args:
            error: Qué pasó (sin datos secretos); se recorta si es muy largo.
            ahora: Instante del intento, con zona horaria.
            definitivo: True si reintentar no serviría (p. ej. una dirección rechazada).

        Raises:
            ReglaIncumplida: Si no estaba pendiente.
        """
        self._exigir_pendiente()
        ahora = validar_instante(ahora, "Ahora")
        texto = validar_texto(error, "El error")
        self._ultimo_error = texto[: limites.ERROR_ENVIO]
        self._intentos += 1
        if definitivo or self._intentos >= self.MAX_INTENTOS:
            self._estado = EstadoAviso.FALLIDA
            self._proximo_intento = None
        else:
            self._proximo_intento = ahora + timedelta(minutes=self.ESPERAS_MINUTOS[self._intentos - 1])

    def descartar(self, motivo: str) -> None:
        """La deja sin enviar porque ya no tiene sentido.

        Args:
            motivo: Por qué (se guarda como último error para que el personal lo vea).

        Raises:
            ReglaIncumplida: Si no estaba pendiente.
        """
        self._exigir_pendiente()
        self._ultimo_error = validar_texto(motivo, "El motivo", limites.ERROR_ENVIO)
        self._estado = EstadoAviso.DESCARTADA
        self._proximo_intento = None

    def reintentar(self, ahora: datetime) -> None:
        """Vuelve a poner en cola una notificación fallida (lo pide el personal).

        Args:
            ahora: Instante actual, con zona horaria.

        Raises:
            ReglaIncumplida: Si no estaba fallida.
        """
        if self._estado is not EstadoAviso.FALLIDA:
            raise ReglaIncumplida("Solo se puede reintentar una notificación fallida")
        self._estado = EstadoAviso.PENDIENTE
        self._intentos = 0
        self._proximo_intento = validar_instante(ahora, "Ahora")

    def __str__(self) -> str:
        return (
            f"{self._prefijo_id()}{self._tipo.etiqueta} a {self._socio.nombre_completo} "
            f"por {self._canal.value.lower()}: {self._estado.value.lower()}"
        )


def _validar_datos(datos: Mapping[str, str]) -> dict[str, str]:
    """Copia los datos comprobando que son pares texto -> texto."""
    validar_tipo(datos, Mapping, "Los datos del aviso")
    copia = {}
    for clave, valor in datos.items():
        copia[validar_texto(clave, "Cada dato del aviso")] = validar_tipo(valor, str, f"El dato {clave}")
    return copia


# ============================================================ Plantillas
def huecos_de(texto: str) -> tuple[str, ...]:
    """Huecos ``{nombre}`` que aparecen en un texto, en orden y sin repetir.

    Args:
        texto: Texto de una plantilla.

    Returns:
        Los nombres de los huecos.
    """
    return tuple(dict.fromkeys(m.strip() for m in _HUECO.findall(texto)))


def rellenar(texto: str, datos: Mapping[str, str]) -> str:
    """Sustituye cada ``{hueco}`` por su valor. Solo sustituye: no evalúa nada.

    Args:
        texto: Texto con huecos.
        datos: Valor de cada hueco.

    Returns:
        El texto rellenado.

    Raises:
        KeyError: Si falta el valor de algún hueco.
    """
    return _HUECO.sub(lambda m: datos[m.group(1).strip()], texto)


class PlantillaAviso(Editable):
    """Texto de un tipo de aviso: asunto y cuerpo del email y texto corto del push.

    Los huecos (``{titulo}``) se comprueban al asignar: uno que no exista en ese tipo de aviso
    es un error, en vez de un correo con el hueco sin rellenar.

    Args:
        tipo: Tipo de aviso.
        asunto: Asunto del email.
        cuerpo: Cuerpo del email (texto plano).
        texto_push: Texto de la notificación en el móvil.
        activa: Si se envía este tipo de aviso.

    Raises:
        TypeError: Si algún argumento no es del tipo esperado.
        ValueError: Si algún texto está vacío, es muy largo o usa un hueco que no existe.
    """

    CAMPOS_EDITABLES = frozenset({"asunto", "cuerpo", "texto_push", "activa"})

    def __init__(self, tipo: TipoAviso, asunto: str, cuerpo: str, texto_push: str, activa: bool = True) -> None:
        self._tipo = validar_tipo(tipo, TipoAviso, "El tipo de aviso")
        self.asunto = asunto
        self.cuerpo = cuerpo
        self.texto_push = texto_push
        self.activa = activa

    @classmethod
    def por_defecto(cls, tipo: TipoAviso) -> PlantillaAviso:
        """Plantilla con el texto original de un tipo de aviso.

        Args:
            tipo: Tipo de aviso.

        Returns:
            Una plantilla nueva con el texto de fábrica.
        """
        asunto, cuerpo, push = TEXTOS_POR_DEFECTO[tipo]
        return cls(tipo, asunto, cuerpo, push)

    def _texto(self, valor: str, campo: str, maximo: int) -> str:
        texto = validar_texto(valor, campo, maximo)
        sobran = [h for h in huecos_de(texto) if h not in self._tipo.huecos]
        if sobran:
            raise ValueError(
                f"{campo}: {{{sobran[0]}}} no existe en este aviso. "
                f"Puedes usar: {', '.join('{' + h + '}' for h in self._tipo.huecos)}"
            )
        return texto

    @property
    def tipo(self) -> TipoAviso:
        """Tipo de aviso (identidad: no cambia)."""
        return self._tipo

    @property
    def asunto(self) -> str:
        """Asunto del email.

        Raises:
            ValueError: Al asignar, si está vacío, es muy largo o usa un hueco que no existe.
        """
        return self._asunto

    @asunto.setter
    def asunto(self, valor: str) -> None:
        texto = self._texto(valor, "El asunto", limites.ASUNTO_AVISO)
        if "\n" in texto or "\r" in texto:
            raise ValueError("El asunto debe ir en una sola línea")
        self._asunto = texto

    @property
    def cuerpo(self) -> str:
        """Cuerpo del email, en texto plano.

        Raises:
            ValueError: Al asignar, si está vacío, es muy largo o usa un hueco que no existe.
        """
        return self._cuerpo

    @cuerpo.setter
    def cuerpo(self, valor: str) -> None:
        self._cuerpo = self._texto(valor, "El cuerpo", limites.CUERPO_AVISO)

    @property
    def texto_push(self) -> str:
        """Texto corto de la notificación en el móvil.

        Raises:
            ValueError: Al asignar, si está vacío, es muy largo o usa un hueco que no existe.
        """
        return self._texto_push

    @texto_push.setter
    def texto_push(self, valor: str) -> None:
        self._texto_push = self._texto(valor, "El texto del push", limites.TEXTO_PUSH)

    @property
    def activa(self) -> bool:
        """Si se envía este tipo de aviso.

        Raises:
            TypeError: Al asignar, si no es bool.
        """
        return self._activa

    @activa.setter
    def activa(self, valor: bool) -> None:
        self._activa = validar_tipo(valor, bool, "Activa")

    def componer(self, datos: Mapping[str, str]) -> tuple[str, str, str]:
        """Rellena los tres textos con los datos de un aviso.

        Args:
            datos: Valor de cada hueco.

        Returns:
            Asunto, cuerpo y texto del push. El push se recorta (con "…") si al rellenarlo
            pasa de lo que cabe en el móvil.

        Raises:
            KeyError: Si falta el valor de algún hueco.
        """
        push = rellenar(self._texto_push, datos)
        if len(push) > limites.TEXTO_PUSH:
            push = push[: limites.TEXTO_PUSH - 1].rstrip() + "…"
        return rellenar(self._asunto, datos), rellenar(self._cuerpo, datos), push

    def __str__(self) -> str:
        return f"Plantilla «{self._tipo.etiqueta}»{'' if self._activa else ' (desactivada)'}"


TEXTOS_POR_DEFECTO: Mapping[TipoAviso, tuple[str, str, str]] = MappingProxyType(
    {
        TipoAviso.VENCE_PRONTO: (
            "Tu préstamo vence el {fecha_limite}",
            "Hola, {nombre}:\n\nTe recordamos que «{titulo}» vence el {fecha_limite} (dentro de {dias} días).\n\n"
            "Si aún lo estás usando, puedes renovarlo desde Mi biblioteca, siempre que nadie lo esté esperando:\n"
            "{enlace_portal}\n\nUn saludo,\n{biblioteca}",
            "«{titulo}» vence el {fecha_limite}. Toca para renovarlo.",
        ),
        TipoAviso.RETRASO: (
            "Préstamo vencido: {titulo}",
            "Hola, {nombre}:\n\n«{titulo}» vencía el {fecha_limite} y lleva {dias_retraso} días de retraso. "
            "La multa acumulada hasta hoy es de {multa} y sigue creciendo cada día hasta que lo devuelvas.\n\n"
            "Mientras tanto no puedes llevarte otros préstamos ni renovar. Puedes devolverlo en el mostrador.\n\n"
            "Un saludo,\n{biblioteca}",
            "«{titulo}» lleva {dias_retraso} días de retraso. Multa hasta hoy: {multa}.",
        ),
        TipoAviso.COPIA_APARTADA: (
            "Te toca: «{titulo}» te espera",
            "Hola, {nombre}:\n\nHa quedado libre una copia de «{titulo}» y eres el primero de la lista de espera. "
            "Te la hemos apartado en el mostrador.\n\nTienes {dias} días para aceptarla, hasta el {fecha_limite} incluido. "
            "Cuando la aceptes te la guardamos unos días más para que pases a recogerla; el préstamo empieza el día que "
            "te la lleves.\n\nAcéptala, o dinos que ya no la quieres, en Mi biblioteca:\n{enlace_portal}\n\n"
            "Si no respondes a tiempo, pasará a la siguiente persona de la lista.\n\nUn saludo,\n{biblioteca}",
            "Te toca: «{titulo}» te espera. Acéptala antes del {fecha_limite}.",
        ),
        TipoAviso.RECORDATORIO_TURNO: (
            "Recuerda: tienes «{titulo}» apartada para ti",
            "Hola, {nombre}:\n\nTe recordamos que tienes apartada «{titulo}» y aún no nos has dicho si la quieres. "
            "Te quedan {dias} días para aceptarla, hasta el {fecha_limite} incluido.\n\n"
            "Puedes aceptarla o renunciar en Mi biblioteca:\n{enlace_portal}\n\nUn saludo,\n{biblioteca}",
            "Te quedan {dias} días para aceptar «{titulo}».",
        ),
        TipoAviso.ULTIMO_DIA_TURNO: (
            "ÚLTIMO DÍA: acepta hoy «{titulo}» o perderás tu turno",
            "Hola, {nombre}:\n\nHOY, {fecha_limite}, ES EL ÚLTIMO DÍA para aceptar «{titulo}».\n\n"
            "Si no la aceptas hoy, PERDERÁS TU TURNO: la copia pasará a la siguiente persona de la lista de espera "
            "y, si la quieres más adelante, tendrás que volver a apuntarte al final.\n\n"
            "Acéptala ahora en Mi biblioteca:\n{enlace_portal}\n\nUn saludo,\n{biblioteca}",
            "ÚLTIMO DÍA: si no aceptas hoy «{titulo}», perderás tu turno.",
        ),
        TipoAviso.RECOGER_MANANA: (
            "Mañana acaba el plazo para recoger «{titulo}»",
            "Hola, {nombre}:\n\nAceptaste «{titulo}» y te la guardamos en el mostrador hasta mañana, {fecha_limite}. "
            "Ven con tu carnet a recogerla: si no pasas, pasará a la siguiente persona de la lista.\n\n"
            "Un saludo,\n{biblioteca}",
            "Mañana ({fecha_limite}) acaba el plazo para recoger «{titulo}».",
        ),
        TipoAviso.CARGO: (
            "Cargo de {importe} por «{titulo}»",
            "Hola, {nombre}:\n\nAl devolver «{titulo}» se te ha anotado un cargo de {importe} ({motivo}).\n\n"
            "Puedes pagarlo en el mostrador. Mientras esté pendiente no podrás llevarte préstamos nuevos ni renovar. "
            "Tienes el detalle en Mi biblioteca:\n{enlace_portal}\n\nUn saludo,\n{biblioteca}",
            "Cargo de {importe} por «{titulo}» ({motivo}).",
        ),
        TipoAviso.CODIGO_ACCESO: (
            "Tu código de acceso a Mi biblioteca",
            "Hola, {nombre}:\n\nTu código de acceso es: {codigo}\n\nÚsalo con tu número de carnet en {enlace_portal} "
            "para crear tu cuenta o poner una contraseña nueva. Sirve una sola vez, hasta el {caduca}.\n\n"
            "Si no lo has pedido tú, avisa en el mostrador.\n\n{biblioteca}",
            "Tu código de acceso está en tu email.",
        ),
        TipoAviso.ACTIVIDAD_INSCRITO: (
            "Inscripción confirmada: {titulo}",
            "Hola, {nombre}:\n\nTienes plaza en «{titulo}», el {fecha} a las {hora}, en {lugar}.\n\n"
            "Si al final no puedes venir, date de baja en Mi biblioteca para que la plaza pase a otra persona:\n"
            "{enlace_portal}\n\nUn saludo,\n{biblioteca}",
            "Tienes plaza en «{titulo}», el {fecha} a las {hora}.",
        ),
        TipoAviso.PLAZA_ACTIVIDAD: (
            "Ya tienes plaza en «{titulo}»",
            "Hola, {nombre}:\n\nSe ha liberado una plaza y era tuya por la lista de espera: ya estás inscrito en "
            "«{titulo}», el {fecha} a las {hora}, en {lugar}.\n\nSi ya no puedes venir, date de baja en Mi biblioteca "
            "para que pase a la siguiente persona:\n{enlace_portal}\n\nUn saludo,\n{biblioteca}",
            "Ya tienes plaza en «{titulo}», el {fecha} a las {hora}.",
        ),
        TipoAviso.ACTIVIDAD_CANCELADA: (
            "Cancelada: {titulo} ({fecha})",
            "Hola, {nombre}:\n\nSentimos avisarte de que «{titulo}», prevista el {fecha} a las {hora}, se ha "
            "cancelado.\n\nMotivo: {motivo}\n\nPuedes ver otras actividades en Mi biblioteca:\n{enlace_portal}\n\n"
            "Un saludo,\n{biblioteca}",
            "Se ha cancelado «{titulo}» ({fecha}): {motivo}",
        ),
        TipoAviso.RECUERDA_ACTIVIDAD: (
            "Mañana: {titulo}",
            "Hola, {nombre}:\n\nTe recordamos que mañana, {fecha}, a las {hora}, tienes «{titulo}» en {lugar}.\n\n"
            "Si no puedes venir, date de baja en Mi biblioteca para que otra persona aproveche la plaza:\n"
            "{enlace_portal}\n\nUn saludo,\n{biblioteca}",
            "Mañana a las {hora}: «{titulo}» en {lugar}.",
        ),
        TipoAviso.VALORAR_ACTIVIDAD: (
            "¿Qué te pareció «{titulo}»?",
            "Hola, {nombre}:\n\nGracias por venir a «{titulo}» el {fecha}. Nos ayuda mucho saber qué te pareció: "
            "puedes valorarla con estrellas y, si quieres, dejarnos un comentario (solo lo lee el personal).\n\n"
            "{enlace_portal}\n\nUn saludo,\n{biblioteca}",
            "¿Qué te pareció «{titulo}»? Valórala en Mi biblioteca.",
        ),
        TipoAviso.BAJA_INACTIVIDAD: (
            "Tu carnet caducó: el {fecha_baja} se dará de baja",
            "Hola, {nombre}:\n\nTu carnet de la biblioteca caducó el {caducidad} y no se ha renovado. Para no guardar "
            "datos que ya no hacen falta, el {fecha_baja} se te dará de baja y, pasado el plazo de conservación, "
            "se borrarán tus datos personales.\n\nSi quieres seguir siendo socio, renueva el carnet en el mostrador "
            "antes de esa fecha. Si no, no tienes que hacer nada.\n\nUn saludo,\n{biblioteca}",
            "Tu carnet caducó: el {fecha_baja} se dará de baja si no lo renuevas.",
        ),
    }
)


# ============================================================ Ajustes
class AjustesAvisos(Editable):
    """Plazos, hora y pie de los avisos de una biblioteca.

    Empiezan desactivados: no se envía nada hasta que el personal los activa, y entonces solo
    por lo que ocurra desde ese día (``activo_desde``), no por cosas antiguas.

    Raises:
        TypeError: Al asignar, si algún valor no es del tipo esperado.
        ValueError: Al asignar, si algún valor está fuera de su rango.
    """

    CAMPOS_EDITABLES = frozenset(
        {
            "hora_envio",
            "dias_antes_vencimiento",
            "dias_entre_retrasos",
            "max_avisos_retraso",
            "avisar_recoger",
            "pie",
            "meses_conservar",
        }
    )

    def __init__(self) -> None:
        self._activo = False
        self._activo_desde: date | None = None
        self._ultima_diaria: date | None = None
        self.hora_envio = 9
        self.dias_antes_vencimiento = 2
        self.dias_entre_retrasos = 7
        self.max_avisos_retraso = 3
        self.avisar_recoger = True
        self.pie = ""
        self.meses_conservar = 12

    @classmethod
    def restaurar(
        cls, *, activo: bool, activo_desde: date | None, ultima_diaria: date | None, **campos: object
    ) -> AjustesAvisos:
        """Reconstruye los ajustes guardados.

        Args:
            activo: Si los avisos están activos.
            activo_desde: Desde qué día se avisa (None si nunca se activaron).
            ultima_diaria: Último día en que se hizo la tarea diaria.
            **campos: Valores de CAMPOS_EDITABLES.

        Returns:
            Los ajustes.

        Raises:
            TypeError: Si algún dato no es del tipo esperado.
            ValueError: Si algún dato no es válido o el activo no tiene fecha de inicio.
        """
        ajustes = cls()
        ajustes.editar(**campos)
        ajustes._activo = validar_tipo(activo, bool, "Activo")
        ajustes._activo_desde = validar_opcional(activo_desde, validar_fecha, "Activo desde")
        ajustes._ultima_diaria = validar_opcional(ultima_diaria, validar_fecha, "La última tarea diaria")
        if ajustes._activo and ajustes._activo_desde is None:
            raise ValueError("Unos avisos activos necesitan la fecha desde la que se avisa")
        return ajustes

    @property
    def activo(self) -> bool:
        """Si se envían avisos. Solo cambia con ``activar`` y ``pausar``."""
        return self._activo

    @property
    def activo_desde(self) -> date | None:
        """Día desde el que se avisa: lo anterior no genera avisos."""
        return self._activo_desde

    @property
    def desde(self) -> date:
        """Día desde el que se avisa, para el barrido (que solo trabaja con los avisos activos).

        Raises:
            ReglaIncumplida: Si los avisos no se han activado nunca.
        """
        if self._activo_desde is None:
            raise ReglaIncumplida("Los avisos no están activos")
        return self._activo_desde

    @property
    def ultima_diaria(self) -> date | None:
        """Último día en que se hizo la tarea diaria."""
        return self._ultima_diaria

    def activar(self, hoy: date) -> None:
        """Activa los avisos desde hoy. Si ya estaban activos, no cambia nada.

        Args:
            hoy: Día de la activación (en Madrid).

        Raises:
            TypeError: Si no es una fecha.
        """
        hoy = validar_fecha(hoy, "Hoy")
        if not self._activo:
            # Tras una pausa tampoco se avisa de lo ocurrido mientras estuvo parado.
            self._activo, self._activo_desde = True, hoy

    def pausar(self) -> None:
        """Deja de enviar avisos (los pendientes esperan a que se activen de nuevo)."""
        self._activo = False

    def toca_diaria(self, hoy: date, hora: int) -> bool:
        """Indica si hay que hacer la tarea diaria.

        Args:
            hoy: Día actual en Madrid.
            hora: Hora actual en Madrid (0-23).

        Returns:
            True si están activos, ya es la hora de envío y hoy aún no se hizo.
        """
        return self._activo and hora >= self.hora_envio and self._ultima_diaria != hoy

    def anotar_diaria(self, hoy: date) -> None:
        """Anota que la tarea diaria de hoy ya se hizo.

        Args:
            hoy: Día actual en Madrid.
        """
        self._ultima_diaria = validar_fecha(hoy, "Hoy")

    @property
    def hora_envio(self) -> int:
        """Hora (0-23, en Madrid) a la que sale la tarea diaria.

        Raises:
            ValueError: Al asignar, si no está entre 0 y 23.
        """
        return self._hora_envio

    @hora_envio.setter
    def hora_envio(self, valor: int) -> None:
        self._hora_envio = validar_entero(valor, "La hora de envío", minimo=0, maximo=23)

    @property
    def dias_antes_vencimiento(self) -> int:
        """Días antes del vencimiento en que se avisa (1-30).

        Raises:
            ValueError: Al asignar, si no está entre 1 y 30.
        """
        return self._dias_antes

    @dias_antes_vencimiento.setter
    def dias_antes_vencimiento(self, valor: int) -> None:
        self._dias_antes = validar_entero(valor, "Los días de antelación", minimo=1, maximo=30)

    @property
    def dias_entre_retrasos(self) -> int:
        """Cada cuántos días se repite el aviso de retraso (1-30).

        Raises:
            ValueError: Al asignar, si no está entre 1 y 30.
        """
        return self._dias_entre_retrasos

    @dias_entre_retrasos.setter
    def dias_entre_retrasos(self, valor: int) -> None:
        self._dias_entre_retrasos = validar_entero(valor, "Los días entre avisos de retraso", minimo=1, maximo=30)

    @property
    def max_avisos_retraso(self) -> int:
        """Cuántos avisos de retraso como máximo (0 = ninguno, hasta 10).

        Raises:
            ValueError: Al asignar, si no está entre 0 y 10.
        """
        return self._max_avisos_retraso

    @max_avisos_retraso.setter
    def max_avisos_retraso(self, valor: int) -> None:
        self._max_avisos_retraso = validar_entero(valor, "Los avisos de retraso", minimo=0, maximo=10)

    @property
    def avisar_recoger(self) -> bool:
        """Si se avisa el día antes de que caduque una copia apartada.

        Raises:
            TypeError: Al asignar, si no es bool.
        """
        return self._avisar_recoger

    @avisar_recoger.setter
    def avisar_recoger(self, valor: bool) -> None:
        self._avisar_recoger = validar_tipo(valor, bool, "Avisar para recoger")

    @property
    def pie(self) -> str:
        """Texto al final de cada email (horario, teléfono...). Puede estar vacío.

        Raises:
            ValueError: Al asignar, si es muy largo.
        """
        return self._pie

    @pie.setter
    def pie(self, valor: str) -> None:
        texto = validar_tipo(valor, str, "El pie").strip()
        if len(texto) > limites.PIE_AVISOS:
            raise ValueError(f"El pie no puede pasar de {limites.PIE_AVISOS} caracteres")
        self._pie = texto

    @property
    def meses_conservar(self) -> int:
        """Meses que se guarda el registro de avisos enviados (1-60).

        Raises:
            ValueError: Al asignar, si no está entre 1 y 60.
        """
        return self._meses_conservar

    @meses_conservar.setter
    def meses_conservar(self, valor: int) -> None:
        self._meses_conservar = validar_entero(valor, "Los meses que se conserva el registro", minimo=1, maximo=60)

    def numero_de_retraso(self, dias_retraso: int) -> int | None:
        """Qué aviso de retraso toca según los días de retraso.

        El 1.º sale el primer día de retraso; el 2.º, ``dias_entre_retrasos`` después, etc.
        Si un día no se hizo la tarea, el siguiente lo recupera (la clave evita repetirlo).

        Args:
            dias_retraso: Días de retraso (1 o más).

        Returns:
            El número de aviso (1, 2...) o None si ya se enviaron todos o no hay retraso.
        """
        if dias_retraso < 1:
            return None
        numero = (dias_retraso - 1) // self._dias_entre_retrasos + 1
        return numero if numero <= self._max_avisos_retraso else None


# ============================================================ Suscripciones push
class SuscripcionPush(EntidadConId):
    """Dispositivo en el que el socio activó las notificaciones (web push).

    Args:
        socio: Socio.
        endpoint: Dirección del servicio push del navegador (https).
        p256dh: Clave pública del navegador para cifrar.
        auth: Secreto de autenticación del navegador.
        dispositivo: Descripción para el socio ("Android · Chrome").
        creada: Instante de alta, con zona horaria.

    Raises:
        TypeError: Si algún argumento no es del tipo esperado.
        ValueError: Si algún dato está vacío, es muy largo o el endpoint no es https.
    """

    def __init__(self, socio: Socio, endpoint: str, p256dh: str, auth: str, dispositivo: str, creada: datetime) -> None:
        self._socio = validar_tipo(socio, Socio, "El socio")
        validar_texto(endpoint, "El endpoint", limites.ENDPOINT_PUSH)
        self._endpoint = validar_patron(endpoint, r"https://\S+", "El endpoint", "https://...")
        self._p256dh = validar_patron(
            validar_texto(p256dh, "La clave p256dh", limites.CLAVE_PUSH),
            r"[A-Za-z0-9_\-=]+",
            "La clave p256dh",
            "base64url",
        )
        self._auth = validar_patron(
            validar_texto(auth, "La clave auth", limites.CLAVE_PUSH), r"[A-Za-z0-9_\-=]+", "La clave auth", "base64url"
        )
        self._dispositivo = validar_texto(dispositivo, "El dispositivo", limites.DISPOSITIVO)
        self._creada = validar_instante(creada, "La creación")
        self._id = None

    @property
    def socio(self) -> Socio:
        """Socio."""
        return self._socio

    @property
    def endpoint(self) -> str:
        """Dirección del servicio push."""
        return self._endpoint

    @property
    def p256dh(self) -> str:
        """Clave pública del navegador."""
        return self._p256dh

    @property
    def auth(self) -> str:
        """Secreto de autenticación del navegador."""
        return self._auth

    @property
    def dispositivo(self) -> str:
        """Descripción del dispositivo."""
        return self._dispositivo

    @property
    def creada(self) -> datetime:
        """Cuándo se activó (UTC)."""
        return self._creada

    def __str__(self) -> str:
        return f"{self._prefijo_id()}push de {self._socio.nombre_completo} en {self._dispositivo}"
