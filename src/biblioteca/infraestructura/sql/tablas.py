"""Esquema de la base de datos: 32 tablas (SQLAlchemy Core).

Es la referencia de las migraciones de Alembic. Las longitudes salen de dominio.limites y
los valores permitidos de los Enum del dominio, así esquema y dominio no se contradicen.

Convenciones:
- Dinero en céntimos enteros (columnas ``*_cent``): exacto en SQLite y en Postgres.
- Enumerados como texto con su nombre (``BUENO``) y un CHECK con los valores válidos.
- Nada se borra: las claves foráneas impiden borrar lo que tiene historia. Solo se borra
  en cascada lo que depende de una obra (su tipo, contribuciones y materias).
"""

from __future__ import annotations

from enum import Enum
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    PrimaryKeyConstraint,
    String,
    Table,
    UniqueConstraint,
    false,
    true,
)

from ...dominio import limites
from ...dominio.actividades import EstadoActividad, EstadoInscripcion
from ...dominio.auditoria import METODOS
from ...dominio.cuentas import Rol
from ...dominio.ejemplares import EstadoFisico
from ...dominio.fidelidad import MAX_NOMBRE_NIVEL, MotivoPuntos
from ...dominio.notificaciones import Canal, EstadoAviso, Notificacion, TipoAviso
from ...dominio.obras import TIPOS_OBRA, FormatoAudiovisual, RolAutoria
from ...dominio.privacidad import (
    MAX_ANIOS_CADUCADO,
    MAX_MESES_ANONIMIZAR,
    MAX_MESES_AUDITORIA,
    MAX_MESES_HISTORIAL,
    MIN_MESES_AUDITORIA,
    MIN_MESES_HISTORIAL,
)
from ...dominio.socios import EstadoSocio, TipoSocio
from ...dominio.temporadas import TipoReto

# Nombres fijos para restricciones e índices: Alembic los necesita para poder cambiarlos.
metadata = MetaData(
    naming_convention={
        "ix": "ix_%(table_name)s_%(column_0_N_name)s",
        "uq": "uq_%(table_name)s_%(column_0_N_name)s",
        "ck": "ck_%(table_name)s_%(constraint_name)s",
        "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
        "pk": "pk_%(table_name)s",
    }
)

EDADES = (0, 7, 12, 16, 18)


def _valores(columna: str, valores: tuple[object, ...] | type[Enum]) -> str:
    """Condición SQL "columna IN (...)" para un CHECK.

    Args:
        columna: Nombre de la columna.
        valores: Valores permitidos, o un Enum (se usan los nombres de sus miembros).

    Returns:
        La condición en SQL.
    """
    lista = [m.name for m in valores] if isinstance(valores, type) else list(valores)
    return f"{columna} IN ({', '.join(repr(v) for v in lista)})"


def _obra_id(**extra: Any) -> Column:
    """Columna obra_id que apunta a obras y se borra con ella.

    Args:
        **extra: Opciones de Column (primary_key...).

    Returns:
        La columna.
    """
    return Column("obra_id", Integer, ForeignKey("obras.id", ondelete="CASCADE"), nullable=False, **extra)


# ===================== Catálogo =====================
obras = Table(
    "obras",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("tipo", String(15), nullable=False),
    Column("titulo", String(limites.TITULO), nullable=False),
    Column("subtitulo", String(limites.TITULO)),
    Column("anio", Integer, nullable=False),
    Column("idioma", String(2), nullable=False),
    Column("editorial", String(limites.EDITORIAL)),
    CheckConstraint(_valores("tipo", TIPOS_OBRA), name="tipo"),
    CheckConstraint("anio >= 1450", name="anio"),
    CheckConstraint("length(idioma) = 2", name="idioma"),
)

libros = Table(
    "libros",
    metadata,
    _obra_id(primary_key=True),
    Column("isbn", String(13), nullable=False, unique=True),
    Column("paginas", Integer, nullable=False),
    Column("edicion", Integer),
    CheckConstraint("paginas > 0", name="paginas"),
    CheckConstraint("edicion IS NULL OR edicion > 0", name="edicion"),
)

revistas = Table(
    "revistas",
    metadata,
    _obra_id(primary_key=True),
    Column("issn", String(8), nullable=False),
    Column("numero", Integer, nullable=False),
    Column("fecha_publicacion", Date, nullable=False),
    UniqueConstraint("issn", "numero"),
    CheckConstraint("numero > 0", name="numero"),
)

audiovisuales = Table(
    "audiovisuales",
    metadata,
    _obra_id(primary_key=True),
    Column("ean", String(13), nullable=False, unique=True),
    Column("formato", String(10), nullable=False),
    Column("duracion_min", Integer, nullable=False),
    Column("edad_minima", Integer, nullable=False, default=0),
    CheckConstraint(_valores("formato", FormatoAudiovisual), name="formato"),
    CheckConstraint("duracion_min > 0", name="duracion"),
    CheckConstraint(_valores("edad_minima", EDADES), name="edad_minima"),
)

contribuciones = Table(
    "contribuciones",
    metadata,
    _obra_id(),
    Column("orden", Integer, nullable=False),
    Column("nombre", String(limites.NOMBRE_PERSONA), nullable=False, index=True),
    Column("rol", String(20), nullable=False),
    PrimaryKeyConstraint("obra_id", "orden"),
    CheckConstraint(_valores("rol", RolAutoria), name="rol"),
)

materias = Table(
    "materias",
    metadata,
    _obra_id(),
    Column("materia", String(limites.MATERIA), nullable=False, index=True),
    PrimaryKeyConstraint("obra_id", "materia"),
)

secciones = Table(
    "secciones",
    metadata,
    Column("codigo", String(limites.CODIGO_SECCION), primary_key=True),
    Column("nombre", String(limites.NOMBRE_SECCION), nullable=False),
    Column("planta", String(limites.PLANTA), nullable=False),
    Column("lugar", String(limites.LUGAR)),
    Column("orden", Integer, nullable=False),
    Column("activa", Boolean(create_constraint=True, name="activa"), nullable=False),
    # Sin expresiones regulares en SQL estándar: basta con impedir minúsculas y espacios.
    CheckConstraint("codigo = upper(codigo) AND codigo NOT LIKE '% %' AND length(codigo) >= 1", name="codigo"),
    CheckConstraint("orden >= 0", name="orden"),
)

ejemplares = Table(
    "ejemplares",
    metadata,
    Column("codigo_barras", String(limites.CODIGO_BARRAS), primary_key=True),
    Column("obra_id", Integer, ForeignKey("obras.id"), nullable=False, index=True),
    Column(
        "seccion_codigo", String(limites.CODIGO_SECCION), ForeignKey("secciones.codigo"), nullable=False, index=True
    ),
    Column("signatura", String(limites.SIGNATURA), nullable=False),
    Column("estado_fisico", String(12), nullable=False),
    Column("solo_sala", Boolean(create_constraint=True, name="solo_sala"), nullable=False),
    Column("fecha_alta", Date, nullable=False),
    Column("valor_reposicion_cent", Integer, nullable=False),
    Column("de_baja", Boolean(create_constraint=True, name="de_baja"), nullable=False),
    CheckConstraint(_valores("estado_fisico", EstadoFisico), name="estado_fisico"),
    CheckConstraint("valor_reposicion_cent > 0", name="valor_reposicion"),
)

# ===================== Socios y pagos =====================
# Un socio o tiene todos sus datos personales o, anonimizado, ninguno (solo el tramo de edad).
SOCIO_IDENTIFICADO = (
    "(anonimizado_el IS NULL AND tramo IS NULL AND documento IS NOT NULL "
    "AND fecha_nacimiento IS NOT NULL AND email IS NOT NULL)"
)
SOCIO_ANONIMO = (
    "(anonimizado_el IS NOT NULL AND tramo IS NOT NULL AND documento IS NULL "
    "AND fecha_nacimiento IS NULL AND email IS NULL AND telefono IS NULL AND dir_via IS NULL "
    "AND tutor_nombre IS NULL)"
)

socios = Table(
    "socios",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("nombre", String(limites.NOMBRE), nullable=False),
    Column("apellidos", String(limites.APELLIDOS), nullable=False),
    # Documento, nacimiento y email solo faltan en un socio anonimizado (ver el CHECK datos_personales).
    Column("documento", String(9), unique=True),
    Column("fecha_nacimiento", Date),
    Column("email", String(limites.EMAIL), index=True),
    Column("telefono", String(9)),
    Column("dir_via", String(limites.VIA)),
    Column("dir_numero", String(limites.NUMERO_VIA)),
    Column("dir_cp", String(5)),
    Column("dir_municipio", String(limites.MUNICIPIO)),
    Column("dir_provincia", String(limites.PROVINCIA)),
    Column("fecha_alta", Date, nullable=False),
    Column("caducidad_carnet", Date, nullable=False),
    Column("estado", String(10), nullable=False),
    Column("suspendido_hasta", Date),
    Column("multas_pendientes_cent", Integer, nullable=False, default=0),
    # Avisos opcionales (vence pronto, recoger mañana): los decide el socio.
    Column(
        "recordatorios", Boolean(create_constraint=True, name="recordatorios"), nullable=False, server_default=true()
    ),
    # Quien responde por un menor de 14 años (art. 7 LOPDGDD); su email recibe los avisos del menor.
    Column("tutor_nombre", String(limites.NOMBRE_TUTOR)),
    Column("tutor_documento", String(9)),
    Column("tutor_relacion", String(limites.RELACION)),
    Column("tutor_email", String(limites.EMAIL)),
    Column("tutor_telefono", String(9)),
    Column("baja_el", Date),
    Column("anonimizado_el", Date),
    Column("tramo", String(8)),  # Tramo de edad que se conserva al anonimizar.
    CheckConstraint(_valores("estado", EstadoSocio), name="estado"),
    CheckConstraint(_valores("tramo", TipoSocio), name="tramo"),
    CheckConstraint("(estado = 'BAJA') = (baja_el IS NOT NULL)", name="baja_el"),
    CheckConstraint(SOCIO_IDENTIFICADO + " OR " + SOCIO_ANONIMO, name="datos_personales"),
    CheckConstraint(
        "(tutor_nombre IS NULL AND tutor_documento IS NULL AND tutor_relacion IS NULL "
        "AND tutor_email IS NULL) OR (tutor_nombre IS NOT NULL AND tutor_documento IS NOT NULL "
        "AND tutor_relacion IS NOT NULL)",
        name="tutor_completo",
    ),
    CheckConstraint("tutor_telefono IS NULL OR tutor_email IS NOT NULL", name="tutor_contacto"),
    CheckConstraint("caducidad_carnet >= fecha_alta", name="caducidad"),
    CheckConstraint("multas_pendientes_cent >= 0", name="multas"),
    # Dirección completa o ninguna.
    CheckConstraint(
        "(dir_via IS NULL AND dir_numero IS NULL AND dir_cp IS NULL AND dir_municipio IS NULL "
        "AND dir_provincia IS NULL) OR (dir_via IS NOT NULL AND dir_numero IS NOT NULL "
        "AND dir_cp IS NOT NULL AND dir_municipio IS NOT NULL AND dir_provincia IS NOT NULL)",
        name="direccion_completa",
    ),
)

pagos = Table(
    "pagos",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("socio_id", Integer, ForeignKey("socios.id"), nullable=False, index=True),
    Column("importe_cent", Integer, nullable=False),
    Column("fecha", Date, nullable=False),
    Column("concepto", String(limites.CONCEPTO), nullable=False),
    CheckConstraint("importe_cent > 0", name="importe"),
)

# ===================== Operación diaria =====================
prestamos = Table(
    "prestamos",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("codigo_barras", String(limites.CODIGO_BARRAS), ForeignKey("ejemplares.codigo_barras"), nullable=False),
    Column("socio_id", Integer, ForeignKey("socios.id"), nullable=False),
    Column("fecha_salida", Date, nullable=False),
    Column("plazo_dias", Integer, nullable=False),
    Column("fecha_limite", Date, nullable=False),
    Column("renovaciones", Integer, nullable=False, server_default="0"),
    # Recogida de una copia apartada por un turno de la lista de espera (para informes).
    Column("desde_lista", Boolean(create_constraint=True, name="desde_lista"), nullable=False, server_default=false()),
    Column("fecha_devolucion", Date),
    Column("multa_cent", Integer),
    Column("estado_al_devolver", String(12)),
    CheckConstraint("plazo_dias > 0", name="plazo"),
    CheckConstraint("renovaciones BETWEEN 0 AND 5", name="renovaciones"),
    CheckConstraint("fecha_limite >= fecha_salida", name="fecha_limite"),
    CheckConstraint("fecha_devolucion IS NULL OR fecha_devolucion >= fecha_salida", name="fecha_devolucion"),
    CheckConstraint("multa_cent IS NULL OR multa_cent >= 0", name="multa"),
    CheckConstraint(
        "(fecha_devolucion IS NULL AND multa_cent IS NULL AND estado_al_devolver IS NULL) OR "
        "(fecha_devolucion IS NOT NULL AND multa_cent IS NOT NULL AND estado_al_devolver IS NOT NULL)",
        name="cierre_completo",
    ),
    CheckConstraint(
        f"estado_al_devolver IS NULL OR {_valores('estado_al_devolver', EstadoFisico)}", name="estado_al_devolver"
    ),
)
# Una copia solo puede tener un préstamo abierto: lo garantiza la base de datos (índice único parcial).
Index(
    "ux_prestamos_abierto_por_copia",
    prestamos.c.codigo_barras,
    unique=True,
    sqlite_where=prestamos.c.fecha_devolucion.is_(None),
    postgresql_where=prestamos.c.fecha_devolucion.is_(None),
)
Index(
    "ix_prestamos_abiertos_por_socio",
    prestamos.c.socio_id,
    sqlite_where=prestamos.c.fecha_devolucion.is_(None),
    postgresql_where=prestamos.c.fecha_devolucion.is_(None),
)

esperas = Table(
    "esperas",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),  # Orden de llegada.
    Column("obra_id", Integer, ForeignKey("obras.id"), nullable=False),
    Column("socio_id", Integer, ForeignKey("socios.id"), nullable=False),
    UniqueConstraint("obra_id", "socio_id"),
)

avisos = Table(
    "avisos",
    metadata,
    Column("codigo_barras", String(limites.CODIGO_BARRAS), ForeignKey("ejemplares.codigo_barras"), primary_key=True),
    Column("socio_id", Integer, ForeignKey("socios.id"), nullable=False, index=True),
    Column("fecha", Date, nullable=False),
    Column("fecha_limite", Date, nullable=False),
    Column("aceptado_el", Date),  # NULL = aún por decidir.
    CheckConstraint("fecha_limite >= fecha", name="fecha_limite"),
    CheckConstraint(
        "aceptado_el IS NULL OR (aceptado_el >= fecha AND aceptado_el <= fecha_limite)", name="aceptado_el"
    ),
)

ajustes_reservas = Table(
    # Una sola fila (id = 1) con los plazos de la lista de espera.
    "ajustes_reservas",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=False),
    Column("dias_para_aceptar", Integer, nullable=False),
    Column("dias_para_recoger", Integer, nullable=False),
    CheckConstraint("id = 1", name="una_fila"),
    CheckConstraint("dias_para_aceptar BETWEEN 1 AND 14", name="dias_para_aceptar"),
    CheckConstraint("dias_para_recoger BETWEEN 1 AND 14", name="dias_para_recoger"),
)

# ===================== Protección de datos =====================
ajustes_privacidad = Table(
    # Una sola fila (id = 1) con los plazos de conservación y el texto informativo.
    "ajustes_privacidad",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=False),
    Column("meses_anonimizar_baja", Integer, nullable=False),
    Column("meses_historial", Integer),  # NULL = sin límite.
    Column("anios_carnet_caducado", Integer),  # NULL = no se da de baja por esto.
    Column("texto_informativo", String(limites.TEXTO_PRIVACIDAD)),  # NULL = el de por defecto.
    Column("contacto_dpd", String(limites.CONTACTO_DPD)),
    Column("ultima_ejecucion", Date),
    Column("meses_auditoria", Integer, nullable=False, server_default="24"),
    CheckConstraint("id = 1", name="una_fila"),
    CheckConstraint(f"meses_anonimizar_baja BETWEEN 0 AND {MAX_MESES_ANONIMIZAR}", name="meses_anonimizar_baja"),
    CheckConstraint(
        f"meses_historial IS NULL OR meses_historial BETWEEN {MIN_MESES_HISTORIAL} AND {MAX_MESES_HISTORIAL}",
        name="meses_historial",
    ),
    CheckConstraint(
        f"anios_carnet_caducado IS NULL OR anios_carnet_caducado BETWEEN 1 AND {MAX_ANIOS_CADUCADO}",
        name="anios_carnet_caducado",
    ),
    CheckConstraint(f"meses_auditoria BETWEEN {MIN_MESES_AUDITORIA} AND {MAX_MESES_AUDITORIA}", name="meses_auditoria"),
)

# ===================== Plan de fidelidad =====================
ajustes_fidelidad = Table(
    # Una sola fila (id = 1) con los puntos y topes; los niveles van en su propia tabla.
    "ajustes_fidelidad",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=False),
    Column("puntos_por_anio", Integer, nullable=False),
    Column("tope_anios", Integer, nullable=False),
    Column("puntos_devolucion", Integer, nullable=False),
    Column("puntos_reserva", Integer, nullable=False),
    Column("puntos_valoracion", Integer, nullable=False, server_default="5"),
    Column("tope_semanal", Integer, nullable=False),
    Column("meses_uso", Integer, nullable=False),
    Column("anios_por_sello", Integer, nullable=False),
    CheckConstraint("id = 1", name="una_fila"),
    CheckConstraint("puntos_por_anio BETWEEN 0 AND 100", name="puntos_por_anio"),
    CheckConstraint("tope_anios BETWEEN 0 AND 50", name="tope_anios"),
    CheckConstraint("puntos_devolucion BETWEEN 0 AND 100", name="puntos_devolucion"),
    CheckConstraint("puntos_reserva BETWEEN 0 AND 100", name="puntos_reserva"),
    CheckConstraint("puntos_valoracion BETWEEN 0 AND 100", name="puntos_valoracion"),
    CheckConstraint("tope_semanal BETWEEN 1 AND 1000", name="tope_semanal"),
    CheckConstraint("meses_uso BETWEEN 1 AND 36", name="meses_uso"),
    CheckConstraint("anios_por_sello BETWEEN 1 AND 25", name="anios_por_sello"),
)

niveles_fidelidad = Table(
    # Se reescriben enteros al cambiarlos: no hay nada que apunte a un nivel (se calcula).
    "niveles_fidelidad",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("nombre", String(MAX_NOMBRE_NIVEL), nullable=False, unique=True),
    Column("desde", Integer, nullable=False, unique=True),
    Column("prestamos_extra", Integer, nullable=False),
    Column("renovaciones_extra", Integer, nullable=False),
    Column("dias_extra_recoger", Integer, nullable=False),
    CheckConstraint("desde >= 0", name="desde"),
    CheckConstraint("prestamos_extra BETWEEN 0 AND 5", name="prestamos_extra"),
    CheckConstraint("renovaciones_extra BETWEEN 0 AND 4", name="renovaciones_extra"),
    CheckConstraint("dias_extra_recoger BETWEEN 0 AND 7", name="dias_extra_recoger"),
)

movimientos_puntos = Table(
    # Apuntes inmutables: solo se insertan. Un préstamo da como mucho un apunte por motivo.
    "movimientos_puntos",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("socio_id", Integer, ForeignKey("socios.id"), nullable=False),
    Column("prestamo_id", Integer, ForeignKey("prestamos.id")),
    Column("inscripcion_id", Integer, ForeignKey("inscripciones.id")),
    Column("temporada_id", Integer, ForeignKey("temporadas.id")),
    Column("casilla", Integer),  # Retos cumplidos del premio de la ruta.
    Column("fecha", Date, nullable=False),
    Column("motivo", String(12), nullable=False),
    Column("puntos", Integer, nullable=False),
    # Positivos, salvo la anulación de una asistencia, que va en negativo.
    CheckConstraint("(motivo = 'ANULACION' AND puntos < 0) OR (motivo <> 'ANULACION' AND puntos > 0)", name="puntos"),
    CheckConstraint(_valores("motivo", MotivoPuntos), name="motivo"),
    CheckConstraint(
        "(prestamo_id IS NULL OR inscripcion_id IS NULL) AND "
        "(temporada_id IS NULL OR (prestamo_id IS NULL AND inscripcion_id IS NULL))",
        name="un_origen",
    ),
    CheckConstraint("(motivo = 'RUTA') = (temporada_id IS NOT NULL AND casilla IS NOT NULL)", name="ruta"),
    UniqueConstraint("prestamo_id", "motivo"),
    UniqueConstraint("socio_id", "temporada_id", "casilla"),  # Cada premio de la ruta, una vez.
)
Index("ix_movimientos_puntos_socio_fecha", movimientos_puntos.c.socio_id, movimientos_puntos.c.fecha)

# ===================== Actividades =====================
actividades = Table(
    "actividades",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("titulo", String(limites.TITULO_ACTIVIDAD), nullable=False),
    Column("categoria", String(limites.CATEGORIA_ACTIVIDAD), nullable=False),
    Column("inicio", DateTime(timezone=True), nullable=False, index=True),
    Column("fin", DateTime(timezone=True), nullable=False),
    Column("lugar", String(limites.LUGAR), nullable=False),
    Column("descripcion", String(limites.DESCRIPCION_ACTIVIDAD)),
    Column("publico", String(limites.PUBLICO_ACTIVIDAD), nullable=False),
    Column("edad_minima", Integer, nullable=False),
    Column("accesibilidad", String(limites.ACCESIBILIDAD)),
    Column("aforo", Integer),
    Column("con_inscripcion", Boolean(create_constraint=True, name="con_inscripcion"), nullable=False),
    Column("horas_cierre", Integer, nullable=False),
    Column("puntos_asistencia", Integer, nullable=False),
    Column("estado", String(10), nullable=False),
    Column("motivo_cancelacion", String(limites.MOTIVO_CANCELACION)),
    Column("cancelada_el", DateTime(timezone=True)),
    CheckConstraint("fin > inicio", name="horario"),
    CheckConstraint("edad_minima BETWEEN 0 AND 99", name="edad_minima"),
    CheckConstraint("aforo IS NULL OR aforo BETWEEN 1 AND 10000", name="aforo"),
    CheckConstraint("horas_cierre BETWEEN 0 AND 72", name="horas_cierre"),
    CheckConstraint("puntos_asistencia BETWEEN 0 AND 100", name="puntos_asistencia"),
    CheckConstraint(_valores("estado", EstadoActividad), name="estado"),
    CheckConstraint(
        "(estado = 'CANCELADA' AND motivo_cancelacion IS NOT NULL AND cancelada_el IS NOT NULL) OR "
        "(estado <> 'CANCELADA' AND motivo_cancelacion IS NULL AND cancelada_el IS NULL)",
        name="cancelacion",
    ),
)

inscripciones = Table(
    # Una fila por socio y actividad: si se da de baja y vuelve, se reutiliza (entra al final).
    "inscripciones",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("actividad_id", Integer, ForeignKey("actividades.id"), nullable=False),
    Column("socio_id", Integer, ForeignKey("socios.id"), nullable=False, index=True),
    Column("creada", DateTime(timezone=True), nullable=False),
    Column("estado", String(10), nullable=False),
    Column("plaza_desde", DateTime(timezone=True)),
    Column("desde_espera", Boolean(create_constraint=True, name="desde_espera"), nullable=False),
    Column("baja_el", DateTime(timezone=True)),
    Column("asistio", Boolean(create_constraint=True, name="asistio")),
    CheckConstraint(_valores("estado", EstadoInscripcion), name="estado"),
    CheckConstraint("(estado = 'INSCRITO') = (plaza_desde IS NOT NULL)", name="plaza"),
    CheckConstraint("asistio IS NULL OR estado = 'INSCRITO'", name="asistencia_con_plaza"),
    UniqueConstraint("actividad_id", "socio_id"),
)

valoraciones = Table(
    "valoraciones",
    metadata,
    Column("inscripcion_id", Integer, ForeignKey("inscripciones.id"), primary_key=True),
    Column("estrellas", Integer, nullable=False),
    Column("comentario", String(limites.COMENTARIO_VALORACION)),
    Column("fecha", Date, nullable=False),
    CheckConstraint("estrellas BETWEEN 1 AND 5", name="estrellas"),
)

# ===================== Temporadas =====================
temporadas = Table(
    "temporadas",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("nombre", String(limites.NOMBRE_TEMPORADA), nullable=False),
    Column("inicio", Date, nullable=False),
    Column("fin", Date, nullable=False),
    Column("puntos_final", Integer, nullable=False),
    CheckConstraint("fin >= inicio", name="fechas"),
    CheckConstraint("puntos_final BETWEEN 0 AND 200", name="puntos_final"),
)

rutas_temporada = Table(
    "rutas_temporada",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("temporada_id", Integer, ForeignKey("temporadas.id"), nullable=False),
    Column("orden", Integer, nullable=False),
    Column("nombre", String(limites.NOMBRE_RUTA), nullable=False),
    Column("edad_minima", Integer, nullable=False),
    Column("edad_maxima", Integer),
    CheckConstraint("edad_minima BETWEEN 0 AND 120", name="edad_minima"),
    CheckConstraint("edad_maxima IS NULL OR edad_maxima BETWEEN edad_minima AND 120", name="edad_maxima"),
    UniqueConstraint("temporada_id", "orden"),
)

retos = Table(
    "retos",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("ruta_id", Integer, ForeignKey("rutas_temporada.id"), nullable=False),
    Column("orden", Integer, nullable=False),
    Column("titulo", String(limites.TITULO_RETO), nullable=False),
    Column("tipo", String(22), nullable=False),
    Column("parametro", String(limites.PARAMETRO_RETO)),
    Column("cantidad", Integer, nullable=False),
    CheckConstraint(_valores("tipo", TipoReto), name="tipo"),
    CheckConstraint("cantidad BETWEEN 1 AND 50", name="cantidad"),
    UniqueConstraint("ruta_id", "orden"),
)

premios_ruta = Table(
    "premios_ruta",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("temporada_id", Integer, ForeignKey("temporadas.id"), nullable=False),
    Column("retos", Integer, nullable=False),
    Column("descripcion", String(limites.DESCRIPCION_PREMIO), nullable=False),
    Column("puntos", Integer, nullable=False),
    CheckConstraint("retos BETWEEN 1 AND 12", name="retos"),
    CheckConstraint("puntos BETWEEN 0 AND 100", name="puntos"),
    UniqueConstraint("temporada_id", "retos"),
)

sellos_temporada = Table(
    # Inmutables: un sello por socio y temporada completada. Los de años se calculan con la fecha de alta.
    "sellos_temporada",
    metadata,
    Column("socio_id", Integer, ForeignKey("socios.id"), primary_key=True),
    Column("temporada_id", Integer, ForeignKey("temporadas.id"), primary_key=True),
    Column("fecha", Date, nullable=False),
)

# ===================== Acceso =====================
cuentas = Table(
    "cuentas",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("email", String(limites.EMAIL), nullable=False, unique=True),
    Column("hash_contrasena", String(limites.HASH_CONTRASENA), nullable=False),
    Column("rol", String(15), nullable=False),
    # Único: un socio tiene como mucho una cuenta. NULL (bibliotecarios) no cuenta como repetido.
    Column("socio_id", Integer, ForeignKey("socios.id"), unique=True),
    Column("activa", Boolean(create_constraint=True, name="activa"), nullable=False),
    # Va dentro de cada token: al subirla, los tokens anteriores dejan de valer.
    Column("version_sesion", Integer, nullable=False, server_default="1"),
    # Solo el personal: el de los socios es el de su ficha.
    Column("nombre", String(limites.NOMBRE_PERSONA)),
    # Contraseña provisional dada por un administrador: hasta cambiarla no se puede hacer otra cosa.
    Column(
        "debe_cambiar_contrasena",
        Boolean(create_constraint=True, name="debe_cambiar_contrasena"),
        nullable=False,
        server_default=false(),
    ),
    CheckConstraint(_valores("rol", Rol), name="rol"),
    CheckConstraint("version_sesion >= 1", name="version_sesion"),
    # Cuenta de socio con su socio y sin nombre; del personal, sin socio y con nombre.
    CheckConstraint("(rol = 'SOCIO') = (socio_id IS NOT NULL)", name="rol_socio"),
    CheckConstraint("(rol = 'SOCIO') = (nombre IS NULL)", name="nombre_personal"),
)

# Instantes en UTC (con zona en Postgres; SQLite los guarda sin zona y se leen como UTC).
codigos_acceso = Table(
    "codigos_acceso",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("socio_id", Integer, ForeignKey("socios.id"), nullable=False, index=True),
    Column("hash_codigo", String(limites.HASH_CONTRASENA), nullable=False),
    Column("creado", DateTime(timezone=True), nullable=False),
    Column("caduca", DateTime(timezone=True), nullable=False),
    Column("creado_por", Integer, ForeignKey("cuentas.id")),
    Column("usado", DateTime(timezone=True)),
    Column("anulado", Boolean(create_constraint=True, name="anulado"), nullable=False),
    CheckConstraint("caduca > creado", name="caduca"),
    # Usado y anulado a la vez no tiene sentido: o se usó o se dejó sin efecto.
    CheckConstraint("NOT (anulado AND usado IS NOT NULL)", name="usado_o_anulado"),
)


# ===================== Avisos al socio =====================
# Registro de auditoría: una fila por operación que cambia algo. Sin clave ajena a cuentas: el apunte
# sobrevive aunque la cuenta se borre al anonimizar a un socio.
auditoria = Table(
    "auditoria",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("instante", DateTime(timezone=True), nullable=False, index=True),
    Column("metodo", String(6), nullable=False),
    Column("ruta", String(limites.RUTA_AUDITORIA), nullable=False),
    Column("objeto", String(limites.OBJETO_AUDITORIA), nullable=False),
    Column("estado", Integer, nullable=False),
    Column("cuenta_id", Integer, index=True),
    Column("rol", String(15)),
    Column("ip", String(limites.IP)),
    CheckConstraint(f"metodo IN ({', '.join(repr(m) for m in sorted(METODOS))})", name="metodo"),
    CheckConstraint("estado BETWEEN 100 AND 599", name="estado"),
    CheckConstraint(_valores("rol", Rol), name="rol"),  # NULL también pasa: sin sesión.
    CheckConstraint("(cuenta_id IS NULL) = (rol IS NULL)", name="cuenta_rol"),
)

notificaciones = Table(
    "notificaciones",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("socio_id", Integer, ForeignKey("socios.id"), nullable=False, index=True),
    Column("tipo", String(20), nullable=False),
    Column("canal", String(10), nullable=False),
    # La clave única es lo que impide apuntar (y enviar) dos veces el mismo aviso.
    Column("clave", String(limites.CLAVE_AVISO), nullable=False, unique=True),
    Column("datos", JSON, nullable=False),
    Column("destino", String(limites.EMAIL), nullable=False),
    Column("creada", DateTime(timezone=True), nullable=False),
    Column("estado", String(12), nullable=False),
    Column("intentos", Integer, nullable=False, default=0),
    Column("proximo_intento", DateTime(timezone=True)),
    Column("ultimo_error", String(limites.ERROR_ENVIO)),
    Column("enviada", DateTime(timezone=True)),
    CheckConstraint(_valores("tipo", TipoAviso), name="tipo"),
    CheckConstraint(_valores("canal", Canal), name="canal"),
    CheckConstraint(_valores("estado", EstadoAviso), name="estado"),
    CheckConstraint(f"intentos BETWEEN 0 AND {Notificacion.MAX_INTENTOS}", name="intentos"),
    # Una pendiente siempre sabe cuándo intentarlo; una enviada, cuándo salió.
    CheckConstraint("estado <> 'PENDIENTE' OR proximo_intento IS NOT NULL", name="pendiente_con_hora"),
    CheckConstraint("estado <> 'ENVIADA' OR enviada IS NOT NULL", name="enviada_con_hora"),
    # El repartidor busca las pendientes por hora del próximo intento.
    Index(None, "estado", "proximo_intento"),
)

plantillas_aviso = Table(
    # Solo los textos que la biblioteca ha cambiado; los demás son los originales del programa.
    "plantillas_aviso",
    metadata,
    Column("tipo", String(20), primary_key=True),
    Column("asunto", String(limites.ASUNTO_AVISO), nullable=False),
    Column("cuerpo", String(limites.CUERPO_AVISO), nullable=False),
    Column("texto_push", String(limites.TEXTO_PUSH), nullable=False),
    Column("activa", Boolean(create_constraint=True, name="activa"), nullable=False),
    CheckConstraint(_valores("tipo", TipoAviso), name="tipo"),
)

ajustes_avisos = Table(
    # Una sola fila (id = 1) con la configuración de la biblioteca.
    "ajustes_avisos",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=False),
    Column("activo", Boolean(create_constraint=True, name="activo"), nullable=False),
    Column("activo_desde", Date),
    Column("ultima_diaria", Date),
    Column("hora_envio", Integer, nullable=False),
    Column("dias_antes_vencimiento", Integer, nullable=False),
    Column("dias_entre_retrasos", Integer, nullable=False),
    Column("max_avisos_retraso", Integer, nullable=False),
    Column("avisar_recoger", Boolean(create_constraint=True, name="avisar_recoger"), nullable=False),
    Column("pie", String(limites.PIE_AVISOS), nullable=False),
    Column("meses_conservar", Integer, nullable=False),
    CheckConstraint("id = 1", name="una_fila"),
    CheckConstraint("hora_envio BETWEEN 0 AND 23", name="hora"),
    CheckConstraint("dias_antes_vencimiento BETWEEN 1 AND 30", name="dias_antes"),
    CheckConstraint("dias_entre_retrasos BETWEEN 1 AND 30", name="dias_entre_retrasos"),
    CheckConstraint("max_avisos_retraso BETWEEN 0 AND 10", name="max_retrasos"),
    CheckConstraint("meses_conservar BETWEEN 1 AND 60", name="meses"),
    CheckConstraint("NOT activo OR activo_desde IS NOT NULL", name="activo_con_fecha"),
)

suscripciones_push = Table(
    "suscripciones_push",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("socio_id", Integer, ForeignKey("socios.id"), nullable=False, index=True),
    Column("endpoint", String(limites.ENDPOINT_PUSH), nullable=False, unique=True),
    Column("p256dh", String(limites.CLAVE_PUSH), nullable=False),
    Column("auth", String(limites.CLAVE_PUSH), nullable=False),
    Column("dispositivo", String(limites.DISPOSITIVO), nullable=False),
    Column("creada", DateTime(timezone=True), nullable=False),
)
