#!/bin/sh
# Crea el rol con el que se conecta la API: sin superusuario, sin crear tablas ni bases,
# solo leer y escribir datos. Las tablas las crea el dueño (POSTGRES_USER) al migrar.
#
# Lo ejecuta la imagen oficial de Postgres SOLO la primera vez, cuando el volumen está vacío.
# Si cambias BIBLIOTECA_APP_CLAVE después, cámbiala también dentro de la base:
#   docker compose exec db psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "ALTER ROLE biblioteca_app PASSWORD '...'"
set -eu

: "${BIBLIOTECA_APP_CLAVE:?Falta BIBLIOTECA_APP_CLAVE (contraseña del rol biblioteca_app)}"

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
     -v clave="$BIBLIOTECA_APP_CLAVE" <<'SQL'
CREATE ROLE biblioteca_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT PASSWORD :'clave';
REVOKE ALL ON DATABASE :"DBNAME" FROM PUBLIC;
GRANT CONNECT ON DATABASE :"DBNAME" TO biblioteca_app;
GRANT USAGE ON SCHEMA public TO biblioteca_app;
-- Lo que cree el dueño al migrar (tablas y secuencias de los id) queda disponible para la API.
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO biblioteca_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO biblioteca_app;
SQL
