# Despliegue con Docker


`compose.yaml` levanta cinco servicios: **db** (Postgres 18, sin puerto hacia fuera), **migrar** (aplica
`alembic upgrade head` y termina), **api** (la API con la interfaz web, en `http://127.0.0.1:8000/`) y
**avisos** (barrido cada 5 minutos y reparto cada minuto de los emails y notificaciones; misma imagen, sin
puertos) y **copias** (copia diaria de la base con rotación, ver abajo). Los de la aplicación arrancan solo cuando la base está sana y la migración ha terminado bien. Con
`--profile correo` se añade **mailpit**, un buzón falso para desarrollo en `http://127.0.0.1:8025/`.

```bash
cp .env.example .env            # Windows: copy .env.example .env
# Rellena en .env POSTGRES_PASSWORD, BIBLIOTECA_APP_CLAVE y BIBLIOTECA_JWT_SECRETO, cada una con:
python -c "import secrets; print(secrets.token_urlsafe(32))"
docker compose up -d --build
docker compose ps                                                     # api "healthy"
docker compose run --rm api python -m biblioteca.api crear-personal --nombre "Marta Gil" --email marta@biblioteca.es
docker compose run --rm api python -m biblioteca.api sembrar-demo     # opcional, solo en base vacía
docker compose logs -f api
```

- **Seguridad**: la API corre con el usuario `biblioteca` (uid 10001, nunca root), sistema de ficheros de solo
  lectura, sin capacidades de Linux y sin poder escalar privilegios. Se conecta con el rol `biblioteca_app`, que
  solo lee y escribe datos (no crea ni borra tablas); las migraciones usan el dueño (`POSTGRES_USER`).
- **Secretos** solo en `.env` (está en `.gitignore`). Compose se niega a arrancar si falta alguno.
- El rol `biblioteca_app` se crea **solo la primera vez** que se inicia el volumen
  (`docker/postgres/01-rol-app.sh`). Para cambiar su clave después, usa `ALTER ROLE` (ver el script).
- **Windows**: `.gitattributes` obliga a que los `.sh`, el `Dockerfile` y los `.yaml` lleguen con finales LF.
  Si ves `password authentication failed for user "biblioteca_app"`, el script de inicio no se ejecutó
  (p. ej. tenía CRLF): vuelve a sacar el fichero de Git y crea de nuevo el volumen (ver aviso de `down -v`).
- **Un solo proceso** de uvicorn: el límite de consultas del catálogo público vive en memoria. A la red se sirve
  por HTTPS con el perfil `https` (ver abajo).
- Imágenes publicadas por el CI: `ghcr.io/angelkaifer/biblioteca-municipal:1.0.0` (cada versión, también
  `1.0` y `latest`) y `:main` (último cambio). En producción usa una versión fija:
  `BIBLIOTECA_IMAGEN=ghcr.io/angelkaifer/biblioteca-municipal:1.0.0 docker compose up -d --no-build`.

## Avisos por email y en el móvil

1. En `.env`: `BIBLIOTECA_CORREO=smtp`, el servidor (`BIBLIOTECA_SMTP_*`), el remitente y
   `BIBLIOTECA_URL_PUBLICA` (ver `.env.example`). Para probar sin enviar nada de verdad, usa Mailpit
   (instrucciones al principio de `compose.yaml`) y `docker compose --profile correo up -d`.
2. Para el móvil: `docker compose run --rm api python -m biblioteca.avisos claves-push` y copia las tres líneas
   en `.env`. La privada es secreta y solo la recibe el contenedor `avisos`. El push necesita la web en **https**.
3. `docker compose run --rm avisos python -m biblioteca.avisos prueba --para tu@email.es` comprueba el correo.
4. En la pantalla **Mensajes** pulsa «Activar avisos». Solo se avisa de lo ocurrido desde ese día.

- El dominio del remitente necesita **SPF y DKIM** (lo da el proveedor de correo) o los avisos acabarán en spam.
- La contraseña SMTP la reciben `api` (envía al momento el código de acceso y el correo de prueba) y `avisos`.
- Dos contenedores `avisos` a la vez no duplican nada: un cerrojo de Postgres deja trabajar solo a uno y la
  clave única de cada aviso impide enviarlo dos veces.

## HTTPS en la red de la biblioteca (perfil `https`)

La API solo escucha en `127.0.0.1`. Para que entren los puestos del mostrador, el quiosco y los móviles de los
socios, el servicio **caddy** (Caddy 2) sirve la web por HTTPS en los puertos 80 y 443 del equipo, redirige
`http://` a `https://`, añade HSTS y pasa a la API la IP real de cada cliente (la API solo se fía de la IP fija del
proxy, así nadie se salta el límite de peticiones inventándose otra).

```bash
# En .env:
#   BIBLIOTECA_DOMINIO=biblioteca.lan, 192.168.1.10     # nombre(s) o IP del servidor en la red
#   BIBLIOTECA_TLS=internal                             # o tu email con un dominio público (Let's Encrypt)
#   BIBLIOTECA_URL_PUBLICA=https://biblioteca.lan
docker compose --profile https up -d
docker compose cp caddy:/data/caddy/pki/authorities/local/root.crt biblioteca-raiz.crt   # solo con «internal»
```

- **Red local sin dominio público (`internal`)**: Caddy crea su propia autoridad de certificados. Instala
  `biblioteca-raiz.crt` una vez en cada equipo y móvil que vaya a entrar (Windows: doble clic → Instalar →
  «Entidades de certificación raíz de confianza»; Android: Ajustes → Seguridad → Instalar certificado; iPhone:
  abrir el fichero, instalar el perfil y activarlo en Ajustes → General → Información → Confianza de
  certificados). Sin eso el navegador avisa de que la conexión no es segura y el **push en el móvil no funciona**.
  Para que `biblioteca.lan` funcione, dalo de alta en el router (DNS local) o usa la IP.
- **Dominio público (Let's Encrypt)**: pon tu email en `BIBLIOTECA_TLS`; el dominio debe apuntar a este equipo y
  el puerto 80 llegar desde internet. No hay que instalar nada en los móviles.
- **Cortafuegos**: los puertos 80 y 443 se abren en todas las interfaces del equipo. Permite solo la red de la
  biblioteca (Windows: regla de entrada para 443 con ámbito «Subred local»). No abras 443 en el router salvo que
  quieras que el portal del socio se vea desde fuera.
- El volumen `caddy-datos` guarda los certificados y la **clave privada de la autoridad propia**: no lo borres
  (habría que volver a instalar la raíz en todos los equipos) ni lo compartas.
- La red interna entre Caddy y la API es `172.31.254.0/27` (Caddy en `.2`; la API toma una de `.16/28`); si
  choca con otra red del equipo, cambia `BIBLIOTECA_RED_FRONTAL`, `BIBLIOTECA_RED_FRONTAL_DINAMICA` y
  `BIBLIOTECA_IP_PROXY` en `.env`.

## Copias de seguridad

El servicio **copias** hace una copia diaria de la base (`pg_dump`, formato propio de Postgres) a partir de
`BIBLIOTECA_COPIA_HORA` (03:00 por defecto, hora de la biblioteca). Si el equipo estaba apagado a esa hora, la
copia del día se hace en cuanto arranca. Cada copia se comprueba (`pg_restore --list`) y lleva su suma SHA-256.

- **Rotación**: se guarda la más reciente de cada uno de los últimos 7 días, 4 semanas y 6 meses que tengan copia
  (`BIBLIOTECA_COPIAS_DIARIAS/SEMANALES/MENSUALES`); el resto se borra. Con los valores por defecto hay unas
  14 copias y la más antigua tiene unos 6 meses.
- **Dónde**: en el volumen `copias` de Docker. Para verlas y llevarlas a otro disco, pon una carpeta del equipo en
  `BIBLIOTECA_CARPETA_COPIAS` (p. ej. `./copias` o `D:/copias-biblioteca`). **Una copia en el mismo disco no
  protege de que el disco se rompa**: llévala con regularidad a un disco externo o a un NAS.
- Las copias **contienen datos personales** (RGPD): la carpeta solo la puede leer el usuario `postgres` del
  contenedor (`chmod 700`). Guarda las copias externas cifradas o bajo llave. Un socio anonimizado sigue en las
  copias antiguas hasta que la rotación las borra (6 meses por defecto); ver [privacidad.md](privacidad.md).
- En Linux, si usas una carpeta del equipo, el servicio la pone a nombre del uid 999 (`postgres`) y modo 700.

```bash
docker compose run --rm copias copiar          # copia ahora (antes de actualizar, por ejemplo)
docker compose run --rm copias listar
docker compose run --rm copias restaurar       # SIMULACIÓN con la última: la restaura en una base temporal,
                                               # comprueba que trae datos y la borra. No toca nada.
```

> **Cuidado: restaurar sustituye los datos actuales** por los de la copia; lo hecho después de la copia se pierde
> de la base en uso. Haz antes la simulación y una copia nueva (`copiar`). La base anterior **no se borra**: se
> guarda renombrada (`biblioteca_anterior_FECHA`) por si hay que volver atrás.

```bash
docker compose run --rm copias copiar                                   # copia del estado actual, por si acaso
docker compose stop api avisos
docker compose run --rm copias restaurar biblioteca-AAAAMMDD-HHMMSS.dump --aplicar
docker compose start api avisos
# Cuando compruebes que todo va bien, borra la anterior (te dice el nombre exacto):
docker compose exec db psql -U biblioteca_admin -d postgres -c 'DROP DATABASE "biblioteca_anterior_..."'
```

El CI hace en cada cambio una copia, la restaura de verdad sobre una base modificada y comprueba que la API
vuelve a funcionar con los datos de la copia.

> **Cuidado**: `docker compose down -v` **borra los volúmenes**: la base **y las copias** si están en el volumen
> `copias`. Para parar sin perder nada: `docker compose down` (sin `-v`).


## Actualizar

```bash
docker compose run --rm copias copiar   # copia del estado actual antes de actualizar
git pull
docker compose up -d --build            # «migrar» pone el esquema al día antes de arrancar la API
```

> Una migración puede cambiar datos: haz siempre la copia antes. `alembic downgrade <versión>` deshace cambios,
> pero `alembic downgrade base` borra todas las tablas.
