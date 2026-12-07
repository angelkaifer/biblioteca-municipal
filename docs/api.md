# API HTTP

La documentación interactiva (OpenAPI) está en `/docs` con la API arrancada.

```bash
# 1. Configuración: copia .env.example como .env y rellena BIBLIOTECA_JWT_SECRETO
python -c "import secrets; print(secrets.token_urlsafe(48))"
# 2. Esquema al día y primer administrador (pide la contraseña sin mostrarla; no hay ninguna por defecto).
#    El resto del personal se da de alta en la pantalla Personal.
alembic upgrade head
python -m biblioteca.api crear-personal --nombre "Marta Gil" --email marta@biblioteca.es
# Si el único administrador olvida su contraseña: una provisional desde la consola del servidor
python -m biblioteca.api restablecer-contrasena --email marta@biblioteca.es
python -m biblioteca.api sembrar-demo         # opcional: secciones, obras, socios, un retraso, multas, un aviso, actividades y la ruta del trimestre
# 3. Arrancar en local y abrir http://127.0.0.1:8000/ (interfaz) o /docs (API)
uvicorn biblioteca.api.app:create_app --factory --reload
```

- **Solo transporte**: cada endpoint traduce JSON <-> llamada a la `Biblioteca`. Reglas, dominio y base de datos no cambian.
- **Sesión**: `POST /api/v1/auth/token` (formulario `username`=email, `password`) devuelve un JWT de 30 min.
  Se envía como `Authorization: Bearer …`. Contraseñas solo como hash argon2.
- **Roles**: el **administrador** gestiona todo y además al personal (`/api/v1/personal`); el **bibliotecario**,
  todo menos el personal; el **socio** ve y gestiona solo lo suyo (ficha, préstamos, avisos,
  recibos, renovar, reservar, aceptar o renunciar a su copia apartada, su email y teléfono). Pedir lo de otro da
  403. Aceptar (`POST /avisos/{codigo}/aceptar`) no es un préstamo: el préstamo empieza cuando el personal se la
  entrega en el mostrador (`POST /prestamos`).
- **Personal sin contraseñas ajenas**: el administrador da de alta, edita (nombre, email, rol), da de baja,
  reactiva o pone una **contraseña provisional** (`XXXX-XXXX-XXXX`, se muestra una vez). Con ella solo se puede
  ver la sesión y cambiarla (`403 CAMBIAR_CONTRASENA` en todo lo demás); la web lo pide nada más entrar. Nadie se
  da de baja ni se cambia el rol a sí mismo, así siempre queda un administrador activo. Dar de baja cierra las
  sesiones; la cuenta se conserva.
- **Registro de auditoría**: cada POST, PUT, PATCH o DELETE de la API queda apuntado solo (middleware): cuenta,
  ruta de la operación, sus parámetros (`id_socio=5`), código HTTP (también los intentos rechazados, como una
  contraseña mal puesta) e IP. **Nunca el cuerpo**: ni contraseñas ni datos personales. Se consulta en
  `GET /api/v1/auditoria` y en la pantalla **Registro** (solo administradores) y se borra pasados los meses
  fijados en Privacidad (24 por defecto).
- **Cuentas de socio sin contraseñas puestas por el personal**: `POST /socios/{id}/codigo-acceso` (personal) da un
  código de un solo uso (`XXXX-XXXX`, 72 h, se guarda solo su hash y anula los anteriores). El socio lo usa en
  `POST /auth/activar` con su carnet y una contraseña nueva: crea la cuenta o, si olvidó la contraseña, la cambia.
  Cambiar la contraseña o activar con código **cierra todas las sesiones** de esa cuenta (el token lleva `ver`).
- **Portal del socio**: `GET /socios/{id}/condiciones` (límite, plazos, renovaciones y días para recoger según su
  `PoliticaSocio`), `GET /socios/{id}/reservas` (listas de espera con su puesto), `PATCH /socios/{id}/contacto`
  (solo email y teléfono) y `motivo_no_renovar` en sus préstamos abiertos.
- **Intentos de entrar**: `POST /auth/token` y `/auth/activar` admiten 5 fallos por cuenta (email o carnet) y 20 por
  IP cada 15 minutos (`BIBLIOTECA_INTENTOS_POR_CUENTA`, `BIBLIOTECA_INTENTOS_POR_IP`); después, 429 con
  `Retry-After`. Con Docker, el proxy HTTPS (perfil `https`) ya pasa la IP real del cliente; con otro proxy, ver el
  [despliegue](despliegue.md) o todos los socios compartirán la IP del proxy.
- **Catálogo público** (`GET /obras`, `/obras/{id}`, `/obras/{id}/ejemplares`): sin cuenta, para el **quiosco de la
  entrada** o la web. Dice dónde está cada copia (`ubicacion`) y si está libre (`situacion`), nunca quién la tiene.
  Filtros combinables en `GET /obras`: texto en todo (`q`) o en un campo (`titulo`, `autor`, `materia`; uno solo a
  la vez), `tipo` (`libro`, `revista`, `audiovisual`), `disponibles=true` (alguna copia que se pueda llevar ya) y
  `orden=recientes` (lo último catalogado primero).
  `GET /secciones` da las secciones activas (nombre, planta, lugar); el personal gestiona con `?todas=true`,
  `POST /secciones`, `PATCH /secciones/{codigo}` y `POST /secciones/{codigo}/retirar|reactivar`. Las copias
  se dan de alta con `seccion` (código) y `signatura`.
  Límite de consultas por IP y minuto (`BIBLIOTECA_LIMITE_PUBLICO_POR_MINUTO`).
- **Actividades**: `GET /actividades` (próximas, o `?pasadas=true`), `/actividades/{id}` y
  `/actividades/{id}/calendario.ics` son públicos (quiosco, web; nunca dicen quién va). El personal programa
  (`POST`, `PATCH`, `/duplicar`, `/cancelar`), ve la lista (`/inscripciones`), marca `PUT /asistencia/{socio}`, lee
  `/valoraciones` y el balance `/resumen`. El socio (o el personal por él) se apunta
  (`POST /actividades/{id}/inscripciones`), se da de baja (`DELETE .../inscripciones/{socio}`), valora
  (`POST /actividades/{id}/valoraciones`) y ve las suyas en `GET /socios/{id}/actividades`. Las horas sin zona se
  entienden en hora de Madrid.
- **Temporadas**: `GET /temporadas/actual` es público (rutas con la frase de cada reto, premios). El personal usa
  `GET/POST /temporadas`, `GET/PATCH /temporadas/{id}` y el vocabulario `GET /temporadas/tipos-reto`. El socio ve su
  progreso, el sello de la temporada y todos sus sellos en `GET /socios/{id}/temporada`.
- **Errores** en formato Problem Details con `codigo` estable: 404 `NO_ENCONTRADO`, 409 `REGLA_INCUMPLIDA` /
  `DUPLICADO` / `CONFLICTO`, 422 `DATO_INVALIDO`, 401, 403, 429, 500 (el detalle técnico solo va al log).
- **Fechas**: "hoy" es el del servidor en Madrid. La única excepción es el día real de un préstamo o una
  devolución hechos sin conexión (`fecha`, hasta 7 días atrás; ver [interfaz.md](interfaz.md)).
- **Dinero** como texto (`"20.50"`) para que llegue exacto. **Listados** paginados (`limite` hasta 100, `desde`).

> **Seguridad en producción**: el secreto JWT solo en variables de entorno o gestor de secretos (si se filtra,
> cámbialo: invalida todas las sesiones). Sirve la API detrás de HTTPS. No uses `--reload` y no la ejecutes como
> root. El límite de peticiones es por proceso: con varios procesos o detrás de un proxy, ponlo también en el proxy
> y arranca uvicorn con `--proxy-headers --forwarded-allow-ips=<IP del proxy>` para ver la IP real del cliente.


## Protección de datos

Tutor obligatorio para los menores de 14 años, descarga de todos los datos del socio (portal y ficha),
anonimización a petición o al pasar el plazo tras la baja, historial de préstamos que deja de estar ligado
al socio pasado un tiempo y texto informativo editable. Los plazos se aplican solos una vez al día (proceso
de avisos). API: `GET /privacidad/informacion` (pública), `GET/PATCH /privacidad` y `POST /privacidad/aplicar`
(personal), `GET /socios/{id}/datos` (el socio o el personal), `POST /socios/{id}/anonimizar` (personal, con el
número de carnet como confirmación).

> **Importante**: el programa ayuda a cumplir el RGPD y la LOPDGDD, pero el responsable del tratamiento es la
> entidad titular de la biblioteca. Lee [privacidad.md](privacidad.md) antes de usarlo con socios reales:
> DPD, registro de actividades de tratamiento (con plantilla), texto informativo y plazos. Anonimizar es
> irreversible.
