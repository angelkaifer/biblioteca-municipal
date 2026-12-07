#!/bin/bash
# Copias de seguridad de la base de la biblioteca: copia diaria, rotación y restauración.
#
# Corre en el servicio «copias» de compose.yaml (imagen oficial de Postgres, que trae pg_dump,
# pg_restore y gosu). Arranca como root solo para dar la carpeta de copias al usuario postgres
# y en seguida baja a ese usuario: nunca copia ni restaura como root.
#
# Uso (dentro del contenedor):
#   copias.sh servicio                  bucle: una copia al día a partir de BIBLIOTECA_COPIA_HORA
#   copias.sh copiar                    una copia ahora (y rotación)
#   copias.sh listar                    copias guardadas, de la más nueva a la más antigua
#   copias.sh restaurar [ARCHIVO|ultima] [--aplicar]
#                                       sin --aplicar: la restaura en una base temporal, la comprueba
#                                       y la borra (simulación, no toca nada). Con --aplicar: sustituye
#                                       la base «biblioteca» y conserva la anterior renombrada.
#   copias.sh rotar [CARPETA]           aplica la rotación (la usa «copiar»; también para pruebas)
#
# Variables:
#   PGHOST, PGUSER, PGPASSWORD          conexión con el dueño de la base (no con biblioteca_app)
#   BIBLIOTECA_BASE                     base que se copia (biblioteca)
#   BIBLIOTECA_COPIA_HORA               HH:MM, hora local a partir de la que se hace la del día (03:00)
#   BIBLIOTECA_COPIAS_DIARIAS           días distintos que se guardan (7, mínimo 1)
#   BIBLIOTECA_COPIAS_SEMANALES         semanas distintas que se guardan (4)
#   BIBLIOTECA_COPIAS_MENSUALES         meses distintos que se guardan (6)
#   TZ                                  zona horaria de la biblioteca (Europe/Madrid)
set -euo pipefail

CARPETA=/copias
BASE="${BIBLIOTECA_BASE:-biblioteca}"
PREFIJO="$BASE-"
LATIDO=/tmp/latido
REINTENTO_SEGUNDOS=1800

log() { printf '%s copias: %s\n' "$(date '+%F %T')" "$*" >&2; }
error() { log "ERROR: $*"; exit 1; }

entero() {
    # entero NOMBRE VALOR MINIMO: valida un entero >= MINIMO o termina con un mensaje claro.
    [[ "$2" =~ ^[0-9]+$ ]] || error "$1 debe ser un número entero (es «$2»)"
    (( 10#$2 >= $3 )) || error "$1 debe ser al menos $3 (es $2)"
}

# --- Rotación ---------------------------------------------------------------------------------
# Para cada periodo (día, semana ISO, mes) se guarda la copia más reciente de cada uno de los
# N últimos periodos que tienen alguna copia. Una copia se queda si alguna regla la elige; el resto
# se borra. Con DIARIAS >= 1 la más reciente se guarda siempre.
rotar() {
    local carpeta="${1:-$CARPETA}"
    local diarias="${BIBLIOTECA_COPIAS_DIARIAS:-7}"
    local semanales="${BIBLIOTECA_COPIAS_SEMANALES:-4}"
    local mensuales="${BIBLIOTECA_COPIAS_MENSUALES:-6}"
    entero BIBLIOTECA_COPIAS_DIARIAS "$diarias" 1
    entero BIBLIOTECA_COPIAS_SEMANALES "$semanales" 0
    entero BIBLIOTECA_COPIAS_MENSUALES "$mensuales" 0

    local -A dias=() semanas=() meses=()
    local archivo nombre fecha dia semana mes guardar borradas=0
    # Nombres biblioteca-AAAAMMDD-HHMMSS.dump: el orden alfabético inverso es el cronológico inverso.
    while IFS= read -r archivo; do
        nombre="${archivo##*/}"
        fecha="${nombre#"$PREFIJO"}"
        dia="${fecha:0:8}"
        mes="${fecha:0:6}"
        semana="$(date -d "$dia" +%G-%V)"
        guardar=0
        if [[ -z "${dias[$dia]+x}" ]] && (( ${#dias[@]} < diarias )); then dias[$dia]=1; guardar=1; fi
        if [[ -z "${semanas[$semana]+x}" ]] && (( ${#semanas[@]} < semanales )); then semanas[$semana]=1; guardar=1; fi
        if [[ -z "${meses[$mes]+x}" ]] && (( ${#meses[@]} < mensuales )); then meses[$mes]=1; guardar=1; fi
        if (( guardar == 0 )); then
            rm -f -- "$archivo" "$archivo.sha256"
            borradas=$((borradas + 1))
        fi
    done < <(find "$carpeta" -maxdepth 1 -type f -name "${PREFIJO}[0-9]*-[0-9]*.dump" | sort -r)
    log "rotación: $borradas copia(s) borrada(s)"
}

# --- Copiar -----------------------------------------------------------------------------------
copiar() {
    # Cada paso se comprueba a mano: «set -e» no actúa dentro de «if ! copiar» del servicio.
    local marca destino parcial
    marca="$(date +%Y%m%d-%H%M%S)"
    destino="$CARPETA/$PREFIJO$marca.dump"
    parcial="$destino.parcial"
    log "copiando la base «$BASE» en ${destino##*/}"
    if ! pg_dump --format=custom --compress=6 --dbname="$BASE" --file="$parcial"; then
        rm -f -- "$parcial"; log "ERROR: pg_dump ha fallado"; return 1
    fi
    # Una copia que pg_restore no sabe leer no vale: se comprueba antes de darla por buena.
    if ! pg_restore --list "$parcial" > /dev/null; then
        rm -f -- "$parcial"; log "ERROR: la copia recién hecha no se puede leer"; return 1
    fi
    mv -- "$parcial" "$destino" || return 1
    (cd "$CARPETA" && sha256sum -- "${destino##*/}" > "${destino##*/}.sha256") || return 1
    log "copia correcta: ${destino##*/} ($(du -h -- "$destino" | cut -f1))"
    rotar "$CARPETA"
}

listar() {
    local archivo
    find "$CARPETA" -maxdepth 1 -type f -name "${PREFIJO}*.dump" | sort -r | while IFS= read -r archivo; do
        printf '%s\t%s\n' "${archivo##*/}" "$(du -h -- "$archivo" | cut -f1)"
    done
}

# --- Restaurar --------------------------------------------------------------------------------
psql_admin() { psql --no-psqlrc --quiet --set=ON_ERROR_STOP=1 --dbname=postgres "$@"; }

elegir_copia() {
    local pedido="${1:-ultima}" archivo
    if [[ "$pedido" == "ultima" ]]; then
        archivo="$(find "$CARPETA" -maxdepth 1 -type f -name "${PREFIJO}*.dump" | sort -r | head -n 1)"
        [[ -n "$archivo" ]] || error "no hay ninguna copia en $CARPETA"
    else
        # Solo nombres de la carpeta de copias: nada de rutas que salgan de ella.
        [[ "$pedido" != */* ]] || error "indica solo el nombre de la copia (ver «listar»)"
        archivo="$CARPETA/$pedido"
        [[ -f "$archivo" ]] || error "no existe la copia $pedido"
    fi
    printf '%s\n' "$archivo"
}

comprobar_integridad() {
    local archivo="$1"
    if [[ -f "$archivo.sha256" ]]; then
        (cd "$CARPETA" && sha256sum --check --quiet -- "${archivo##*/}.sha256") \
            || error "la suma SHA-256 no coincide: ${archivo##*/} está dañada"
    else
        log "aviso: ${archivo##*/} no tiene suma SHA-256; solo se comprueba que pg_restore la lee"
    fi
    pg_restore --list "$archivo" > /dev/null || error "pg_restore no puede leer ${archivo##*/}"
}

restaurar_en() {
    # restaurar_en BASE ARCHIVO: crea BASE vacía y vuelca en ella la copia (para en el primer error).
    psql_admin --set=base="$1" <<<'CREATE DATABASE :"base" TEMPLATE template0;' \
        && pg_restore --exit-on-error --dbname="$1" "$2"
}

resumen() {
    # Versión del esquema y número de socios y ejemplares: prueba de que la copia trae datos de verdad.
    psql --no-psqlrc --quiet --tuples-only --no-align --dbname="$1" --field-separator=' ' <<'SQL'
SELECT 'esquema=' || (SELECT version_num FROM alembic_version),
       'socios=' || (SELECT count(*) FROM socios),
       'ejemplares=' || (SELECT count(*) FROM ejemplares);
SQL
}

dar_permisos() {
    # La copia trae los permisos de tablas y secuencias; los de la propia base no viajan en pg_dump.
    psql_admin --set=base="$1" <<'SQL'
REVOKE ALL ON DATABASE :"base" FROM PUBLIC;
GRANT CONNECT ON DATABASE :"base" TO biblioteca_app;
SQL
    psql --no-psqlrc --quiet --set=ON_ERROR_STOP=1 --dbname="$1" \
        --command="GRANT USAGE ON SCHEMA public TO biblioteca_app"
}

restaurar() {
    local pedido="ultima" aplicar=0 archivo temporal marca anterior
    for arg in "$@"; do
        case "$arg" in
            --aplicar) aplicar=1 ;;
            -*) error "opción desconocida: $arg" ;;
            *) pedido="$arg" ;;
        esac
    done
    archivo="$(elegir_copia "$pedido")"
    comprobar_integridad "$archivo"
    marca="$(date +%Y%m%d%H%M%S)"
    temporal="${BASE}_restaurando_$marca"
    log "restaurando ${archivo##*/} en la base temporal $temporal"
    if ! restaurar_en "$temporal" "$archivo"; then
        psql_admin --set=base="$temporal" <<<'DROP DATABASE IF EXISTS :"base";' || true
        error "la restauración falló; la base «$BASE» no se ha tocado"
    fi
    log "copia restaurada: $(resumen "$temporal")"

    if (( aplicar == 0 )); then
        psql_admin --set=base="$temporal" <<<'DROP DATABASE :"base";'
        log "SIMULACIÓN correcta: la copia se puede restaurar. Nada ha cambiado."
        log "para sustituir la base de verdad: restaurar ${archivo##*/} --aplicar"
        return
    fi

    anterior="${BASE}_anterior_$marca"
    dar_permisos "$temporal"
    # Se cierran las entradas a la base actual, se cortan sus conexiones (la API y los avisos se
    # reconectan solos) y se cambian los nombres. La anterior se queda sin admitir conexiones.
    if ! psql_admin --set=base="$BASE" --set=anterior="$anterior" --set=nueva="$temporal" <<'SQL'
ALTER DATABASE :"base" WITH ALLOW_CONNECTIONS false;
SELECT pg_terminate_backend(pid) FROM pg_stat_activity
 WHERE datname = :'base' AND pid <> pg_backend_pid();
ALTER DATABASE :"base" RENAME TO :"anterior";
ALTER DATABASE :"nueva" RENAME TO :"base";
SQL
    then
        # Si la base ya se había renombrado, vuelve a su nombre; después admite conexiones otra vez.
        psql_admin --set=base="$BASE" --set=anterior="$anterior" \
            <<<'ALTER DATABASE :"anterior" RENAME TO :"base";' 2> /dev/null || true
        psql_admin --set=base="$BASE" <<<'ALTER DATABASE :"base" WITH ALLOW_CONNECTIONS true;' || true
        error "no se pudo cambiar la base; «$BASE» sigue siendo la de antes y la copia está en «$temporal»"
    fi
    log "RESTAURADA: «$BASE» es ahora ${archivo##*/}. La anterior se guarda como «$anterior»."
    log "cuando compruebes que todo va bien, bórrala con: DROP DATABASE \"$anterior\";"
}

# --- Servicio ---------------------------------------------------------------------------------
servicio() {
    local hora="${BIBLIOTECA_COPIA_HORA:-03:00}" hoy ahora ultima_falla=0
    [[ "$hora" =~ ^([01][0-9]|2[0-3]):[0-5][0-9]$ ]] || error "BIBLIOTECA_COPIA_HORA debe ser HH:MM (es «$hora»)"
    rotar "$CARPETA" > /dev/null 2>&1 || error "configuración de rotación no válida"
    log "servicio en marcha: copia diaria a partir de las $hora ($(date +%Z)) en $CARPETA"
    while true; do
        touch "$LATIDO"
        hoy="$(date +%Y%m%d)"
        ahora="$(date +%H:%M)"
        # Si el equipo estaba apagado a la hora fijada, la copia del día se hace en cuanto vuelve.
        if [[ ! "$ahora" < "$hora" ]] \
            && [[ -z "$(find "$CARPETA" -maxdepth 1 -name "$PREFIJO$hoy-*.dump" -print -quit)" ]] \
            && (( $(date +%s) - ultima_falla >= REINTENTO_SEGUNDOS )); then
            if ! (copiar); then
                ultima_falla="$(date +%s)"
                log "ERROR: la copia de hoy ha fallado; se reintenta en $((REINTENTO_SEGUNDOS / 60)) minutos"
            fi
        fi
        sleep 60
    done
}

# --- Entrada ----------------------------------------------------------------------------------
orden="${1:-servicio}"
[[ $# -gt 0 ]] && shift

if [[ "$orden" == "rotar" ]]; then
    rotar "$@"
    exit
fi

if [[ "$(id -u)" == "0" ]]; then
    # La carpeta de copias contiene datos personales: solo la lee y escribe el usuario postgres.
    mkdir -p "$CARPETA"
    chown postgres:postgres "$CARPETA"
    chmod 700 "$CARPETA"
    exec gosu postgres bash "$0" "$orden" "$@"
fi

umask 077
case "$orden" in
    servicio) servicio ;;
    copiar) copiar ;;
    listar) listar ;;
    restaurar) restaurar "$@" ;;
    *) error "orden desconocida: $orden (servicio, copiar, listar, restaurar, rotar)" ;;
esac
