"""Avisos al socio: qué toca enviar (barrido), entregarlo por cada canal (repartidor) y la configuración.

Patrón de bandeja de salida: nadie envía un correo en mitad de una operación. El barrido lee el
estado (préstamos, copias apartadas, cargos) y apunta cada aviso con una clave única; el
repartidor entrega los pendientes y reintenta los fallos. La ``Biblioteca`` no sabe nada de esto.

- Cada pocos minutos (``barrer``): copias apartadas, cargos nuevos, plazas en actividades
  (inscripción o desde la lista de espera) y actividades canceladas; una vez al día, a la hora
  configurada en Madrid, los vencimientos, retrasos, "recoger mañana", "mañana tienes una
  actividad" y "¿qué te pareció?".
- ``repartir``: cada pendiente se vuelve a comprobar (¿sigue teniendo sentido?) y se entrega a su
  ``CanalAviso``. Cada envío va en su propia transacción.
- El código de acceso no pasa por la cola: se envía al momento y el registro no guarda el código.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Protocol

from ..dominio import utilidades
from ..dominio.actividades import Actividad, EstadoInscripcion, Inscripcion
from ..dominio.cuentas import CodigoAcceso
from ..dominio.ejemplares import EstadoFisico
from ..dominio.errores import NoEncontrado, ReglaIncumplida
from ..dominio.notificaciones import (
    AjustesAvisos,
    Canal,
    EstadoAviso,
    Notificacion,
    PlantillaAviso,
    SuscripcionPush,
    TipoAviso,
)
from ..dominio.prestamos import Prestamo
from ..dominio.reservas import AvisoReserva
from ..dominio.socios import EstadoSocio, Socio
from ..dominio.utilidades import ZONA_HORARIA, fecha_local, formatear_euros, inicio_del_dia
from ..dominio.validaciones import validar_email, validar_instante, validar_texto, validar_tipo
from .paginacion import LIMITE_POR_DEFECTO, Pagina, validar_pagina
from .puertos import UnidadDeTrabajo

# Pantalla de Mi biblioteca que abre cada aviso al tocar el push.
PANTALLAS = {
    TipoAviso.VENCE_PRONTO: "#/prestamos",
    TipoAviso.RETRASO: "#/prestamos",
    TipoAviso.COPIA_APARTADA: "#/reservas",
    TipoAviso.RECORDATORIO_TURNO: "#/reservas",
    TipoAviso.ULTIMO_DIA_TURNO: "#/reservas",
    TipoAviso.RECOGER_MANANA: "#/reservas",
    TipoAviso.CARGO: "#/multas",
    TipoAviso.CODIGO_ACCESO: "",
    TipoAviso.ACTIVIDAD_INSCRITO: "#/actividades",
    TipoAviso.PLAZA_ACTIVIDAD: "#/actividades",
    TipoAviso.ACTIVIDAD_CANCELADA: "#/actividades",
    TipoAviso.RECUERDA_ACTIVIDAD: "#/actividades",
    TipoAviso.VALORAR_ACTIVIDAD: "#/actividades",
}
# Avisos de una plaza en una actividad: dejan de valer si se da de baja, se cancela o ya empezó.
TIPOS_PLAZA = frozenset({TipoAviso.ACTIVIDAD_INSCRITO, TipoAviso.PLAZA_ACTIVIDAD, TipoAviso.RECUERDA_ACTIVIDAD})
# Avisos de una copia apartada: dejan de valer si la recoge, renuncia o (los del turno) la acepta.
TIPOS_TURNO = frozenset(
    {TipoAviso.COPIA_APARTADA, TipoAviso.RECORDATORIO_TURNO, TipoAviso.ULTIMO_DIA_TURNO, TipoAviso.RECOGER_MANANA}
)
ENVIOS_POR_TANDA = 30
DIAS_RECIENTES = 7  # Plazas y cancelaciones se miran solo en la última semana: el barrido corre cada pocos minutos.
DIAS_POR_MES = 30

# Datos inventados para la vista previa de las plantillas.
EJEMPLO = {
    "nombre": "Ana",
    "titulo": "Don Quijote de la Mancha",
    "fecha_limite": "09/12/2026",
    "dias": "2",
    "dias_retraso": "3",
    "multa": "0,60 €",
    "importe": "0,60 €",
    "motivo": "3 días de retraso",
    "codigo": "K7M2-Q9XD",
    "caduca": "09/12/2026 a las 14:30",
    "fecha": "11/12/2026",
    "hora": "18:00",
    "lugar": "Sala polivalente",
}


@dataclass(frozen=True, slots=True)
class Mensaje:
    """Lo que viaja a un canal: textos ya rellenados.

    Attributes:
        asunto: Asunto (email) o título (push).
        texto: Texto completo, con el pie (email).
        texto_push: Texto corto (push).
        enlace: Dirección que abre el push al tocarlo.
        remitente: Nombre de la biblioteca, para el "De:" del email y el título del push.
    """

    asunto: str
    texto: str
    texto_push: str
    enlace: str
    remitente: str


class ErrorEnvio(Exception):
    """El canal no pudo entregar el aviso.

    Args:
        mensaje: Qué pasó, sin datos secretos.
        definitivo: True si reintentar no serviría (p. ej. dirección rechazada).
    """

    def __init__(self, mensaje: str, *, definitivo: bool = False) -> None:
        super().__init__(mensaje)
        self.definitivo = definitivo


class SuscripcionCaducada(ErrorEnvio):
    """El servicio push dice que ese dispositivo ya no existe (se borra la suscripción)."""

    def __init__(self) -> None:
        super().__init__("El dispositivo ya no acepta notificaciones", definitivo=True)


class CanalAviso(Protocol):
    """Adaptador de un canal de envío (email, push, consola...).

    Attributes:
        canal: Qué canal cumple.
    """

    canal: Canal

    def enviar(self, destino: str | SuscripcionPush, mensaje: Mensaje) -> None:
        """Entrega un mensaje.

        Args:
            destino: Email (canal EMAIL) o suscripción del dispositivo (canal PUSH).
            mensaje: Textos ya rellenados.

        Raises:
            ErrorEnvio: Si no se pudo entregar (``SuscripcionCaducada`` si el dispositivo ya no existe).
        """
        ...


@dataclass(frozen=True, slots=True)
class Resumen:
    """Cómo van los avisos, para la pantalla Mensajes.

    Attributes:
        activo: Si se están enviando.
        canales: Canales configurados en el servidor.
        pendientes: En cola.
        fallidas: Fallidas (necesitan revisión).
        enviadas_semana: Enviadas en los últimos 7 días.
    """

    activo: bool
    canales: tuple[Canal, ...]
    pendientes: int
    fallidas: int
    enviadas_semana: int


@dataclass(frozen=True, slots=True)
class Reparto:
    """Resultado de una ronda del repartidor.

    Attributes:
        enviadas: Entregadas a su canal.
        reintentar: Fallaron y se reintentarán.
        fallidas: Fallaron del todo.
        descartadas: Ya no tenían sentido.
    """

    enviadas: int = 0
    reintentar: int = 0
    fallidas: int = 0
    descartadas: int = 0


def _fecha(dia: date) -> str:
    return dia.strftime("%d/%m/%Y")


def _referencia(prestamo: Prestamo) -> str:
    """Identifica un préstamo en las claves: copia, socio y día de salida."""
    return f"{prestamo.ejemplar.codigo_barras}:{prestamo.socio.id}:{prestamo.fecha_salida.isoformat()}"


class ServicioAvisos:
    """Avisos al socio: barrido, reparto, código de acceso por email, configuración y vista previa.

    Args:
        uow: Unidad de trabajo.
        canales: Adaptador de cada canal disponible (los que falten no se usan).
        nombre_biblioteca: Nombre que firma los avisos.
        url_publica: Dirección pública de la web (p. ej. https://biblioteca.ejemplo.es), para los enlaces.
        liberar_caducados: Qué hacer al empezar la tarea diaria con las copias apartadas caducadas
            (normalmente ``Biblioteca.liberar_avisos_caducados``), o None.
        plazos_privacidad: Qué hacer en cada barrido, aunque los avisos estén en pausa, para aplicar
            los plazos de conservación (normalmente ``ServicioPrivacidad.aplicar_plazos``, que solo
            actúa una vez al día), o None.
        por_dar_de_baja: Socios que se darán de baja por carnet caducado y cuándo, para avisarles en
            la tarea diaria (normalmente ``ServicioPrivacidad.socios_por_dar_de_baja``), o None.

    Raises:
        TypeError: Si algún argumento no es del tipo esperado.
        ValueError: Si el nombre o la URL están vacíos.
    """

    def __init__(
        self,
        uow: UnidadDeTrabajo,
        canales: Mapping[Canal, CanalAviso],
        *,
        nombre_biblioteca: str,
        url_publica: str,
        liberar_caducados: Callable[[date], object] | None = None,
        plazos_privacidad: Callable[[date], object] | None = None,
        por_dar_de_baja: Callable[[date], Iterable[tuple[Socio, date]]] | None = None,
    ) -> None:
        self._uow = validar_tipo(uow, UnidadDeTrabajo, "La unidad de trabajo")
        self._canales = dict(canales)
        self._nombre = validar_texto(nombre_biblioteca, "El nombre de la biblioteca")
        self._url = validar_texto(url_publica, "La URL pública").rstrip("/")
        self._liberar = liberar_caducados
        self._plazos_privacidad = plazos_privacidad
        self._por_dar_de_baja = por_dar_de_baja

    @property
    def canales(self) -> tuple[Canal, ...]:
        """Canales disponibles."""
        return tuple(self._canales)

    # ------------------------------------------------------------ barrido
    def barrer(self, ahora: datetime | None = None) -> int:
        """Apunta los avisos que tocan. Se puede llamar tantas veces como se quiera: no duplica.

        Args:
            ahora: Instante actual. Por defecto, el reloj.

        Returns:
            Cuántas notificaciones nuevas se han apuntado.
        """
        ahora = validar_instante(ahora or utilidades.ahora_utc(), "Ahora")
        hoy, hora = fecha_local(ahora), ahora.astimezone(ZONA_HORARIA).hour
        if self._plazos_privacidad is not None:
            self._plazos_privacidad(hoy)  # Su propia transacción, y también con los avisos en pausa.
        with self._uow:
            ajustes = self._uow.config_avisos.ajustes()
            if not ajustes.activo:
                return 0
            diaria = ajustes.toca_diaria(hoy, hora)
            if diaria and self._liberar is not None:
                self._liberar(hoy)  # Las copias que pasan al siguiente se avisan en este mismo barrido.
            nuevas = (
                self._apartadas(ajustes, ahora)
                + self._cargos(ajustes, ahora)
                + self._plazas(ajustes, ahora)
                + self._canceladas(ajustes, ahora)
            )
            if diaria:
                nuevas += self._diaria(ajustes, hoy, ahora)
                ajustes.anotar_diaria(hoy)
                limite = ahora - timedelta(days=DIAS_POR_MES * ajustes.meses_conservar)
                self._uow.notificaciones.borrar_anteriores(limite)
        return nuevas

    def _apartadas(self, ajustes: AjustesAvisos, ahora: datetime) -> int:
        """Día 1 del turno: se avisa en cuanto se aparta la copia (si aún no la ha aceptado)."""
        nuevas = 0
        for aviso in self._uow.avisos.todos():
            if aviso.fecha >= ajustes.desde and not aviso.aceptado:
                nuevas += self._apuntar(
                    aviso.socio,
                    TipoAviso.COPIA_APARTADA,
                    self._clave_aviso("apartada", aviso),
                    self._datos_aviso(aviso, aviso.fecha),
                    ahora,
                )
        return nuevas

    def _cargos(self, ajustes: AjustesAvisos, ahora: datetime) -> int:
        nuevas = 0
        for prestamo in self._uow.prestamos.devueltos_desde(ajustes.desde):
            if prestamo.multa and prestamo.fecha_devolucion is not None:  # Siempre la tiene: está devuelto.
                if prestamo.estado_al_devolver is EstadoFisico.DANADO:
                    motivo = "copia dañada: valor de reposición"
                else:
                    dias = prestamo.dias_retraso(prestamo.fecha_devolucion)
                    motivo = f"{dias} día{'s' if dias != 1 else ''} de retraso"
                datos = {"titulo": prestamo.obra.titulo, "importe": formatear_euros(prestamo.multa), "motivo": motivo}
                nuevas += self._apuntar(prestamo.socio, TipoAviso.CARGO, f"cargo:{_referencia(prestamo)}", datos, ahora)
        return nuevas

    def _diaria(self, ajustes: AjustesAvisos, hoy: date, ahora: datetime) -> int:
        nuevas = 0
        for prestamo in self._uow.prestamos.activos():
            ref, datos = _referencia(prestamo), self._datos_prestamo(prestamo)
            if (prestamo.fecha_limite - hoy).days == ajustes.dias_antes_vencimiento:
                datos["dias"] = str(ajustes.dias_antes_vencimiento)
                nuevas += self._apuntar(
                    prestamo.socio,
                    TipoAviso.VENCE_PRONTO,
                    f"vence:{ref}:{prestamo.fecha_limite.isoformat()}",
                    datos,
                    ahora,
                )
            retraso = prestamo.dias_retraso(hoy)
            numero = ajustes.numero_de_retraso(retraso)
            # Solo retrasos que tocaban desde la activación: no se escribe por lo antiguo.
            toco = (
                None
                if numero is None
                else prestamo.fecha_limite + timedelta(days=1 + (numero - 1) * ajustes.dias_entre_retrasos)
            )
            if toco is not None and toco >= ajustes.desde:
                datos |= {
                    "dias_retraso": str(retraso),
                    "multa": formatear_euros(prestamo.ejemplar.calcular_multa(retraso)),
                }
                nuevas += self._apuntar(prestamo.socio, TipoAviso.RETRASO, f"retraso:{ref}:{numero}", datos, ahora)
        for aviso in self._uow.avisos.todos():
            nuevas += self._turno(aviso, ajustes, hoy, ahora)
        return nuevas + self._actividades_del_dia(hoy, ahora) + self._bajas_previstas(hoy, ahora)

    def _bajas_previstas(self, hoy: date, ahora: datetime) -> int:
        """Aviso de baja por carnet caducado, un mes antes (uno por cada caducidad del carnet)."""
        if self._por_dar_de_baja is None:
            return 0
        nuevas = 0
        for socio, fecha_baja in self._por_dar_de_baja(hoy):
            datos = {"fecha_baja": _fecha(fecha_baja), "caducidad": _fecha(socio.caducidad_carnet)}
            nuevas += self._apuntar(
                socio,
                TipoAviso.BAJA_INACTIVIDAD,
                f"inactividad:{socio.id}:{socio.caducidad_carnet.isoformat()}",
                datos,
                ahora,
            )
        return nuevas

    # ------------------------------------------------------------ actividades
    def _plazas(self, ajustes: AjustesAvisos, ahora: datetime) -> int:
        """Plaza conseguida (al apuntarse o desde la lista de espera) en una actividad que aún no empezó."""
        nuevas = 0
        for inscripcion in self._uow.actividades.con_plaza_desde(self._reciente(ajustes, ahora)):
            actividad = inscripcion.actividad
            if actividad.cancelada or actividad.empezada(ahora):
                continue
            tipo, prefijo = (
                (TipoAviso.PLAZA_ACTIVIDAD, "plaza")
                if inscripcion.desde_espera
                else (TipoAviso.ACTIVIDAD_INSCRITO, "inscrito")
            )
            nuevas += self._apuntar(
                inscripcion.socio,
                tipo,
                self._clave_plaza(prefijo, inscripcion),
                self._datos_inscripcion(inscripcion),
                ahora,
            )
        return nuevas

    def _canceladas(self, ajustes: AjustesAvisos, ahora: datetime) -> int:
        """Actividad cancelada: a quien tenía plaza y a quien esperaba, con el motivo."""
        nuevas = 0
        for actividad in self._uow.actividades.canceladas_desde(self._reciente(ajustes, ahora)):
            if actividad.terminada(ahora):
                continue
            datos = self._datos_actividad(actividad) | {"motivo": actividad.motivo_cancelacion or ""}
            for inscripcion in self._uow.actividades.inscripciones(actividad.id_guardado):
                if inscripcion.estado is not EstadoInscripcion.BAJA:
                    nuevas += self._apuntar(
                        inscripcion.socio,
                        TipoAviso.ACTIVIDAD_CANCELADA,
                        f"cancelada:{actividad.id}:{inscripcion.socio.id}",
                        datos,
                        ahora,
                    )
        return nuevas

    def _actividades_del_dia(self, hoy: date, ahora: datetime) -> int:
        """Tarea diaria: "mañana tienes..." a quien tiene plaza y "¿qué te pareció?" a quien vino ayer."""
        nuevas, repo = 0, self._uow.actividades
        manana = inicio_del_dia(hoy + timedelta(days=1))
        for actividad in repo.entre(manana, inicio_del_dia(hoy + timedelta(days=2))):
            for inscripcion in repo.inscripciones(actividad.id_guardado) if not actividad.cancelada else ():
                if inscripcion.con_plaza:
                    nuevas += self._apuntar(
                        inscripcion.socio,
                        TipoAviso.RECUERDA_ACTIVIDAD,
                        self._clave_plaza("recuerda", inscripcion),
                        self._datos_inscripcion(inscripcion),
                        ahora,
                    )
        for actividad in repo.entre(inicio_del_dia(hoy - timedelta(days=1)), inicio_del_dia(hoy)):
            for inscripcion in repo.inscripciones(actividad.id_guardado) if not actividad.cancelada else ():
                if inscripcion.asistio and repo.valoracion_de(inscripcion.id_guardado) is None:
                    nuevas += self._apuntar(
                        inscripcion.socio,
                        TipoAviso.VALORAR_ACTIVIDAD,
                        f"valorar:{inscripcion.id}",
                        self._datos_inscripcion(inscripcion),
                        ahora,
                    )
        return nuevas

    @staticmethod
    def _reciente(ajustes: AjustesAvisos, ahora: datetime) -> datetime:
        """Desde cuándo mirar: la última semana, y nunca antes de activar los avisos."""
        return max(inicio_del_dia(ajustes.desde), ahora - timedelta(days=DIAS_RECIENTES))

    @staticmethod
    def _clave_plaza(prefijo: str, inscripcion: Inscripcion) -> str:
        # La hora de la plaza distingue una nueva plaza si se dio de baja y volvió a apuntarse.
        plaza = inscripcion.plaza_desde
        return f"{prefijo}:{inscripcion.id}:{'' if plaza is None else int(plaza.timestamp())}"

    @staticmethod
    def _datos_actividad(actividad: Actividad) -> dict[str, str]:
        inicio = actividad.inicio.astimezone(ZONA_HORARIA)
        return {
            "titulo": actividad.titulo,
            "fecha": _fecha(inicio.date()),
            "hora": inicio.strftime("%H:%M"),
            "lugar": actividad.lugar,
            "_actividad": str(actividad.id),
        }

    def _datos_inscripcion(self, inscripcion: Inscripcion) -> dict[str, str]:
        plaza = inscripcion.plaza_desde.isoformat() if inscripcion.plaza_desde else ""
        return self._datos_actividad(inscripcion.actividad) | {"_inscripcion": str(inscripcion.id), "_plaza": plaza}

    def _turno(self, aviso: AvisoReserva, ajustes: AjustesAvisos, hoy: date, ahora: datetime) -> int:
        """Avisos diarios de una copia apartada: recordatorio el día 2, último aviso el último día
        para aceptar y, si ya aceptó, "mañana acaba el plazo para recoger"."""
        if aviso.caducado(hoy):
            return 0
        if aviso.aceptado:
            if ajustes.avisar_recoger and aviso.fecha_limite == hoy + timedelta(days=1):
                return self._apuntar(
                    aviso.socio,
                    TipoAviso.RECOGER_MANANA,
                    self._clave_aviso("recoger", aviso),
                    self._datos_aviso(aviso, hoy),
                    ahora,
                )
            return 0
        if hoy == aviso.fecha:
            return 0  # El día 1 lo cubre COPIA_APARTADA, que sale al momento.
        if hoy == aviso.fecha_limite:
            return self._apuntar(
                aviso.socio,
                TipoAviso.ULTIMO_DIA_TURNO,
                self._clave_aviso("ultimo", aviso),
                self._datos_aviso(aviso, hoy),
                ahora,
            )
        if hoy == aviso.fecha + timedelta(days=1):
            return self._apuntar(
                aviso.socio,
                TipoAviso.RECORDATORIO_TURNO,
                self._clave_aviso("recordatorio", aviso),
                self._datos_aviso(aviso, hoy),
                ahora,
            )
        return 0

    @staticmethod
    def _clave_aviso(prefijo: str, aviso: AvisoReserva) -> str:
        return f"{prefijo}:{aviso.ejemplar.codigo_barras}:{aviso.socio.id}:{aviso.fecha.isoformat()}"

    @staticmethod
    def _datos_prestamo(prestamo: Prestamo) -> dict[str, str]:
        # Las claves con "_" no son huecos: sirven para comprobar antes del envío si sigue vigente.
        return {
            "titulo": prestamo.obra.titulo,
            "fecha_limite": _fecha(prestamo.fecha_limite),
            "_copia": prestamo.ejemplar.codigo_barras,
            "_salida": prestamo.fecha_salida.isoformat(),
            "_limite": prestamo.fecha_limite.isoformat(),
        }

    @staticmethod
    def _datos_aviso(aviso: AvisoReserva, hoy: date) -> dict[str, str]:
        # "_aceptado" distingue las dos fases aunque coincidan las fechas límite.
        return {
            "titulo": aviso.ejemplar.obra.titulo,
            "fecha_limite": _fecha(aviso.fecha_limite),
            "dias": str(aviso.dias_restantes(hoy)),
            "_copia": aviso.ejemplar.codigo_barras,
            "_limite": aviso.fecha_limite.isoformat(),
            "_aceptado": "si" if aviso.aceptado else "no",
        }

    def _comunes(self, socio: Socio) -> dict[str, str]:
        return {"nombre": socio.nombre, "biblioteca": self._nombre, "enlace_portal": f"{self._url}/mi/"}

    def _apuntar(self, socio: Socio, tipo: TipoAviso, base: str, datos: dict[str, str], ahora: datetime) -> int:
        """Apunta el aviso en cada canal del socio que aún no lo tenga. Devuelve cuántos apuntó."""
        if socio.estado is EstadoSocio.BAJA or (tipo.desactivable and not socio.recordatorios):
            return 0
        if not self._uow.config_avisos.plantilla(tipo).activa:
            return 0
        destinos = {}
        if Canal.EMAIL in self._canales:
            destinos[Canal.EMAIL] = socio.email_avisos()  # El del tutor si es menor de 14 y lo tiene.
        if Canal.PUSH in self._canales and self._uow.suscripciones_push.de_socio(socio.id_guardado):
            destinos[Canal.PUSH] = "dispositivos del socio"
        nuevas = 0
        for canal, destino in destinos.items():
            clave = f"{base}:{canal.name.lower()}"
            if not self._uow.notificaciones.existe(clave):
                self._uow.notificaciones.agregar(
                    Notificacion(socio, tipo, canal, clave, self._comunes(socio) | datos, destino, ahora)
                )
                nuevas += 1
        return nuevas

    # ------------------------------------------------------------ reparto
    def repartir(self, ahora: datetime | None = None, maximo: int = ENVIOS_POR_TANDA) -> Reparto:
        """Entrega los avisos pendientes cuya hora ha llegado, cada uno en su transacción.

        Args:
            ahora: Instante actual. Por defecto, el reloj.
            maximo: Cuántos como mucho en esta ronda (para no saturar el servidor de correo).

        Returns:
            Cuántos se enviaron, quedan para reintentar, fallaron o se descartaron.
        """
        ahora = validar_instante(ahora or utilidades.ahora_utc(), "Ahora")
        with self._uow:
            if not self._uow.config_avisos.ajustes().activo:
                return Reparto()
            ids = [n.id_guardado for n in self._uow.notificaciones.pendientes(ahora, maximo)]
        cuenta = {estado: 0 for estado in EstadoAviso}
        for id_notificacion in ids:
            with self._uow:
                notificacion = self._uow.notificaciones.obtener(id_notificacion)
                if notificacion is None or not notificacion.toca_enviar(ahora):
                    continue  # Otro proceso ya se encargó.
                self._entregar(notificacion, ahora)
                cuenta[notificacion.estado] += 1
        return Reparto(
            enviadas=cuenta[EstadoAviso.ENVIADA],
            reintentar=cuenta[EstadoAviso.PENDIENTE],
            fallidas=cuenta[EstadoAviso.FALLIDA],
            descartadas=cuenta[EstadoAviso.DESCARTADA],
        )

    def _entregar(self, notificacion: Notificacion, ahora: datetime) -> None:
        motivo = self._ya_no_vale(notificacion, ahora)
        canal = self._canales.get(notificacion.canal)
        if canal is None:
            notificacion.descartar(motivo or f"El canal {notificacion.canal.value.lower()} no está configurado")
            return
        if motivo is not None:
            notificacion.descartar(motivo)
            return
        mensaje = self._mensaje(notificacion.tipo, notificacion.datos)
        try:
            if notificacion.canal is Canal.PUSH:
                self._entregar_push(notificacion, canal, mensaje)
            else:
                canal.enviar(notificacion.destino, mensaje)
        except ErrorEnvio as error:
            notificacion.anotar_fallo(str(error), ahora, definitivo=error.definitivo)
        else:
            if notificacion.estado is EstadoAviso.PENDIENTE:
                notificacion.marcar_enviada(ahora)

    def _entregar_push(self, notificacion: Notificacion, canal: CanalAviso, mensaje: Mensaje) -> None:
        """Envía a cada dispositivo del socio; borra los que ya no existen."""
        entregados, error_temporal = 0, None
        for suscripcion in self._uow.suscripciones_push.de_socio(notificacion.socio.id_guardado):
            try:
                canal.enviar(suscripcion, mensaje)
                entregados += 1
            except SuscripcionCaducada:
                self._uow.suscripciones_push.quitar(suscripcion)
            except ErrorEnvio as error:
                error_temporal = error
        if entregados == 0:
            if error_temporal is not None:
                raise error_temporal
            notificacion.descartar("El socio ya no tiene dispositivos con las notificaciones activadas")

    def _ya_no_vale(self, notificacion: Notificacion, ahora: datetime) -> str | None:
        """Motivo por el que el aviso ya no tiene sentido, o None si sigue valiendo."""
        datos, tipo = notificacion.datos, notificacion.tipo
        if tipo in (TipoAviso.VENCE_PRONTO, TipoAviso.RETRASO):
            prestamo = self._uow.prestamos.activo_de(datos["_copia"])
            if (
                prestamo is None
                or prestamo.socio is not notificacion.socio
                or prestamo.fecha_salida.isoformat() != datos["_salida"]
            ):
                return "Ya lo ha devuelto"
            if tipo is TipoAviso.VENCE_PRONTO and prestamo.fecha_limite.isoformat() != datos["_limite"]:
                return "Lo ha renovado: vence otro día"
        elif tipo in TIPOS_TURNO:
            aviso = self._uow.avisos.de_ejemplar(datos["_copia"])
            if aviso is None or aviso.socio is not notificacion.socio:
                return "Ya la ha recogido o ha renunciado"
            if aviso.fecha_limite.isoformat() != datos["_limite"] or aviso.aceptado != (
                datos.get("_aceptado", "no") == "si"
            ):
                return "Ya la ha aceptado"
        elif tipo in TIPOS_PLAZA:
            inscripcion = self._uow.actividades.inscripcion(int(datos["_inscripcion"]))
            if (
                inscripcion is None
                or not inscripcion.con_plaza
                or inscripcion.plaza_desde is None
                or inscripcion.plaza_desde.isoformat() != datos["_plaza"]
            ):
                return "Ya no tiene plaza: se dio de baja"
            if inscripcion.actividad.cancelada:
                return "La actividad se ha cancelado"
            if inscripcion.actividad.empezada(ahora):
                return "La actividad ya ha empezado"
        elif tipo is TipoAviso.VALORAR_ACTIVIDAD:
            if self._uow.actividades.valoracion_de(int(datos["_inscripcion"])) is not None:
                return "Ya la ha valorado"
        if notificacion.socio.estado is EstadoSocio.BAJA:
            return "El socio está de baja"
        return None

    def _mensaje(self, tipo: TipoAviso, datos: Mapping[str, str], plantilla: PlantillaAviso | None = None) -> Mensaje:
        plantilla = plantilla or self._uow.config_avisos.plantilla(tipo)
        asunto, cuerpo, push = plantilla.componer(datos)
        pie = self._uow.config_avisos.ajustes().pie
        texto = f"{cuerpo}\n\n-- \n{pie}" if pie else cuerpo
        return Mensaje(asunto, texto, push, f"{self._url}/mi/{PANTALLAS[tipo]}", self._nombre)

    # ------------------------------------------------------------ envíos directos
    def enviar_codigo(self, codigo: CodigoAcceso, claro: str, ahora: datetime | None = None) -> Notificacion:
        """Envía al momento el código de acceso por email y lo anota sin el código.

        Args:
            codigo: Código recién creado.
            claro: El código en claro (solo viaja en el email).
            ahora: Instante actual. Por defecto, el reloj.

        Returns:
            La notificación anotada como enviada.

        Raises:
            ReglaIncumplida: Si el email no está configurado o este aviso está desactivado.
            ErrorEnvio: Si el servidor de correo no lo acepta.
        """
        ahora = validar_instante(ahora or utilidades.ahora_utc(), "Ahora")
        canal = self._canal_email()
        socio = codigo.socio
        caduca = codigo.caduca.astimezone(ZONA_HORARIA)
        datos = self._comunes(socio) | {"codigo": claro, "caduca": f"{caduca:%d/%m/%Y} a las {caduca:%H:%M}"}
        with self._uow:
            plantilla = self._uow.config_avisos.plantilla(TipoAviso.CODIGO_ACCESO)
            if not plantilla.activa:
                raise ReglaIncumplida("El aviso de código de acceso está desactivado en Mensajes")
            mensaje = self._mensaje(TipoAviso.CODIGO_ACCESO, datos, plantilla)
        destino = socio.email_avisos()
        canal.enviar(destino, mensaje)  # Fuera de la transacción: no la alarga la red.
        with self._uow:
            # El registro guarda que se envió, nunca el código.
            anotada = Notificacion(
                socio,
                TipoAviso.CODIGO_ACCESO,
                Canal.EMAIL,
                f"codigo:{codigo.id}:email",
                datos | {"codigo": "(no se guarda)"},
                destino,
                ahora,
            )
            anotada.marcar_enviada(ahora)
            self._uow.notificaciones.agregar(anotada)
        return anotada

    def enviar_prueba(self, email: str) -> None:
        """Envía un correo de prueba con el pie configurado.

        Args:
            email: Destinatario.

        Raises:
            ValueError: Si el email no es válido.
            ReglaIncumplida: Si el email no está configurado.
            ErrorEnvio: Si el servidor de correo no lo acepta.
        """
        email = validar_email(email, "El email")
        canal = self._canal_email()
        with self._uow:
            pie = self._uow.config_avisos.ajustes().pie
        texto = f"Si lees esto, {self._nombre} ya puede enviar avisos por email."
        canal.enviar(
            email,
            Mensaje(
                "Correo de prueba de la biblioteca",
                f"{texto}\n\n-- \n{pie}" if pie else texto,
                texto,
                f"{self._url}/mi/",
                self._nombre,
            ),
        )

    def _canal_email(self) -> CanalAviso:
        canal = self._canales.get(Canal.EMAIL)
        if canal is None:
            raise ReglaIncumplida("El envío de email no está configurado en el servidor")
        return canal

    # ------------------------------------------------------------ configuración
    def ajustes(self) -> AjustesAvisos:
        """Ajustes actuales (los de fábrica si nunca se guardaron)."""
        with self._uow:
            return self._uow.config_avisos.ajustes()

    def cambiar_ajustes(
        self, *, activo: bool | None = None, hoy: date | None = None, **cambios: object
    ) -> AjustesAvisos:
        """Cambia los ajustes y activa o pausa los avisos. Atómico.

        Args:
            activo: True para activar (desde hoy), False para pausar, None para no tocarlo.
            hoy: Día de la activación. Por defecto, hoy en Madrid.
            **cambios: Campos editables de ``AjustesAvisos``.

        Returns:
            Los ajustes.

        Raises:
            TypeError: Si algún valor no es del tipo esperado.
            ValueError: Si algún valor no es válido o no hay ningún cambio.
        """
        if activo is None and not cambios:
            raise ValueError("No se ha indicado ningún cambio")
        with self._uow:
            ajustes = self._uow.config_avisos.ajustes()
            if cambios:
                ajustes.editar(**cambios)
            if activo is True:
                ajustes.activar(hoy or fecha_local(utilidades.ahora_utc()))
            elif activo is False:
                ajustes.pausar()
            return ajustes

    def plantillas(self) -> tuple[tuple[PlantillaAviso, bool], ...]:
        """Textos de todos los tipos de aviso y si están editados.

        Returns:
            Pares (plantilla, personalizada), en el orden de ``TipoAviso``.
        """
        with self._uow:
            return tuple(
                (self._uow.config_avisos.plantilla(t), self._uow.config_avisos.personalizada(t)) for t in TipoAviso
            )

    def cambiar_plantilla(self, tipo: TipoAviso, **cambios: object) -> PlantillaAviso:
        """Edita el texto de un tipo de aviso. Atómico.

        Args:
            tipo: Tipo de aviso.
            **cambios: asunto, cuerpo, texto_push y/o activa.

        Returns:
            La plantilla guardada.

        Raises:
            TypeError: Si algún valor no es del tipo esperado.
            ValueError: Si algún texto no es válido (p. ej. un hueco que no existe).
        """
        with self._uow:
            plantilla = self._uow.config_avisos.plantilla(validar_tipo(tipo, TipoAviso, "El tipo de aviso"))
            plantilla.editar(**cambios)
            self._uow.config_avisos.guardar_plantilla(plantilla)
            return plantilla

    def restaurar_plantilla(self, tipo: TipoAviso) -> PlantillaAviso:
        """Vuelve al texto original de un tipo de aviso.

        Args:
            tipo: Tipo de aviso.

        Returns:
            La plantilla original.
        """
        with self._uow:
            self._uow.config_avisos.restaurar_plantilla(validar_tipo(tipo, TipoAviso, "El tipo de aviso"))
            return self._uow.config_avisos.plantilla(tipo)

    def vista_previa(self, tipo: TipoAviso, asunto: str, cuerpo: str, texto_push: str) -> Mensaje:
        """Cómo quedaría un texto con datos de ejemplo (sin guardarlo).

        Args:
            tipo: Tipo de aviso.
            asunto: Asunto propuesto.
            cuerpo: Cuerpo propuesto.
            texto_push: Texto del push propuesto.

        Returns:
            El mensaje de ejemplo.

        Raises:
            ValueError: Si algún texto no es válido.
        """
        plantilla = PlantillaAviso(tipo, asunto, cuerpo, texto_push)
        datos = {"biblioteca": self._nombre, "enlace_portal": f"{self._url}/mi/"} | EJEMPLO
        with self._uow:
            return self._mensaje(tipo, datos, plantilla)

    # ------------------------------------------------------------ registro y preferencias
    def mensajes(
        self,
        estado: EstadoAviso | None = None,
        socio: Socio | None = None,
        desde: int = 0,
        limite: int = LIMITE_POR_DEFECTO,
    ) -> Pagina[Notificacion]:
        """Registro de avisos, el más reciente primero.

        Args:
            estado: Solo los de este estado, o todos.
            socio: Solo los de este socio, o todos.
            desde: Cuántos saltar.
            limite: Tamaño de la página.

        Returns:
            La página.

        Raises:
            TypeError: Si algún argumento no es del tipo esperado.
            ValueError: Si la página está fuera de rango.
        """
        desde, limite = validar_pagina(desde, limite)
        id_socio = validar_tipo(socio, Socio, "El socio").id if socio is not None else None
        with self._uow:
            repo = self._uow.notificaciones
            return Pagina(repo.listar(estado, id_socio, desde, limite), repo.contar(estado, id_socio), desde, limite)

    def resumen(self, ahora: datetime | None = None) -> Resumen:
        """Cifras para la cabecera de la pantalla Mensajes.

        Args:
            ahora: Instante actual. Por defecto, el reloj.

        Returns:
            El resumen.
        """
        semana = validar_instante(ahora or utilidades.ahora_utc(), "Ahora") - timedelta(days=7)
        with self._uow:
            repo = self._uow.notificaciones
            return Resumen(
                self._uow.config_avisos.ajustes().activo,
                self.canales,
                repo.contar(EstadoAviso.PENDIENTE),
                repo.contar(EstadoAviso.FALLIDA),
                repo.contar(EstadoAviso.ENVIADA, creadas_desde=semana),
            )

    def reintentar(self, id_notificacion: int, ahora: datetime | None = None) -> Notificacion:
        """Vuelve a poner en cola una notificación fallida.

        Args:
            id_notificacion: Id de la notificación.
            ahora: Instante actual. Por defecto, el reloj.

        Returns:
            La notificación, pendiente otra vez.

        Raises:
            NoEncontrado: Si no existe.
            ReglaIncumplida: Si no estaba fallida o es un código de acceso (no se guarda: hay que crear otro).
        """
        with self._uow:
            notificacion = self._uow.notificaciones.obtener(id_notificacion)
            if notificacion is None:
                raise NoEncontrado(f"No existe la notificación {id_notificacion}")
            if notificacion.tipo is TipoAviso.CODIGO_ACCESO:
                raise ReglaIncumplida("Un código de acceso no se reenvía: crea uno nuevo en la ficha del socio")
            notificacion.reintentar(validar_instante(ahora or utilidades.ahora_utc(), "Ahora"))
            return notificacion

    def cambiar_recordatorios(self, socio: Socio, activos: bool) -> Socio:
        """El socio activa o desactiva los avisos opcionales.

        Args:
            socio: Socio guardado.
            activos: Si los quiere.

        Returns:
            El socio.

        Raises:
            TypeError: Si `activos` no es bool.
        """
        with self._uow:
            socio.recordatorios = activos
            return socio

    def suscribir(
        self, socio: Socio, endpoint: str, p256dh: str, auth: str, dispositivo: str, ahora: datetime | None = None
    ) -> SuscripcionPush:
        """Guarda el dispositivo en el que el socio activa las notificaciones.

        Si ese dispositivo ya estaba suscrito (también por otro socio en el mismo móvil),
        la suscripción anterior se sustituye.

        Args:
            socio: Socio.
            endpoint: Dirección del servicio push.
            p256dh: Clave pública del navegador.
            auth: Secreto del navegador.
            dispositivo: Descripción ("Android · Chrome").
            ahora: Instante actual. Por defecto, el reloj.

        Returns:
            La suscripción guardada.

        Raises:
            TypeError: Si algún dato no es del tipo esperado.
            ValueError: Si algún dato no es válido.
        """
        nueva = SuscripcionPush(
            socio, endpoint, p256dh, auth, dispositivo, validar_instante(ahora or utilidades.ahora_utc(), "Ahora")
        )
        with self._uow:
            anterior = self._uow.suscripciones_push.por_endpoint(nueva.endpoint)
            if anterior is not None:
                self._uow.suscripciones_push.quitar(anterior)
            self._uow.suscripciones_push.agregar(nueva)
        return nueva

    def suscripciones(self, socio: Socio) -> tuple[SuscripcionPush, ...]:
        """Dispositivos del socio con las notificaciones activadas."""
        with self._uow:
            return self._uow.suscripciones_push.de_socio(socio.id_guardado)

    def quitar_suscripcion(self, socio: Socio, id_suscripcion: int) -> None:
        """Quita un dispositivo del socio.

        Args:
            socio: Socio.
            id_suscripcion: Id de la suscripción.

        Raises:
            NoEncontrado: Si el socio no tiene esa suscripción.
        """
        with self._uow:
            suscripcion = next(
                (s for s in self._uow.suscripciones_push.de_socio(socio.id_guardado) if s.id == id_suscripcion), None
            )
            if suscripcion is None:
                raise NoEncontrado(f"No tienes el dispositivo {id_suscripcion}")
            self._uow.suscripciones_push.quitar(suscripcion)
