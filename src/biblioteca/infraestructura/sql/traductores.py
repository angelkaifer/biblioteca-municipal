"""Traductores fila <-> objeto del dominio.

Único sitio que sabe cómo se reparte cada objeto en columnas. Para reconstruir se usan los
constructores y métodos públicos del dominio, así cada dato leído se vuelve a validar.
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Mapping, overload

from ...dominio.actividades import Actividad, EstadoActividad, EstadoInscripcion, Inscripcion, Valoracion
from ...dominio.auditoria import ApunteAuditoria
from ...dominio.contacto import Contacto, Direccion
from ...dominio.cuentas import CodigoAcceso, Cuenta, Rol
from ...dominio.ejemplares import Ejemplar, EstadoFisico
from ...dominio.fidelidad import AjustesFidelidad, Beneficios, MotivoPuntos, MovimientoPuntos, NivelFidelidad
from ...dominio.notificaciones import (
    AjustesAvisos,
    Canal,
    EstadoAviso,
    Notificacion,
    PlantillaAviso,
    SuscripcionPush,
    TipoAviso,
)
from ...dominio.obras import Audiovisual, Contribucion, FormatoAudiovisual, Libro, Obra, Revista, RolAutoria
from ...dominio.pagos import Pago
from ...dominio.prestamos import Prestamo
from ...dominio.privacidad import AjustesPrivacidad
from ...dominio.reservas import AjustesReservas, AvisoReserva
from ...dominio.secciones import Seccion
from ...dominio.socios import EstadoSocio, Socio, TipoSocio, Tutor
from ...dominio.temporadas import PremioRuta, Reto, Ruta, Sello, Temporada, TipoReto
from ...dominio.utilidades import redondear

Fila = dict[str, Any]


# ===================== Dinero =====================
def a_centimos(importe: Decimal) -> int:
    """Convierte euros en céntimos enteros.

    Args:
        importe: Importe en euros.

    Returns:
        Céntimos (20,50 € -> 2050).
    """
    return int(redondear(importe) * 100)


def a_euros(centimos: int) -> Decimal:
    """Convierte céntimos enteros en euros.

    Args:
        centimos: Céntimos.

    Returns:
        Importe en euros con dos decimales (2050 -> 20.50).
    """
    return Decimal(centimos).scaleb(-2)


# ===================== Obras =====================
TABLA_DETALLE = {Libro: "libros", Revista: "revistas", Audiovisual: "audiovisuales"}
TIPO = {Libro: "libro", Revista: "revista", Audiovisual: "audiovisual"}


def filas_obra(obra: Obra) -> dict[str, Any]:
    """Reparte una obra en sus filas.

    Args:
        obra: Obra con id.

    Returns:
        Diccionario con "obras" (fila común), "detalle" (tabla del tipo y su fila),
        "contribuciones" y "materias" (listas de filas).
    """
    comun = {
        "id": obra.id,
        "tipo": TIPO[type(obra)],
        "titulo": obra.titulo,
        "subtitulo": obra.subtitulo,
        "anio": obra.anio,
        "idioma": obra.idioma,
        "editorial": obra.editorial,
    }
    if isinstance(obra, Libro):
        detalle = {"isbn": obra.isbn.valor, "paginas": obra.paginas, "edicion": obra.edicion}
    elif isinstance(obra, Revista):
        detalle = {"issn": obra.issn.valor, "numero": obra.numero, "fecha_publicacion": obra.fecha_publicacion}
    elif isinstance(obra, Audiovisual):
        detalle = {
            "ean": obra.ean.valor,
            "formato": obra.formato.name,
            "duracion_min": obra.duracion_min,
            "edad_minima": obra.edad_minima,
        }
    else:
        raise TypeError(f"Tipo de obra sin tabla: {type(obra).__name__}")
    return {
        "obras": comun,
        "detalle": (TABLA_DETALLE[type(obra)], {"obra_id": obra.id, **detalle}),
        "contribuciones": [
            {"obra_id": obra.id, "orden": i, "nombre": c.nombre, "rol": c.rol.name}
            for i, c in enumerate(obra.contribuciones, start=1)
        ],
        "materias": [{"obra_id": obra.id, "materia": m} for m in sorted(obra.materias)],
    }


def obra_desde(
    comun: Mapping[str, Any], detalle: Mapping[str, Any], contribuciones: list[Mapping[str, Any]], materias: list[str]
) -> Obra:
    """Reconstruye una obra a partir de sus filas.

    Args:
        comun: Fila de obras.
        detalle: Fila de la tabla de su tipo.
        contribuciones: Filas de contribuciones, en orden.
        materias: Textos de sus materias.

    Returns:
        La obra, con su id.

    Raises:
        ValueError: Si el tipo no se conoce o algún dato no es válido.
    """
    comunes = {
        "contribuciones": [Contribucion(c["nombre"], RolAutoria[c["rol"]]) for c in contribuciones],
        "idioma": comun["idioma"],
        "editorial": comun["editorial"],
        "materias": materias,
        "subtitulo": comun["subtitulo"],
    }
    tipo = comun["tipo"]
    if tipo == "libro":
        obra: Obra = Libro(
            comun["titulo"],
            comun["anio"],
            detalle["isbn"],
            paginas=detalle["paginas"],
            edicion=detalle["edicion"],
            **comunes,
        )
    elif tipo == "revista":
        obra = Revista(comun["titulo"], detalle["issn"], detalle["numero"], detalle["fecha_publicacion"], **comunes)
    elif tipo == "audiovisual":
        obra = Audiovisual(
            comun["titulo"],
            comun["anio"],
            detalle["ean"],
            formato=FormatoAudiovisual[detalle["formato"]],
            duracion_min=detalle["duracion_min"],
            edad_minima=detalle["edad_minima"],
            **comunes,
        )
    else:
        raise ValueError(f"Tipo de obra desconocido en la base de datos: {tipo}")
    obra.asignar_id(comun["id"])
    return obra


# ===================== Secciones =====================
def fila_seccion(seccion: Seccion) -> Fila:
    """Fila de secciones de una sección.

    Args:
        seccion: Sección.

    Returns:
        La fila.
    """
    return {
        "codigo": seccion.codigo,
        "nombre": seccion.nombre,
        "planta": seccion.planta,
        "lugar": seccion.lugar,
        "orden": seccion.orden,
        "activa": seccion.activa,
    }


def seccion_desde(fila: Mapping[str, Any]) -> Seccion:
    """Reconstruye una sección.

    Args:
        fila: Fila de secciones.

    Returns:
        La sección.
    """
    seccion = Seccion(fila["codigo"], fila["nombre"], fila["planta"], fila["lugar"], fila["orden"])
    if not fila["activa"]:
        seccion.retirar()
    return seccion


# ===================== Ejemplares =====================
def fila_ejemplar(ejemplar: Ejemplar) -> Fila:
    """Fila de ejemplares de una copia.

    Args:
        ejemplar: Copia cuya obra ya tiene id.

    Returns:
        La fila.
    """
    return {
        "codigo_barras": ejemplar.codigo_barras,
        "obra_id": ejemplar.obra.id,
        "seccion_codigo": ejemplar.seccion.codigo,
        "signatura": ejemplar.signatura,
        "estado_fisico": ejemplar.estado_fisico.name,
        "solo_sala": ejemplar.solo_sala,
        "fecha_alta": ejemplar.fecha_alta,
        "valor_reposicion_cent": a_centimos(ejemplar.valor_reposicion),
        "de_baja": ejemplar.de_baja,
    }


def ejemplar_desde(fila: Mapping[str, Any], obra: Obra, seccion: Seccion) -> Ejemplar:
    """Reconstruye una copia.

    Args:
        fila: Fila de ejemplares.
        obra: Su obra, ya cargada.
        seccion: Su sección, ya cargada.

    Returns:
        La copia.
    """
    ejemplar = Ejemplar(
        fila["codigo_barras"],
        obra,
        seccion,
        fila["signatura"],
        estado_fisico=EstadoFisico[fila["estado_fisico"]],
        solo_sala=bool(fila["solo_sala"]),
        fecha_alta=fila["fecha_alta"],
        valor_reposicion=a_euros(fila["valor_reposicion_cent"]),
    )
    if fila["de_baja"]:
        ejemplar.dar_de_baja()
    return ejemplar


# ===================== Socios =====================
def fila_socio(socio: Socio) -> Fila:
    """Fila de socios de un socio (el contacto y el tutor van en sus columnas).

    Args:
        socio: Socio con id.

    Returns:
        La fila. Si está anonimizado, sin datos personales y con su tramo de edad.
    """
    contacto, tutor = socio.contacto, socio.tutor
    direccion = contacto.direccion if contacto else None
    contacto_tutor = tutor.contacto if tutor else None
    return {
        "id": socio.id,
        "nombre": socio.nombre,
        "apellidos": socio.apellidos,
        "documento": socio.documento.valor if socio.documento else None,
        "fecha_nacimiento": socio.fecha_nacimiento,
        "email": contacto.email if contacto else None,
        "telefono": contacto.telefono if contacto else None,
        "dir_via": direccion.via if direccion else None,
        "dir_numero": direccion.numero if direccion else None,
        "dir_cp": direccion.cp if direccion else None,
        "dir_municipio": direccion.municipio if direccion else None,
        "dir_provincia": direccion.provincia if direccion else None,
        "fecha_alta": socio.fecha_alta,
        "caducidad_carnet": socio.caducidad_carnet,
        "estado": socio.estado.name,
        "suspendido_hasta": socio.suspendido_hasta,
        "multas_pendientes_cent": a_centimos(socio.multas_pendientes),
        "recordatorios": socio.recordatorios,
        "tutor_nombre": tutor.nombre if tutor else None,
        "tutor_documento": tutor.documento.valor if tutor else None,
        "tutor_relacion": tutor.relacion if tutor else None,
        "tutor_email": contacto_tutor.email if contacto_tutor else None,
        "tutor_telefono": contacto_tutor.telefono if contacto_tutor else None,
        "baja_el": socio.baja_el,
        "anonimizado_el": socio.anonimizado_el,
        "tramo": socio.tipo().name if socio.anonimizado else None,
    }


def _tutor_desde(fila: Mapping[str, Any]) -> Tutor | None:
    """Tutor de una fila de socios, o None si no tiene."""
    if fila["tutor_nombre"] is None:
        return None
    contacto = None if fila["tutor_email"] is None else Contacto(fila["tutor_email"], fila["tutor_telefono"])
    return Tutor(fila["tutor_nombre"], fila["tutor_documento"], fila["tutor_relacion"], contacto)


def socio_desde(fila: Mapping[str, Any]) -> Socio:
    """Reconstruye un socio con su estado, su deuda y su tutor (o su forma anonimizada).

    Args:
        fila: Fila de socios.

    Returns:
        El socio, con su id.
    """
    if fila["anonimizado_el"] is not None:
        socio = Socio.anonimo(
            fila["nombre"],
            fila["apellidos"],
            TipoSocio[fila["tramo"]],
            fecha_alta=fila["fecha_alta"],
            caducidad_carnet=fila["caducidad_carnet"],
            baja_el=fila["baja_el"],
            anonimizado_el=fila["anonimizado_el"],
        )
        socio.asignar_id(fila["id"])
        return socio
    direccion = None
    if fila["dir_via"] is not None:
        direccion = Direccion(
            fila["dir_via"], fila["dir_numero"], fila["dir_cp"], fila["dir_municipio"], fila["dir_provincia"]
        )
    socio = Socio(
        fila["nombre"],
        fila["apellidos"],
        fila["documento"],
        fila["fecha_nacimiento"],
        Contacto(fila["email"], fila["telefono"], direccion),
        fecha_alta=fila["fecha_alta"],
        caducidad_carnet=fila["caducidad_carnet"],
        tutor=_tutor_desde(fila),
    )
    socio.asignar_id(fila["id"])
    estado = EstadoSocio[fila["estado"]]
    if estado is EstadoSocio.BAJA:
        socio.dar_de_baja(fila["baja_el"])
    elif estado is EstadoSocio.SUSPENDIDO:
        socio.suspender(fila["suspendido_hasta"])
    if fila["multas_pendientes_cent"]:
        socio.cargar_multa(a_euros(fila["multas_pendientes_cent"]))
    socio.recordatorios = fila["recordatorios"]
    return socio


# ===================== Auditoría =====================
def fila_apunte(apunte: ApunteAuditoria) -> Fila:
    """Fila de auditoria (sin el id).

    Args:
        apunte: Apunte de auditoría.

    Returns:
        La fila.
    """
    return {
        "instante": apunte.instante,
        "metodo": apunte.metodo,
        "ruta": apunte.ruta,
        "objeto": apunte.objeto,
        "estado": apunte.estado,
        "cuenta_id": apunte.cuenta_id,
        "rol": None if apunte.rol is None else apunte.rol.name,
        "ip": apunte.ip,
    }


def apunte_desde(fila: Mapping[str, Any]) -> ApunteAuditoria:
    """Reconstruye un apunte de auditoría.

    Args:
        fila: Fila de auditoria.

    Returns:
        El apunte.
    """
    return ApunteAuditoria(
        _utc(fila["instante"]),
        fila["metodo"],
        fila["ruta"],
        fila["objeto"],
        fila["estado"],
        fila["cuenta_id"],
        None if fila["rol"] is None else Rol[fila["rol"]],
        fila["ip"],
    )


# ===================== Protección de datos =====================
CAMPOS_PRIVACIDAD = (
    "meses_anonimizar_baja",
    "meses_historial",
    "anios_carnet_caducado",
    "texto_informativo",
    "contacto_dpd",
    "ultima_ejecucion",
    "meses_auditoria",
)


def fila_ajustes_privacidad(ajustes: AjustesPrivacidad) -> Fila:
    """Fila (única, id 1) de ajustes_privacidad.

    Args:
        ajustes: Plazos y texto informativo.

    Returns:
        La fila.
    """
    return {"id": 1} | {campo: getattr(ajustes, campo) for campo in CAMPOS_PRIVACIDAD}


def ajustes_privacidad_desde(fila: Mapping[str, Any]) -> AjustesPrivacidad:
    """Reconstruye los plazos de conservación.

    Args:
        fila: Fila de ajustes_privacidad.

    Returns:
        Los ajustes.
    """
    return AjustesPrivacidad(**{campo: fila[campo] for campo in CAMPOS_PRIVACIDAD})


# ===================== Préstamos, avisos y pagos =====================
def fila_prestamo(prestamo: Prestamo) -> Fila:
    """Fila de prestamos (sin el id, que solo existe en la base de datos).

    Args:
        prestamo: Préstamo.

    Returns:
        La fila.
    """
    return {
        "codigo_barras": prestamo.ejemplar.codigo_barras,
        "socio_id": prestamo.socio.id,
        "fecha_salida": prestamo.fecha_salida,
        "plazo_dias": prestamo.plazo,
        "fecha_limite": prestamo.fecha_limite,
        "renovaciones": prestamo.renovaciones,
        "desde_lista": prestamo.desde_lista,
        "fecha_devolucion": prestamo.fecha_devolucion,
        "multa_cent": None if prestamo.multa is None else a_centimos(prestamo.multa),
        "estado_al_devolver": None if prestamo.estado_al_devolver is None else prestamo.estado_al_devolver.name,
    }


def prestamo_desde(fila: Mapping[str, Any], ejemplar: Ejemplar, socio: Socio) -> Prestamo:
    """Reconstruye un préstamo tal como quedó guardado.

    Args:
        fila: Fila de prestamos.
        ejemplar: Su copia, ya cargada.
        socio: Su socio, ya cargado.

    Returns:
        El préstamo.
    """
    estado = fila["estado_al_devolver"]
    return Prestamo.restaurar(
        ejemplar,
        socio,
        fila["fecha_salida"],
        plazo=fila["plazo_dias"],
        fecha_limite=fila["fecha_limite"],
        renovaciones=fila["renovaciones"],
        fecha_devolucion=fila["fecha_devolucion"],
        multa=None if fila["multa_cent"] is None else a_euros(fila["multa_cent"]),
        estado_al_devolver=None if estado is None else EstadoFisico[estado],
        desde_lista=bool(fila["desde_lista"]),
    )


def fila_aviso(aviso: AvisoReserva) -> Fila:
    """Fila de avisos.

    Args:
        aviso: Aviso.

    Returns:
        La fila.
    """
    return {
        "codigo_barras": aviso.ejemplar.codigo_barras,
        "socio_id": aviso.socio.id,
        "fecha": aviso.fecha,
        "fecha_limite": aviso.fecha_limite,
        "aceptado_el": aviso.aceptado_el,
    }


def aviso_desde(fila: Mapping[str, Any], ejemplar: Ejemplar, socio: Socio) -> AvisoReserva:
    """Reconstruye un aviso.

    Args:
        fila: Fila de avisos.
        ejemplar: Copia apartada, ya cargada.
        socio: Socio del aviso, ya cargado.

    Returns:
        El aviso.
    """
    return AvisoReserva.restaurar(
        ejemplar, socio, fila["fecha"], fecha_limite=fila["fecha_limite"], aceptado_el=fila["aceptado_el"]
    )


def fila_ajustes_reservas(ajustes: AjustesReservas) -> Fila:
    """Fila (única, id 1) de ajustes_reservas.

    Args:
        ajustes: Plazos de la lista de espera.

    Returns:
        La fila.
    """
    return {"id": 1, "dias_para_aceptar": ajustes.dias_para_aceptar, "dias_para_recoger": ajustes.dias_para_recoger}


def ajustes_reservas_desde(fila: Mapping[str, Any]) -> AjustesReservas:
    """Reconstruye los plazos de la lista de espera.

    Args:
        fila: Fila de ajustes_reservas.

    Returns:
        Los plazos.
    """
    return AjustesReservas(fila["dias_para_aceptar"], fila["dias_para_recoger"])


# Campos de ajustes_fidelidad (todos menos el id y los niveles, que van en su tabla).
CAMPOS_FIDELIDAD = (
    "puntos_por_anio",
    "tope_anios",
    "puntos_devolucion",
    "puntos_reserva",
    "puntos_valoracion",
    "tope_semanal",
    "meses_uso",
    "anios_por_sello",
)


def filas_ajustes_fidelidad(ajustes: AjustesFidelidad) -> dict[str, Any]:
    """Fila (única, id 1) de ajustes_fidelidad y filas de niveles_fidelidad (sin id).

    Args:
        ajustes: Reglas del plan de fidelidad.

    Returns:
        ``{"ajustes": fila, "niveles": [filas...]}``.
    """
    return {
        "ajustes": {"id": 1, **{campo: getattr(ajustes, campo) for campo in CAMPOS_FIDELIDAD}},
        "niveles": [
            {
                "nombre": n.nombre,
                "desde": n.desde,
                "prestamos_extra": n.beneficios.prestamos_extra,
                "renovaciones_extra": n.beneficios.renovaciones_extra,
                "dias_extra_recoger": n.beneficios.dias_extra_recoger,
            }
            for n in ajustes.niveles
        ],
    }


def ajustes_fidelidad_desde(fila: Mapping[str, Any], niveles: list[Mapping[str, Any]]) -> AjustesFidelidad:
    """Reconstruye las reglas del plan de fidelidad.

    Args:
        fila: Fila de ajustes_fidelidad.
        niveles: Filas de niveles_fidelidad.

    Returns:
        Las reglas.
    """
    return AjustesFidelidad(
        **{campo: fila[campo] for campo in CAMPOS_FIDELIDAD},
        niveles=[
            NivelFidelidad(
                n["nombre"],
                n["desde"],
                Beneficios(n["prestamos_extra"], n["renovaciones_extra"], n["dias_extra_recoger"]),
            )
            for n in niveles
        ],
    )


def fila_movimiento(movimiento: MovimientoPuntos, id_prestamo: int | None) -> Fila:
    """Fila de movimientos_puntos (sin el id).

    Args:
        movimiento: Apunte de puntos.
        id_prestamo: Id de la fila del préstamo que lo originó, o None.

    Returns:
        La fila.
    """
    inscripcion, temporada = movimiento.inscripcion, movimiento.temporada
    return {
        "socio_id": movimiento.socio.id,
        "prestamo_id": id_prestamo,
        "inscripcion_id": None if inscripcion is None else inscripcion.id,
        "temporada_id": None if temporada is None else temporada.id,
        "casilla": movimiento.casilla,
        "fecha": movimiento.fecha,
        "motivo": movimiento.motivo.name,
        "puntos": movimiento.puntos,
    }


def movimiento_desde(
    fila: Mapping[str, Any],
    socio: Socio,
    prestamo: Prestamo | None,
    inscripcion: Inscripcion | None = None,
    temporada: Temporada | None = None,
) -> MovimientoPuntos:
    """Reconstruye un apunte de puntos.

    Args:
        fila: Fila de movimientos_puntos.
        socio: Su socio, ya cargado.
        prestamo: Su préstamo, ya cargado, o None.
        inscripcion: Su inscripción, ya cargada, o None.
        temporada: Su temporada (premio de la ruta), ya cargada, o None.

    Returns:
        El apunte.
    """
    return MovimientoPuntos(
        socio,
        fila["fecha"],
        MotivoPuntos[fila["motivo"]],
        fila["puntos"],
        prestamo,
        inscripcion,
        temporada=temporada,
        casilla=fila["casilla"],
    )


# Campos de actividades que pasan tal cual entre fila y constructor.
CAMPOS_ACTIVIDAD = (
    "titulo",
    "categoria",
    "lugar",
    "descripcion",
    "publico",
    "edad_minima",
    "accesibilidad",
    "aforo",
    "con_inscripcion",
    "horas_cierre",
    "puntos_asistencia",
)


def fila_actividad(actividad: Actividad) -> Fila:
    """Fila de actividades (sin el id).

    Args:
        actividad: Actividad.

    Returns:
        La fila.
    """
    return {
        **{campo: getattr(actividad, campo) for campo in CAMPOS_ACTIVIDAD},
        "inicio": actividad.inicio,
        "fin": actividad.fin,
        "estado": actividad.estado.name,
        "motivo_cancelacion": actividad.motivo_cancelacion,
        "cancelada_el": actividad.cancelada_el,
    }


def actividad_desde(fila: Mapping[str, Any]) -> Actividad:
    """Reconstruye una actividad.

    Args:
        fila: Fila de actividades.

    Returns:
        La actividad, con su id.
    """
    actividad = Actividad.restaurar(
        **{campo: fila[campo] for campo in CAMPOS_ACTIVIDAD},
        inicio=_utc(fila["inicio"]),
        fin=_utc(fila["fin"]),
        estado=EstadoActividad[fila["estado"]],
        motivo_cancelacion=fila["motivo_cancelacion"],
        cancelada_el=_utc(fila["cancelada_el"]),
    )
    actividad.asignar_id(fila["id"])
    return actividad


def fila_inscripcion(inscripcion: Inscripcion) -> Fila:
    """Fila de inscripciones (sin el id).

    Args:
        inscripcion: Inscripción.

    Returns:
        La fila.
    """
    return {
        "actividad_id": inscripcion.actividad.id,
        "socio_id": inscripcion.socio.id,
        "creada": inscripcion.creada,
        "estado": inscripcion.estado.name,
        "plaza_desde": inscripcion.plaza_desde,
        "desde_espera": inscripcion.desde_espera,
        "baja_el": inscripcion.baja_el,
        "asistio": inscripcion.asistio,
    }


def inscripcion_desde(fila: Mapping[str, Any], actividad: Actividad, socio: Socio) -> Inscripcion:
    """Reconstruye una inscripción.

    Args:
        fila: Fila de inscripciones.
        actividad: Su actividad, ya cargada.
        socio: Su socio, ya cargado.

    Returns:
        La inscripción, con su id.
    """
    asistio = fila["asistio"]
    inscripcion = Inscripcion.restaurar(
        actividad,
        socio,
        _utc(fila["creada"]),
        estado=EstadoInscripcion[fila["estado"]],
        plaza_desde=_utc(fila["plaza_desde"]),
        desde_espera=bool(fila["desde_espera"]),
        baja_el=_utc(fila["baja_el"]),
        asistio=None if asistio is None else bool(asistio),
    )
    inscripcion.asignar_id(fila["id"])
    return inscripcion


def fila_valoracion(valoracion: Valoracion) -> Fila:
    """Fila de valoraciones.

    Args:
        valoracion: Valoración.

    Returns:
        La fila.
    """
    return {
        "inscripcion_id": valoracion.inscripcion.id,
        "estrellas": valoracion.estrellas,
        "comentario": valoracion.comentario,
        "fecha": valoracion.fecha,
    }


def valoracion_desde(fila: Mapping[str, Any], inscripcion: Inscripcion) -> Valoracion:
    """Reconstruye una valoración.

    Args:
        fila: Fila de valoraciones.
        inscripcion: Su inscripción, ya cargada.

    Returns:
        La valoración.
    """
    return Valoracion(inscripcion, fila["estrellas"], fila["comentario"], fila["fecha"])


def fila_pago(pago: Pago) -> Fila:
    """Fila de pagos (sin el id).

    Args:
        pago: Recibo.

    Returns:
        La fila.
    """
    return {
        "socio_id": pago.socio.id,
        "importe_cent": a_centimos(pago.importe),
        "fecha": pago.fecha,
        "concepto": pago.concepto,
    }


def pago_desde(fila: Mapping[str, Any], socio: Socio) -> Pago:
    """Reconstruye un recibo.

    Args:
        fila: Fila de pagos.
        socio: Socio que pagó, ya cargado.

    Returns:
        El recibo.
    """
    return Pago(socio, a_euros(fila["importe_cent"]), fila["fecha"], fila["concepto"])


# ===================== Cuentas =====================
def fila_cuenta(cuenta: Cuenta) -> Fila:
    """Fila de cuentas (sin el id).

    Args:
        cuenta: Cuenta.

    Returns:
        La fila.
    """
    return {
        "email": cuenta.email,
        "hash_contrasena": cuenta.hash_contrasena,
        "rol": cuenta.rol.name,
        "socio_id": None if cuenta.socio is None else cuenta.socio.id,
        "activa": cuenta.activa,
        "version_sesion": cuenta.version_sesion,
        "nombre": cuenta.nombre,
        "debe_cambiar_contrasena": cuenta.debe_cambiar_contrasena,
    }


def cuenta_desde(fila: Mapping[str, Any], socio: Socio | None) -> Cuenta:
    """Reconstruye una cuenta.

    Args:
        fila: Fila de cuentas.
        socio: Socio de la cuenta, ya cargado, o None.

    Returns:
        La cuenta, con su id.
    """
    cuenta = Cuenta.restaurar(
        fila["email"],
        fila["hash_contrasena"],
        Rol[fila["rol"]],
        socio,
        activa=fila["activa"],
        version_sesion=fila["version_sesion"],
        nombre=fila["nombre"],
        debe_cambiar_contrasena=fila["debe_cambiar_contrasena"],
    )
    cuenta.asignar_id(fila["id"])
    return cuenta


@overload
def _utc(instante: datetime) -> datetime: ...
@overload
def _utc(instante: None) -> None: ...
def _utc(instante: datetime | None) -> datetime | None:
    """Instante leído de la base de datos, en UTC (SQLite lo devuelve sin zona)."""
    if instante is None or instante.tzinfo is not None:
        return None if instante is None else instante.astimezone(timezone.utc)
    return instante.replace(tzinfo=timezone.utc)


def fila_codigo_acceso(codigo: CodigoAcceso) -> Fila:
    """Fila de codigos_acceso (sin el id).

    Args:
        codigo: Código de acceso.

    Returns:
        La fila, con los instantes en UTC.
    """
    return {
        "socio_id": codigo.socio.id,
        "hash_codigo": codigo.hash_codigo,
        "creado": codigo.creado,
        "caduca": codigo.caduca,
        "creado_por": None if codigo.creado_por is None else codigo.creado_por.id,
        "usado": codigo.usado,
        "anulado": codigo.anulado,
    }


def codigo_acceso_desde(fila: Mapping[str, Any], socio: Socio, creado_por: Cuenta | None) -> CodigoAcceso:
    """Reconstruye un código de acceso.

    Args:
        fila: Fila de codigos_acceso.
        socio: Su socio, ya cargado.
        creado_por: Cuenta que lo entregó, ya cargada, o None.

    Returns:
        El código, con su id.
    """
    codigo = CodigoAcceso.restaurar(
        socio,
        fila["hash_codigo"],
        _utc(fila["creado"]),
        _utc(fila["caduca"]),
        creado_por,
        usado=_utc(fila["usado"]),
        anulado=fila["anulado"],
    )
    codigo.asignar_id(fila["id"])
    return codigo


# ===================== Avisos al socio =====================
def fila_notificacion(notificacion: Notificacion) -> Fila:
    """Fila de notificaciones (sin el id).

    Args:
        notificacion: Notificación.

    Returns:
        La fila, con los instantes en UTC y los datos como JSON.
    """
    return {
        "socio_id": notificacion.socio.id,
        "tipo": notificacion.tipo.name,
        "canal": notificacion.canal.name,
        "clave": notificacion.clave,
        "datos": dict(notificacion.datos),
        "destino": notificacion.destino,
        "creada": notificacion.creada,
        "estado": notificacion.estado.name,
        "intentos": notificacion.intentos,
        "proximo_intento": notificacion.proximo_intento,
        "ultimo_error": notificacion.ultimo_error,
        "enviada": notificacion.enviada,
    }


def notificacion_desde(fila: Mapping[str, Any], socio: Socio) -> Notificacion:
    """Reconstruye una notificación.

    Args:
        fila: Fila de notificaciones.
        socio: Su socio, ya cargado.

    Returns:
        La notificación, con su id.
    """
    notificacion = Notificacion.restaurar(
        socio,
        TipoAviso[fila["tipo"]],
        Canal[fila["canal"]],
        fila["clave"],
        fila["datos"],
        fila["destino"],
        _utc(fila["creada"]),
        estado=EstadoAviso[fila["estado"]],
        intentos=fila["intentos"],
        proximo_intento=_utc(fila["proximo_intento"]),
        ultimo_error=fila["ultimo_error"],
        enviada=_utc(fila["enviada"]),
    )
    notificacion.asignar_id(fila["id"])
    return notificacion


def fila_plantilla(plantilla: PlantillaAviso) -> Fila:
    """Fila de plantillas_aviso.

    Args:
        plantilla: Plantilla.

    Returns:
        La fila.
    """
    return {
        "tipo": plantilla.tipo.name,
        "asunto": plantilla.asunto,
        "cuerpo": plantilla.cuerpo,
        "texto_push": plantilla.texto_push,
        "activa": plantilla.activa,
    }


def plantilla_desde(fila: Mapping[str, Any]) -> PlantillaAviso:
    """Reconstruye una plantilla.

    Args:
        fila: Fila de plantillas_aviso.

    Returns:
        La plantilla.
    """
    return PlantillaAviso(TipoAviso[fila["tipo"]], fila["asunto"], fila["cuerpo"], fila["texto_push"], fila["activa"])


CAMPOS_AJUSTES = tuple(sorted(AjustesAvisos.CAMPOS_EDITABLES))


def fila_ajustes(ajustes: AjustesAvisos) -> Fila:
    """Fila (única, id 1) de ajustes_avisos.

    Args:
        ajustes: Ajustes.

    Returns:
        La fila.
    """
    return {
        "id": 1,
        "activo": ajustes.activo,
        "activo_desde": ajustes.activo_desde,
        "ultima_diaria": ajustes.ultima_diaria,
    } | {c: getattr(ajustes, c) for c in CAMPOS_AJUSTES}


def ajustes_desde(fila: Mapping[str, Any]) -> AjustesAvisos:
    """Reconstruye los ajustes.

    Args:
        fila: Fila de ajustes_avisos.

    Returns:
        Los ajustes.
    """
    return AjustesAvisos.restaurar(
        activo=fila["activo"],
        activo_desde=fila["activo_desde"],
        ultima_diaria=fila["ultima_diaria"],
        **{c: fila[c] for c in CAMPOS_AJUSTES},
    )


def fila_suscripcion(suscripcion: SuscripcionPush) -> Fila:
    """Fila de suscripciones_push (sin el id).

    Args:
        suscripcion: Suscripción.

    Returns:
        La fila.
    """
    return {
        "socio_id": suscripcion.socio.id,
        "endpoint": suscripcion.endpoint,
        "p256dh": suscripcion.p256dh,
        "auth": suscripcion.auth,
        "dispositivo": suscripcion.dispositivo,
        "creada": suscripcion.creada,
    }


def suscripcion_desde(fila: Mapping[str, Any], socio: Socio) -> SuscripcionPush:
    """Reconstruye una suscripción.

    Args:
        fila: Fila de suscripciones_push.
        socio: Su socio, ya cargado.

    Returns:
        La suscripción, con su id.
    """
    suscripcion = SuscripcionPush(
        socio, fila["endpoint"], fila["p256dh"], fila["auth"], fila["dispositivo"], _utc(fila["creada"])
    )
    suscripcion.asignar_id(fila["id"])
    return suscripcion


# ===================== Temporadas =====================
def filas_temporada(temporada: Temporada) -> dict[str, Any]:
    """Fila de temporadas y filas de sus rutas (con sus retos) y premios, sin ids.

    Args:
        temporada: Temporada.

    Returns:
        ``{"temporada": fila, "rutas": [{..., "retos": [filas]}], "premios": [filas]}``.
    """
    return {
        "temporada": {
            "nombre": temporada.nombre,
            "inicio": temporada.inicio,
            "fin": temporada.fin,
            "puntos_final": temporada.puntos_final,
        },
        "rutas": [
            {
                "orden": orden,
                "nombre": r.nombre,
                "edad_minima": r.edad_minima,
                "edad_maxima": r.edad_maxima,
                "retos": [
                    {
                        "orden": n,
                        "titulo": x.titulo,
                        "tipo": x.tipo.name,
                        "parametro": x.parametro,
                        "cantidad": x.cantidad,
                    }
                    for n, x in enumerate(r.retos, start=1)
                ],
            }
            for orden, r in enumerate(temporada.rutas, start=1)
        ],
        "premios": [{"retos": p.retos, "descripcion": p.descripcion, "puntos": p.puntos} for p in temporada.premios],
    }


def temporada_desde(
    fila: Mapping[str, Any],
    rutas: list[Mapping[str, Any]],
    retos: Mapping[int, list[Mapping[str, Any]]],
    premios: list[Mapping[str, Any]],
) -> Temporada:
    """Reconstruye una temporada con sus rutas, retos y premios.

    Args:
        fila: Fila de temporadas.
        rutas: Sus filas de rutas_temporada, en orden.
        retos: Filas de retos de cada ruta (por id de ruta), en orden.
        premios: Sus filas de premios_ruta.

    Returns:
        La temporada, con id.
    """
    temporada = Temporada(
        fila["nombre"],
        fila["inicio"],
        fila["fin"],
        [
            Ruta(
                r["nombre"],
                tuple(
                    Reto(x["titulo"], TipoReto[x["tipo"]], x["cantidad"], x["parametro"])
                    for x in retos.get(r["id"], [])
                ),
                r["edad_minima"],
                r["edad_maxima"],
            )
            for r in rutas
        ],
        premios=[PremioRuta(p["retos"], p["descripcion"], p["puntos"]) for p in premios],
        puntos_final=fila["puntos_final"],
    )
    temporada.asignar_id(fila["id"])
    return temporada


def fila_sello(sello: Sello) -> Fila:
    """Fila de sellos_temporada.

    Args:
        sello: Sello.

    Returns:
        La fila.
    """
    return {"socio_id": sello.socio.id, "temporada_id": sello.temporada.id, "fecha": sello.fecha}
