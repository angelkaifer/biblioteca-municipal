"""Longitudes máximas de los textos del dominio.

Una sola fuente de verdad: el dominio las valida con mensajes claros y las tablas de la
base de datos las usan para dimensionar sus columnas, así nunca se contradicen.
"""

TITULO = 300
NOMBRE_PERSONA = 200  # Contribuciones (autor, traductor...).
EDITORIAL = 200
MATERIA = 100
CODIGO_BARRAS = 30
CODIGO_SECCION = 5  # Lo que cabe en la línea de arriba de un tejuelo.
NOMBRE_SECCION = 60
PLANTA = 20
LUGAR = 80
SIGNATURA = 24
NOMBRE = 100
APELLIDOS = 200
EMAIL = 254  # Máximo de una dirección de correo (RFC 5321).
VIA = 200
NUMERO_VIA = 20
MUNICIPIO = 100
PROVINCIA = 100
CONCEPTO = 200
HASH_CONTRASENA = 255  # Un hash argon2 ocupa ~100 caracteres; margen para otros algoritmos.
CONTRASENA_MINIMA = 10  # Longitud mínima de una contraseña nueva.
CONTRASENA_MAXIMA = 128  # Evita que un texto enorme haga lento el cálculo del hash.
ASUNTO_AVISO = 150
CUERPO_AVISO = 4000
TEXTO_PUSH = 120  # Lo que un móvil muestra sin cortar en una notificación.
PIE_AVISOS = 500
CLAVE_AVISO = 200
ERROR_ENVIO = 500
ENDPOINT_PUSH = 1000  # Las URL de los servicios push rondan los 200-500 caracteres.
CLAVE_PUSH = 200
DISPOSITIVO = 100
TITULO_ACTIVIDAD = 120
DESCRIPCION_ACTIVIDAD = 2000
CATEGORIA_ACTIVIDAD = 40
PUBLICO_ACTIVIDAD = 60
ACCESIBILIDAD = 200
MOTIVO_CANCELACION = 300
COMENTARIO_VALORACION = 1000
NOMBRE_TEMPORADA = 80
NOMBRE_RUTA = 40
TITULO_RETO = 80
DESCRIPCION_PREMIO = 120
PARAMETRO_RETO = 12  # "audiovisual", código de sección o año.
NOMBRE_TUTOR = 200
RELACION = 40  # «madre», «padre», «tutora legal»...
TEXTO_PRIVACIDAD = 8000  # Información de primera capa y segunda capa resumida.
CONTACTO_DPD = 300
RUTA_AUDITORIA = 200  # Plantilla de la ruta de la API (p. ej. /api/v1/socios/{id_socio}/anonimizar).
OBJETO_AUDITORIA = 200  # Parámetros de la ruta (p. ej. id_socio=5).
IP = 45  # Una IPv6 completa con IPv4 incrustada.
