# Interfaz web


Con la API arrancada, http://127.0.0.1:8000/ abre la vista del personal, `/mi/` el portal del socio y
`/quiosco/` el catálogo público.
No hay que instalar Node ni compilar: son ficheros fijos de `src/biblioteca/web/` que sirve la propia FastAPI y que solo hablan
con la API (como lo haría una app de móvil).

- **Personal** (`/app/`, cuenta de bibliotecario o administrador): **Mostrador** guiado por el código escaneado (prestar con carnet
  o DNI, devolver, devolver dañado, renovar, cobrar, entregar o renunciar a una copia apartada, marcar reparada;
  `F2` vuelve al código y `Esc` limpia), **Catálogo** (buscar, catalogar por tipo, copias con sección y signatura
  propuesta, lista de espera, bajas),
  **Secciones** (código del tejuelo, nombre, planta, lugar y orden; una mudanza se edita una vez y la ven todas
  sus copias; solo se retira una sección vacía), **Personal** y **Registro** (solo administradores: altas,
  bajas, roles, contraseñas provisionales y quién cambió qué), **Socios** (alta, ficha con nivel, préstamos, avisos y recibos, **código de acceso** al portal, suspender, baja), **Avisos**, **Actividades** (programar, duplicar, cancelar con aviso, lista para imprimir,
  apuntar o dar de baja, asistencia «Vino / No vino» y quien viene sin apuntarse, valoraciones y balance por
  categoría), **Fidelidad** (puntos, topes y niveles), **Temporadas** (rutas con sus retos y el recorrido de premios) e
  **Informes** del día. Las bajas piden escribir el código o el carnet para confirmar.
- **Mostrador sin conexión**: si el servidor (o la red, o la base de datos) no responde, el mostrador pasa solo a
  «Sin conexión con el servidor» y sigue prestando (código + carnet o DNI) y devolviendo. Lo apuntado se guarda en
  el navegador de ese puesto (`localStorage`: código, carnet escrito y quién lo apuntó) y el menú muestra
  «Sin conexión · N por enviar». Comprueba la conexión cada 15 s y, al volver, lo envía en orden y **con su día
  real** (`fecha` en `POST /prestamos` y `/devolver`, hasta 7 días atrás): el plazo y la multa se cuentan desde
  ese día. Lo que el servidor rechace (multas, copia ya prestada, socio desconocido…) queda como **conflicto**
  para resolverlo a mano y quitarlo de la cola. Una copia nunca puede salir antes del día de su última
  devolución. Con HTTPS (perfil `https`) o en `localhost` el navegador guarda además la aplicación: la vista del
  personal se abre aunque se recargue sin servidor, si esa pestaña ya tenía la sesión iniciada. Sin HTTPS
  funciona mientras la pestaña siga abierta.
- **Portal del socio** (`/mi/`, cuenta de socio): pensado
  para el móvil, con pestañas abajo. El socio **activa su cuenta con el código** que le dan en el mostrador (o
  recupera así la contraseña). **Inicio** con lo urgente primero (copias apartadas, préstamos con «Renovar» o el
  motivo por el que no se puede, multa pendiente, **Tu nivel**, la **ruta de la temporada** y sus condiciones; «Tu ruta» muestra los retos, el recorrido, los sellos de temporada y el certificado para imprimir; «Tus puntos y cómo funciona» lleva al desglose, sellos, apuntes y
  niveles), **Préstamos** e **Historial** (de 20 en 20),
  **Reservas** (copias para recoger con «Ya no la quiero» y listas de espera con su puesto), **Buscar** (ficha con
  dónde está y «Avísame cuando esté libre»), **Actividades** (las suyas, con «Darme de baja», «Añadir a mi calendario» y «Valorar»;
  y la programación con «Apuntarme» o «Apuntarme a la lista de espera»), **Multas y recibos** y **Mi cuenta** (email y teléfono, contraseña,
  salir). El personal que entra en `/mi/` va a `/app/`, y un socio en `/app/` recibe un enlace a su portal.
- **Quiosco** (`/quiosco/`, sin cuenta): una sola caja busca a la vez en título, autor y tema, con filtros Todo /
  Libros / Revistas / Películas y «Solo disponibles» (también sin texto). El inicio muestra temas, **próximas actividades** y **novedades**;
  la ficha da la sección con su planta y lugar y el **tejuelo en grande**, y «Más de este autor» / «Más sobre este tema». Nunca dice quién tiene una
  copia. Botón **«A+ Letra más grande»** (letra un 25 % mayor; pasa a «Letra normal»). A los 50 s sin tocarlo pregunta «¿Sigues ahí?» y a los 60 s
  vuelve al inicio y quita la letra grande. En el PC de
  la entrada, ábrelo en modo kiosco del navegador, p. ej. `chrome --kiosk http://servidor:8000/quiosco/`.
  **Sin conexión con el servidor** sigue buscando en su **copia local del catálogo** (`GET /api/v1/catalogo`, sin
  disponibilidad ni datos de personas, guardada en IndexedDB y renovada cada 30 min con ETag/304; el servidor la
  calcula como mucho cada 5 min). Avisa de que no sabe qué está prestado y dice dónde suele estar cada obra. Con
  HTTPS o en `localhost` guarda también la aplicación, así que arranca aunque el navegador se reinicie sin red.
- **Seguridad**: el token vive en `sessionStorage` (se borra al cerrar la pestaña) y al caducar se vuelve a pedir la
  contraseña sin perder la pantalla. Los datos se pintan siempre como texto, nunca como HTML, y la cabecera
  `Content-Security-Policy` solo permite scripts del propio servidor.
- **Prueba de humo en navegador** (opcional):

```bash
uv sync --group navegador
python -m playwright install chromium            # o usa tu Chrome: set BIBLIOTECA_CHROME=C:\ruta\chrome.exe
python -m pytest -q tests/navegador
set BIBLIOTECA_CAPTURAS=capturas && python -m pytest -q tests/navegador   # además guarda capturas PNG
```
