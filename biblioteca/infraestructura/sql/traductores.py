"""Traductores fila <-> objeto del dominio.

Único sitio que sabe cómo se reparte cada objeto en columnas. Para reconstruir se usan los
constructores y métodos públicos del dominio, así cada dato leído se vuelve a validar.
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Mapping

from ...dominio.contacto import Contacto, Direccion
from ...dominio.cuentas import CodigoAcceso, Cuenta, Rol
from ...dominio.ejemplares import Ejemplar, EstadoFisico
from ...dominio.obras import Audiovisual, Contribucion, FormatoAudiovisual, Libro, Obra, Revista, RolAutoria
from ...dominio.pagos import Pago
from ...dominio.prestamos import Prestamo
from ...dominio.reservas import AvisoReserva
from ...dominio.secciones import Seccion
from ...dominio.socios import EstadoSocio, Socio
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
    comun = {"id": obra.id, "tipo": TIPO[type(obra)], "titulo": obra.titulo, "subtitulo": obra.subtitulo,
             "anio": obra.anio, "idioma": obra.idioma, "editorial": obra.editorial}
    if isinstance(obra, Libro):
        detalle = {"isbn": obra.isbn.valor, "paginas": obra.paginas, "edicion": obra.edicion}
    elif isinstance(obra, Revista):
        detalle = {"issn": obra.issn.valor, "numero": obra.numero, "fecha_publicacion": obra.fecha_publicacion}
    else:
        detalle = {"ean": obra.ean.valor, "formato": obra.formato.name, "duracion_min": obra.duracion_min,
                   "edad_minima": obra.edad_minima}
    return {
        "obras": comun,
        "detalle": (TABLA_DETALLE[type(obra)], {"obra_id": obra.id, **detalle}),
        "contribuciones": [{"obra_id": obra.id, "orden": i, "nombre": c.nombre, "rol": c.rol.name}
                           for i, c in enumerate(obra.contribuciones, start=1)],
        "materias": [{"obra_id": obra.id, "materia": m} for m in sorted(obra.materias)],
    }


def obra_desde(comun: Mapping[str, Any], detalle: Mapping[str, Any], contribuciones: list[Mapping[str, Any]],
               materias: list[str]) -> Obra:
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
        "idioma": comun["idioma"], "editorial": comun["editorial"], "materias": materias,
        "subtitulo": comun["subtitulo"],
    }
    tipo = comun["tipo"]
    if tipo == "libro":
        obra: Obra = Libro(comun["titulo"], comun["anio"], detalle["isbn"], paginas=detalle["paginas"],
                           edicion=detalle["edicion"], **comunes)
    elif tipo == "revista":
        obra = Revista(comun["titulo"], detalle["issn"], detalle["numero"], detalle["fecha_publicacion"], **comunes)
    elif tipo == "audiovisual":
        obra = Audiovisual(comun["titulo"], comun["anio"], detalle["ean"],
                           formato=FormatoAudiovisual[detalle["formato"]], duracion_min=detalle["duracion_min"],
                           edad_minima=detalle["edad_minima"], **comunes)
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
    return {"codigo": seccion.codigo, "nombre": seccion.nombre, "planta": seccion.planta, "lugar": seccion.lugar,
            "orden": seccion.orden, "activa": seccion.activa}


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
    return {"codigo_barras": ejemplar.codigo_barras, "obra_id": ejemplar.obra.id,
            "seccion_codigo": ejemplar.seccion.codigo, "signatura": ejemplar.signatura,
            "estado_fisico": ejemplar.estado_fisico.name, "solo_sala": ejemplar.solo_sala,
            "fecha_alta": ejemplar.fecha_alta, "valor_reposicion_cent": a_centimos(ejemplar.valor_reposicion),
            "de_baja": ejemplar.de_baja}


def ejemplar_desde(fila: Mapping[str, Any], obra: Obra, seccion: Seccion) -> Ejemplar:
    """Reconstruye una copia.

    Args:
        fila: Fila de ejemplares.
        obra: Su obra, ya cargada.
        seccion: Su sección, ya cargada.

    Returns:
        La copia.
    """
    ejemplar = Ejemplar(fila["codigo_barras"], obra, seccion, fila["signatura"],
                        estado_fisico=EstadoFisico[fila["estado_fisico"]], solo_sala=bool(fila["solo_sala"]),
                        fecha_alta=fila["fecha_alta"], valor_reposicion=a_euros(fila["valor_reposicion_cent"]))
    if fila["de_baja"]:
        ejemplar.dar_de_baja()
    return ejemplar


# ===================== Socios =====================
def fila_socio(socio: Socio) -> Fila:
    """Fila de socios de un socio (el contacto va en sus columnas).

    Args:
        socio: Socio con id.

    Returns:
        La fila.
    """
    contacto, direccion = socio.contacto, socio.contacto.direccion
    return {
        "id": socio.id, "nombre": socio.nombre, "apellidos": socio.apellidos, "documento": socio.documento.valor,
        "fecha_nacimiento": socio.fecha_nacimiento, "email": contacto.email, "telefono": contacto.telefono,
        "dir_via": direccion.via if direccion else None, "dir_numero": direccion.numero if direccion else None,
        "dir_cp": direccion.cp if direccion else None, "dir_municipio": direccion.municipio if direccion else None,
        "dir_provincia": direccion.provincia if direccion else None,
        "fecha_alta": socio.fecha_alta, "caducidad_carnet": socio.caducidad_carnet, "estado": socio.estado.name,
        "suspendido_hasta": socio.suspendido_hasta, "multas_pendientes_cent": a_centimos(socio.multas_pendientes),
    }


def socio_desde(fila: Mapping[str, Any]) -> Socio:
    """Reconstruye un socio con su estado y su deuda.

    Args:
        fila: Fila de socios.

    Returns:
        El socio, con su id.
    """
    direccion = None
    if fila["dir_via"] is not None:
        direccion = Direccion(fila["dir_via"], fila["dir_numero"], fila["dir_cp"], fila["dir_municipio"],
                              fila["dir_provincia"])
    socio = Socio(fila["nombre"], fila["apellidos"], fila["documento"], fila["fecha_nacimiento"],
                  Contacto(fila["email"], fila["telefono"], direccion),
                  fecha_alta=fila["fecha_alta"], caducidad_carnet=fila["caducidad_carnet"])
    socio.asignar_id(fila["id"])
    estado = EstadoSocio[fila["estado"]]
    if estado is EstadoSocio.BAJA:
        socio.dar_de_baja()
    elif estado is EstadoSocio.SUSPENDIDO:
        socio.suspender(fila["suspendido_hasta"])
    if fila["multas_pendientes_cent"]:
        socio.cargar_multa(a_euros(fila["multas_pendientes_cent"]))
    return socio


# ===================== Préstamos, avisos y pagos =====================
def fila_prestamo(prestamo: Prestamo) -> Fila:
    """Fila de prestamos (sin el id, que solo existe en la base de datos).

    Args:
        prestamo: Préstamo.

    Returns:
        La fila.
    """
    return {
        "codigo_barras": prestamo.ejemplar.codigo_barras, "socio_id": prestamo.socio.id,
        "fecha_salida": prestamo.fecha_salida, "plazo_dias": prestamo.plazo, "fecha_limite": prestamo.fecha_limite,
        "renovado": prestamo.renovado, "fecha_devolucion": prestamo.fecha_devolucion,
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
        ejemplar, socio, fila["fecha_salida"], plazo=fila["plazo_dias"], fecha_limite=fila["fecha_limite"],
        renovado=bool(fila["renovado"]), fecha_devolucion=fila["fecha_devolucion"],
        multa=None if fila["multa_cent"] is None else a_euros(fila["multa_cent"]),
        estado_al_devolver=None if estado is None else EstadoFisico[estado],
    )


def fila_aviso(aviso: AvisoReserva) -> Fila:
    """Fila de avisos.

    Args:
        aviso: Aviso.

    Returns:
        La fila.
    """
    return {"codigo_barras": aviso.ejemplar.codigo_barras, "socio_id": aviso.socio.id, "fecha": aviso.fecha,
            "fecha_limite": aviso.fecha_limite, "motivo": aviso.motivo}


def aviso_desde(fila: Mapping[str, Any], ejemplar: Ejemplar, socio: Socio) -> AvisoReserva:
    """Reconstruye un aviso.

    Args:
        fila: Fila de avisos.
        ejemplar: Copia apartada, ya cargada.
        socio: Socio del aviso, ya cargado.

    Returns:
        El aviso.
    """
    return AvisoReserva.restaurar(ejemplar, socio, fila["fecha"], fila["motivo"], fecha_limite=fila["fecha_limite"])


def fila_pago(pago: Pago) -> Fila:
    """Fila de pagos (sin el id).

    Args:
        pago: Recibo.

    Returns:
        La fila.
    """
    return {"socio_id": pago.socio.id, "importe_cent": a_centimos(pago.importe), "fecha": pago.fecha,
            "concepto": pago.concepto}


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
    return {"email": cuenta.email, "hash_contrasena": cuenta.hash_contrasena, "rol": cuenta.rol.name,
            "socio_id": None if cuenta.socio is None else cuenta.socio.id, "activa": cuenta.activa,
            "version_sesion": cuenta.version_sesion}


def cuenta_desde(fila: Mapping[str, Any], socio: Socio | None) -> Cuenta:
    """Reconstruye una cuenta.

    Args:
        fila: Fila de cuentas.
        socio: Socio de la cuenta, ya cargado, o None.

    Returns:
        La cuenta, con su id.
    """
    cuenta = Cuenta.restaurar(fila["email"], fila["hash_contrasena"], Rol[fila["rol"]], socio,
                              activa=fila["activa"], version_sesion=fila["version_sesion"])
    cuenta.asignar_id(fila["id"])
    return cuenta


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
    return {"socio_id": codigo.socio.id, "hash_codigo": codigo.hash_codigo, "creado": codigo.creado,
            "caduca": codigo.caduca, "creado_por": None if codigo.creado_por is None else codigo.creado_por.id,
            "usado": codigo.usado, "anulado": codigo.anulado}


def codigo_acceso_desde(fila: Mapping[str, Any], socio: Socio, creado_por: Cuenta | None) -> CodigoAcceso:
    """Reconstruye un código de acceso.

    Args:
        fila: Fila de codigos_acceso.
        socio: Su socio, ya cargado.
        creado_por: Cuenta que lo entregó, ya cargada, o None.

    Returns:
        El código, con su id.
    """
    codigo = CodigoAcceso.restaurar(socio, fila["hash_codigo"], _utc(fila["creado"]), _utc(fila["caduca"]),
                                    creado_por, usado=_utc(fila["usado"]), anulado=fila["anulado"])
    codigo.asignar_id(fila["id"])
    return codigo
