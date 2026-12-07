/**
 * Cliente de la API de la Biblioteca.
 *
 * - Todas las llamadas pasan por `pedir`: añade el token, convierte los errores
 *   Problem Details (RFC 9457) en `ErrorApi` y, si la sesión caducó, pide entrar de
 *   nuevo y repite la petición una vez.
 * - El token vive en sessionStorage: desaparece al cerrar la pestaña.
 */

export const BASE = "/api/v1";
const CLAVE_TOKEN = "biblioteca.token";

/** Error de la API con su código estable (`codigo`) y el mensaje para personas. */
export class ErrorApi extends Error {
  /**
   * @param {number} estado Código HTTP (0 si no hubo respuesta).
   * @param {string} codigo Código estable, p. ej. REGLA_INCUMPLIDA o SIN_CONEXION.
   * @param {string} mensaje Mensaje para mostrar.
   * @param {object|null} cuerpo Cuerpo Problem Details completo, si lo hubo.
   */
  constructor(estado, codigo, mensaje, cuerpo = null) {
    super(mensaje);
    this.name = "ErrorApi";
    this.estado = estado;
    this.codigo = codigo;
    this.cuerpo = cuerpo;
  }
}

const CLAVE_CUENTA = "biblioteca.cuenta";

/**
 * ¿El error significa que no hay servidor (red caída, proxy sin API o base de datos parada)?
 * @param {unknown} error
 * @returns {boolean}
 */
export function sinServidor(error) {
  return error instanceof ErrorApi && [0, 502, 503, 504].includes(error.estado);
}

/**
 * Sesión del navegador, mientras la pestaña está abierta: el token y la última cuenta
 * leída (para seguir en el mostrador si se recarga sin conexión con el servidor).
 */
export const sesion = {
  get token() {
    return sessionStorage.getItem(CLAVE_TOKEN);
  },
  guardar(token) {
    sessionStorage.setItem(CLAVE_TOKEN, token);
  },
  /** @returns {object|null} La cuenta guardada con `recordarCuenta`. */
  get cuenta() {
    try {
      return JSON.parse(sessionStorage.getItem(CLAVE_CUENTA) || "null");
    } catch {
      return null;
    }
  },
  recordarCuenta(cuenta) {
    sessionStorage.setItem(CLAVE_CUENTA, JSON.stringify(cuenta));
  },
  borrar() {
    sessionStorage.removeItem(CLAVE_TOKEN);
    sessionStorage.removeItem(CLAVE_CUENTA);
  },
};

let reautenticar = null;

/**
 * Registra la función que pide entrar de nuevo cuando el token caduca.
 * @param {() => Promise<boolean>} funcion Devuelve true si se volvió a entrar.
 */
export function alCaducarLaSesion(funcion) {
  reautenticar = funcion;
}

function consultaComoTexto(consulta) {
  const params = new URLSearchParams();
  for (const [clave, valor] of Object.entries(consulta || {})) {
    if (valor !== undefined && valor !== null && valor !== "") params.set(clave, String(valor));
  }
  const texto = params.toString();
  return texto ? `?${texto}` : "";
}

async function leerError(respuesta) {
  let cuerpo = null;
  try {
    cuerpo = await respuesta.json();
  } catch {
    // Sin cuerpo JSON (p. ej. un proxy): se usa el texto de estado.
  }
  const codigo = cuerpo?.codigo || `HTTP_${respuesta.status}`;
  const mensaje = cuerpo?.detail || respuesta.statusText || "Error inesperado";
  return new ErrorApi(respuesta.status, codigo, mensaje, cuerpo);
}

/**
 * Hace una petición a la API.
 * @param {string} metodo GET, POST, PATCH o DELETE.
 * @param {string} ruta Ruta bajo /api/v1, p. ej. "/obras".
 * @param {object} [opciones]
 * @param {object} [opciones.cuerpo] JSON a enviar.
 * @param {URLSearchParams} [opciones.formulario] Formulario a enviar (solo para entrar).
 * @param {object} [opciones.consulta] Parámetros de la URL; se omiten los vacíos.
 * @param {boolean} [opciones.reintento] Uso interno: ya se reintentó tras volver a entrar.
 * @returns {Promise<any>} El JSON de la respuesta, o null si no tiene cuerpo.
 * @throws {ErrorApi} Si la API responde con error o no hay conexión.
 */
export async function pedir(metodo, ruta, { cuerpo, formulario, consulta, reintento = false } = {}) {
  const cabeceras = { Accept: "application/json" };
  if (sesion.token) cabeceras.Authorization = `Bearer ${sesion.token}`;
  let datos;
  if (cuerpo !== undefined) {
    cabeceras["Content-Type"] = "application/json";
    datos = JSON.stringify(cuerpo);
  } else if (formulario) {
    datos = formulario;
  }
  let respuesta;
  try {
    respuesta = await fetch(BASE + ruta + consultaComoTexto(consulta), { method: metodo, headers: cabeceras, body: datos });
  } catch {
    throw new ErrorApi(0, "SIN_CONEXION", "No hay conexión con el servidor. Comprueba la red e inténtalo de nuevo.");
  }
  if (respuesta.status === 401 && sesion.token && !reintento && reautenticar) {
    sesion.borrar();
    if (await reautenticar()) return pedir(metodo, ruta, { cuerpo, formulario, consulta, reintento: true });
  }
  if (!respuesta.ok) throw await leerError(respuesta);
  if (respuesta.status === 204) return null;
  return respuesta.json();
}

/**
 * Entra con email y contraseña y guarda el token.
 * @returns {Promise<object>} La cuenta (id, email, rol, socio_id).
 * @throws {ErrorApi} Si los datos no son correctos.
 */
export async function entrar(email, contrasena) {
  const formulario = new URLSearchParams({ username: email, password: contrasena });
  const token = await pedir("POST", "/auth/token", { formulario, reintento: true });
  sesion.guardar(token.access_token);
  return pedir("GET", "/auth/yo");
}

/** Atajos por método. */
export const api = {
  get: (ruta, consulta) => pedir("GET", ruta, { consulta }),
  post: (ruta, cuerpo = {}, consulta) => pedir("POST", ruta, { cuerpo, consulta }),
  patch: (ruta, cuerpo) => pedir("PATCH", ruta, { cuerpo }),
  put: (ruta, cuerpo) => pedir("PUT", ruta, { cuerpo }),
  borrar: (ruta, consulta) => pedir("DELETE", ruta, { consulta }),
};
