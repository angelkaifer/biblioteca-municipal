"""Casos de uso de protección de datos (RGPD y LOPDGDD).

- Derecho de acceso y portabilidad (arts. 15 y 20 RGPD): ``exportar`` reúne todo lo que la
  biblioteca guarda de un socio en un documento JSON.
- Supresión (art. 17 RGPD): ``anonimizar`` borra los datos que identifican a la persona y lo que
  solo le servía a ella; préstamos y pagos se quedan sin nombre para que cuadren las
  estadísticas y la contabilidad.
- Limitación del plazo de conservación (art. 5.1.e RGPD): ``aplicar_plazos`` se ejecuta una vez
  al día (lo llama el proceso de avisos) y aplica los plazos de ``AjustesPrivacidad``.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any, Literal, overload

from ..dominio import utilidades
from ..dominio.errores import ReglaIncumplida
from ..dominio.privacidad import DIAS_AVISO_INACTIVIDAD, DIAS_CODIGOS, AjustesPrivacidad
from ..dominio.socios import Socio, TipoSocio
from ..dominio.utilidades import ZONA_HORARIA, fecha_o_hoy, inicio_del_dia
from ..dominio.validaciones import validar_tipo
from .comprobaciones import socio_registrado
from .puertos import UnidadDeTrabajo
from .servicio import Biblioteca

DIAS_RECIENTES = 30  # Lo que enseña la pantalla Privacidad de lo ya hecho.


@dataclass(frozen=True, slots=True)
class ResultadoPlazos:
    """Lo que hizo una aplicación de los plazos.

    Attributes:
        fecha: Día de la ejecución.
        bajas_por_caducidad: Socios dados de baja por llevar el carnet caducado el plazo fijado.
        anonimizados: Socios de baja anonimizados.
        con_deuda: Socios que tocaba anonimizar pero deben dinero (se quedan hasta que paguen o se condone).
        prestamos_desligados: Préstamos antiguos que pasaron a un lector anónimo.
        codigos_borrados: Códigos de acceso caducados hace más de 30 días, borrados.
        apuntes_borrados: Apuntes del registro de auditoría que pasaron su plazo, borrados.
    """

    fecha: date
    bajas_por_caducidad: int
    anonimizados: int
    con_deuda: int
    prestamos_desligados: int
    codigos_borrados: int
    apuntes_borrados: int


@dataclass(frozen=True, slots=True)
class EstadoPrivacidad:
    """Resumen para la pantalla Privacidad.

    Attributes:
        ajustes: Plazos y textos.
        anonimizados_recientes: Socios anonimizados en los últimos 30 días.
        pendientes: Socios de baja que ya tocaba anonimizar y siguen sin anonimizar (p. ej. por deuda).
        sin_tutor: Socios menores de 14 años sin tutor registrado (dados de alta antes de exigirlo).
        meses_notificaciones: Meses que se guarda el registro de avisos (es un ajuste de los avisos).
    """

    ajustes: AjustesPrivacidad
    anonimizados_recientes: tuple[Socio, ...]
    pendientes: tuple[Socio, ...]
    sin_tutor: tuple[Socio, ...]
    meses_notificaciones: int


class _Lectores(Mapping[TipoSocio, Socio]):
    """Lector anónimo de cada tramo, creado la primera vez que hace falta (no antes)."""

    def __init__(self, uow: UnidadDeTrabajo, fecha: date) -> None:
        self._uow = uow
        self._fecha = fecha

    def __getitem__(self, tramo: TipoSocio) -> Socio:
        lector = self._uow.privacidad.lector_anonimo(tramo)
        if lector is None:
            lector = Socio.lector_anonimo(tramo, self._fecha)
            self._uow.socios.agregar(lector)
        return lector

    def __iter__(self) -> Iterator[TipoSocio]:
        return iter(TipoSocio)

    def __len__(self) -> int:
        return len(TipoSocio)


def _fecha(valor: date | datetime | None) -> str | None:
    """Fecha en ISO 8601; los instantes, en la hora de Madrid."""
    if isinstance(valor, datetime):
        return valor.astimezone(ZONA_HORARIA).isoformat()
    return None if valor is None else valor.isoformat()


class ServicioPrivacidad:
    """Plazos de conservación, exportación de datos y anonimización.

    Args:
        uow: Unidad de trabajo compartida con la Biblioteca.
        biblioteca: Biblioteca sobre la misma unidad de trabajo (para dar de baja con sus reglas).

    Raises:
        TypeError: Si algún argumento no es del tipo esperado.
    """

    def __init__(self, uow: UnidadDeTrabajo, biblioteca: Biblioteca) -> None:
        self._uow = validar_tipo(uow, UnidadDeTrabajo, "La unidad de trabajo")
        self._biblioteca = validar_tipo(biblioteca, Biblioteca, "La biblioteca")

    # ------------------------------------------------------------ ajustes
    def ajustes(self) -> AjustesPrivacidad:
        """Plazos y texto informativo."""
        return self._uow.privacidad.ajustes()

    def cambiar_ajustes(self, **cambios: Any) -> AjustesPrivacidad:
        """Cambia plazos o textos (ver ``AjustesPrivacidad.CAMPOS_EDITABLES``).

        Args:
            **cambios: Campo y valor nuevo.

        Returns:
            Los ajustes nuevos.

        Raises:
            TypeError: Si algún valor no es del tipo esperado.
            ValueError: Si no hay cambios, algún campo no existe o algún valor no es válido.
            ReglaIncumplida: Si el historial se acorta por debajo de los meses de uso del plan de fidelidad.
        """
        historial = cambios.get("meses_historial")
        meses_uso = self._uow.fidelidad.ajustes().meses_uso
        if isinstance(historial, int) and historial < meses_uso:
            raise ReglaIncumplida(
                f"El plan de fidelidad cuenta {meses_uso} meses de uso: el historial no puede conservarse menos"
            )
        with self._uow:
            ajustes = self._uow.privacidad.ajustes()
            ajustes.editar(**cambios)
        return ajustes

    def estado(self, fecha: date | None = None) -> EstadoPrivacidad:
        """Resumen de lo hecho y lo pendiente.

        Args:
            fecha: Día de referencia. Por defecto, hoy en Madrid.

        Returns:
            El resumen.
        """
        fecha = fecha_o_hoy(fecha)
        ajustes = self._uow.privacidad.ajustes()
        return EstadoPrivacidad(
            ajustes,
            self._uow.privacidad.anonimizados_desde(fecha - timedelta(days=DIAS_RECIENTES)),
            self._uow.privacidad.bajas_para_anonimizar(ajustes.baja_anterior_a(fecha)),
            tuple(s for s in self._uow.socios.todos() if s.necesita_tutor(fecha)),
            self._uow.config_avisos.ajustes().meses_conservar,
        )

    # ------------------------------------------------------------ derecho de acceso
    def exportar(self, socio: Socio, ahora: datetime | None = None) -> dict[str, Any]:
        """Todo lo que la biblioteca guarda del socio, listo para guardar como JSON.

        No incluye secretos (hash de la contraseña, códigos de acceso, claves de los dispositivos).

        Args:
            socio: Socio registrado.
            ahora: Instante de la exportación. Por defecto, el reloj.

        Returns:
            Diccionario con textos, números, listas y None.

        Raises:
            TypeError: Si `socio` no es un Socio.
            NoEncontrado: Si el socio no está registrado.
        """
        socio_registrado(self._uow, socio)
        ahora = ahora or utilidades.ahora_utc()
        uow, id_socio = self._uow, socio.id_guardado
        cuenta = uow.cuentas.de_socio(id_socio)
        inscripciones = uow.actividades.inscripciones_de_socio(id_socio)
        return {
            "exportado": _fecha(ahora),
            "biblioteca": self._biblioteca.nombre,
            "socio": self._datos_socio(socio),
            "cuenta": None if cuenta is None else {"email": cuenta.email, "activa": cuenta.activa},
            "prestamos": [
                {
                    "titulo": p.obra.titulo,
                    "copia": p.ejemplar.codigo_barras,
                    "salida": _fecha(p.fecha_salida),
                    "fecha_limite": _fecha(p.fecha_limite),
                    "devolucion": _fecha(p.fecha_devolucion),
                    "renovaciones": p.renovaciones,
                    "cargo": None if p.multa is None else str(p.multa),
                }
                for p in uow.prestamos.de_socio(id_socio)
            ],
            "pagos": [
                {"fecha": _fecha(p.fecha), "importe": str(p.importe), "concepto": p.concepto}
                for p in uow.pagos.de_socio(id_socio)
            ],
            "listas_de_espera": [
                obra.titulo for i in uow.esperas.obras_de(id_socio) if (obra := uow.obras.obtener(i)) is not None
            ],
            "copias_apartadas": [
                {
                    "titulo": a.ejemplar.obra.titulo,
                    "desde": _fecha(a.fecha),
                    "hasta": _fecha(a.fecha_limite),
                    "aceptada": a.aceptado,
                }
                for a in uow.avisos.de_socio(id_socio)
            ],
            "actividades": [self._datos_inscripcion(i) for i in inscripciones],
            "puntos": [
                {"fecha": _fecha(m.fecha), "puntos": m.puntos, "detalle": m.detalle}
                for m in uow.fidelidad.de_socio(id_socio)
            ],
            "sellos": [
                {"temporada": s.temporada.nombre, "fecha": _fecha(s.fecha)} for s in uow.temporadas.sellos_de(id_socio)
            ],
            "avisos": [
                {
                    "tipo": n.tipo.etiqueta,
                    "canal": n.canal.value,
                    "destino": n.destino,
                    "creado": _fecha(n.creada),
                    "estado": n.estado.value,
                    "enviado": _fecha(n.enviada),
                }
                for n in uow.notificaciones.listar(id_socio=id_socio)
            ],
            "dispositivos": [
                {"nombre": s.dispositivo, "desde": _fecha(s.creada)} for s in uow.suscripciones_push.de_socio(id_socio)
            ],
        }

    @staticmethod
    def _datos_socio(socio: Socio) -> dict[str, Any]:
        contacto, tutor = socio.contacto, socio.tutor
        direccion = contacto.direccion if contacto else None
        return {
            "numero_carnet": socio.numero_carnet,
            "nombre": socio.nombre,
            "apellidos": socio.apellidos,
            "documento": str(socio.documento) if socio.documento else None,
            "fecha_nacimiento": _fecha(socio.fecha_nacimiento),
            "tipo": socio.tipo().etiqueta,
            "email": contacto.email if contacto else None,
            "telefono": contacto.telefono if contacto else None,
            "direccion": str(direccion) if direccion else None,
            "fecha_alta": _fecha(socio.fecha_alta),
            "caducidad_carnet": _fecha(socio.caducidad_carnet),
            "estado": socio.estado.value,
            "baja": _fecha(socio.baja_el),
            "deuda": str(socio.multas_pendientes),
            "recordatorios": socio.recordatorios,
            "tutor": None
            if tutor is None
            else {
                "nombre": tutor.nombre,
                "documento": str(tutor.documento),
                "relacion": tutor.relacion,
                "email": tutor.contacto.email if tutor.contacto else None,
                "telefono": tutor.contacto.telefono if tutor.contacto else None,
            },
        }

    def _datos_inscripcion(self, inscripcion: Any) -> dict[str, Any]:
        valoracion = self._uow.actividades.valoracion_de(inscripcion.id)
        return {
            "titulo": inscripcion.actividad.titulo,
            "dia": _fecha(inscripcion.actividad.dia),
            "estado": inscripcion.estado.value,
            "asistio": inscripcion.asistio,
            "valoracion": None
            if valoracion is None
            else {"estrellas": valoracion.estrellas, "comentario": valoracion.comentario},
        }

    # ------------------------------------------------------------ supresión
    def anonimizar(self, socio: Socio, fecha: date | None = None) -> Socio:
        """Anonimiza a un socio a petición suya (lo da de baja antes si sigue activo). Irreversible.

        Args:
            socio: Socio registrado.
            fecha: Día de la petición. Por defecto, hoy en Madrid.

        Returns:
            El socio anonimizado.

        Raises:
            TypeError: Si algún argumento no es del tipo esperado.
            NoEncontrado: Si el socio no está registrado.
            ReglaIncumplida: Si ya está anonimizado, tiene préstamos sin devolver o debe dinero.
        """
        fecha = fecha_o_hoy(fecha)
        socio_registrado(self._uow, socio)
        if socio.anonimizado:
            raise ReglaIncumplida(f"{socio.nombre_completo} ya está anonimizado")
        prestados = self._biblioteca.prestamos_activos_de(socio)
        if prestados:
            raise ReglaIncumplida(f"{socio.nombre_completo} tiene {len(prestados)} préstamos sin devolver")
        if socio.tiene_multas:
            raise ReglaIncumplida(
                f"{socio.nombre_completo} debe dinero: primero tiene que pagar o hay que condonar la deuda"
            )
        with self._uow:
            if socio.baja_el is None:
                self._biblioteca.dar_de_baja_socio(socio, fecha)
            self._borrar_y_anonimizar(socio, fecha)
        return socio

    def _borrar_y_anonimizar(self, socio: Socio, fecha: date) -> None:
        self._uow.privacidad.borrar_rastros(socio)
        socio.anonimizar(fecha)

    # ------------------------------------------------------------ plazos
    def socios_por_dar_de_baja(self, fecha: date) -> tuple[tuple[Socio, date], ...]:
        """Socios que se darán de baja por carnet caducado en los próximos 30 días (para avisarles).

        Args:
            fecha: Día de hoy.

        Returns:
            Cada socio con el día previsto de su baja; vacío si esta baja no está activada.
        """
        ajustes = self._uow.privacidad.ajustes()
        corte = ajustes.caducidad_para_baja(fecha + timedelta(days=DIAS_AVISO_INACTIVIDAD))
        if corte is None:
            return ()
        return tuple(
            (s, max(prevista, fecha))
            for s in self._uow.privacidad.caducados_hasta(corte)
            if self._se_puede_dar_de_baja(s) and (prevista := ajustes.baja_prevista(s.caducidad_carnet)) is not None
        )

    def _se_puede_dar_de_baja(self, socio: Socio) -> bool:
        return not socio.tiene_multas and not self._biblioteca.prestamos_activos_de(socio)

    def _avisos_con_antelacion(self, fecha: date) -> bool:
        """True si los avisos llevan activos al menos 30 días: todos han podido recibir el suyo."""
        avisos = self._uow.config_avisos.ajustes()
        return (
            avisos.activo
            and avisos.activo_desde is not None
            and avisos.activo_desde <= fecha - timedelta(days=DIAS_AVISO_INACTIVIDAD)
        )

    @overload
    def aplicar_plazos(self, fecha: date | None = None, *, forzar: Literal[True]) -> ResultadoPlazos: ...
    @overload
    def aplicar_plazos(self, fecha: date | None = None, *, forzar: bool = False) -> ResultadoPlazos | None: ...
    def aplicar_plazos(self, fecha: date | None = None, *, forzar: bool = False) -> ResultadoPlazos | None:
        """Aplica los plazos de conservación. Una vez al día; repetirlo el mismo día no hace nada.

        Orden: bajas por carnet caducado (solo si los avisos llevan 30 días activos, para que
        cada socio haya recibido su aviso), anonimización de las bajas antiguas, historial de
        préstamos y códigos de acceso ya sin uso.

        Args:
            fecha: Día de hoy. Por defecto, hoy en Madrid.
            forzar: Aplicarlos aunque ya se hayan aplicado hoy.

        Returns:
            Lo que se hizo, o None si ya se habían aplicado ese día.
        """
        fecha = fecha_o_hoy(fecha)
        with self._uow:
            ajustes = self._uow.privacidad.ajustes()
            if not forzar and not ajustes.toca_aplicar(fecha):
                return None
            bajas = 0
            corte = ajustes.caducidad_para_baja(fecha)
            if corte is not None and self._avisos_con_antelacion(fecha):
                for socio in self._uow.privacidad.caducados_hasta(corte):
                    if self._se_puede_dar_de_baja(socio):
                        self._biblioteca.dar_de_baja_socio(socio, fecha)
                        bajas += 1
            anonimizados = con_deuda = 0
            for socio in self._uow.privacidad.bajas_para_anonimizar(ajustes.baja_anterior_a(fecha)):
                if socio.tiene_multas:
                    con_deuda += 1
                    continue
                self._borrar_y_anonimizar(socio, fecha)
                anonimizados += 1
            desligados = 0
            antes = ajustes.historial_anterior_a(fecha)
            if antes is not None:
                desligados = self._uow.privacidad.desligar_historial(antes, _Lectores(self._uow, fecha))
            codigos = self._uow.privacidad.borrar_codigos(inicio_del_dia(fecha) - timedelta(days=DIAS_CODIGOS))
            apuntes = self._uow.auditoria.borrar_anteriores(inicio_del_dia(ajustes.auditoria_anterior_a(fecha)))
            ajustes.anotar_ejecucion(fecha)
        return ResultadoPlazos(fecha, bajas, anonimizados, con_deuda, desligados, codigos, apuntes)
