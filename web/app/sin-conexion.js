/**
 * Mostrador sin conexión: si el servidor no responde, los préstamos y devoluciones se
 * apuntan en una cola de este navegador y se envían solos cuando vuelve.
 *
 * - La cola vive en localStorage: sobrevive a cerrar la pestaña o reiniciar el equipo.
 *   Solo guarda el código de la copia, el carnet o documento escrito y quién lo apuntó.
 * - Cada operación se envía con su día real (`fecha`): el plazo y la multa se cuentan
 *   desde ese día. El servidor admite hasta 7 días atrás.
 * - Se envían en el orden en que se hicieron. Si el servidor rechaza una (la copia ya
 *   estaba prestada, el socio tiene multas…), queda como conflicto para que el personal
 *   la resuelva a mano; las demás siguen.
 * - Si una petición se cortó a medias no se sabe si llegó: al repetirla, un rechazo que
 *   deja la copia como se quería (prestada a ese socio, o devuelta) cuenta como hecha.
 *
 * Cada cambio de la cola o de la conexión lanza el evento `cola-mostrador` en window.
 */

import { BASE, ErrorApi, api } from "../comun/api.js";
import { buscarSocio } from "./pantallas/comunes.js";

const CLAVE_COLA = "biblioteca.mostrador.cola";
const ZONA_BIBLIOTECA = "Europe/Madrid";
const CADA_MS = 15000;

export const TIPOS = { PRESTAMO: "Préstamo", DEVOLUCION: "Devolución" };

/**
 * ¿El error significa que no hay servidor (red caída, proxy sin API o base de datos parada)?
 * @param {ErrorApi} error
 * @returns {boolean}
 */
export function sinServidor(error) {
  return error instanceof ErrorApi && [0, 502, 503, 504].includes(error.estado);
}

/**
 * Día de hoy en la zona de la biblioteca, según el reloj de este equipo.
 * @param {Date} [instante]
 * @returns {string} AAAA-MM-DD.
 */
export function hoyEnLaBiblioteca(instante = new Date()) {
  return new Intl.DateTimeFormat("en-CA", { timeZone: ZONA_BIBLIOTECA }).format(instante);
}

function leer() {
  try {
    const lista = JSON.parse(localStorage.getItem(CLAVE_COLA) || "[]");
    return Array.isArray(lista) ? lista : [];
  } catch {
    return []; // Cola ilegible (editada a mano): se empieza de cero antes que romper el mostrador.
  }
}

function avisarCambio() {
  window.dispatchEvent(new CustomEvent("cola-mostrador"));
}

function guardar(lista) {
  localStorage.setItem(CLAVE_COLA, JSON.stringify(lista));
  avisarCambio();
}

function cambiar(id, cambios) {
  guardar(leer().map((op) => (op.id === id ? { ...op, ...cambios } : op)));
}

function quitar(id) {
  guardar(leer().filter((op) => op.id !== id));
}

/** Operaciones apuntadas sin conexión, en el orden en que se hicieron. */
export const cola = {
  /** @returns {object[]} Todas: {id, tipo, codigo, socio, estado, fecha, instante, quien, situacion, mensaje}. */
  operaciones: leer,

  /** @returns {object[]} Las que faltan por enviar. */
  pendientes: () => leer().filter((op) => op.situacion !== "CONFLICTO"),

  /** @returns {object[]} Las que el servidor rechazó y hay que resolver a mano. */
  conflictos: () => leer().filter((op) => op.situacion === "CONFLICTO"),

  /**
   * Apunta una operación hecha sin conexión.
   * @param {object} datos
   * @param {"PRESTAMO"|"DEVOLUCION"} datos.tipo
   * @param {string} datos.codigo Código de barras de la copia.
   * @param {string} [datos.socio] Carnet o DNI/NIE (obligatorio para prestar).
   * @param {string} [datos.estado] Estado al devolver si vuelve peor (DESGASTADO o DANADO).
   * @param {string} quien Nombre de quien la apunta.
   * @returns {object} La operación apuntada.
   * @throws {Error} Si falta el código, o el socio en un préstamo.
   */
  anotar({ tipo, codigo, socio = "", estado = null }, quien) {
    const limpio = codigo.trim().toUpperCase();
    if (!TIPOS[tipo]) throw new Error(`Operación desconocida: ${tipo}`);
    if (!limpio) throw new Error("Escanea o escribe el código de la copia.");
    if (tipo === "PRESTAMO" && !socio.trim()) throw new Error("Para prestar, escribe el carnet o el DNI/NIE del socio.");
    const op = {
      id: `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 8)}`,
      tipo, codigo: limpio, socio: tipo === "PRESTAMO" ? socio.trim().toUpperCase() : null,
      estado: tipo === "DEVOLUCION" ? estado || null : null,
      fecha: hoyEnLaBiblioteca(), instante: new Date().toISOString(), quien,
      situacion: "PENDIENTE", mensaje: null,
    };
    guardar([...leer(), op]);
    return op;
  },

  /** Vuelve a intentar un conflicto en la próxima sincronización. */
  reintentar(id) {
    cambiar(id, { situacion: "PENDIENTE", mensaje: null });
  },

  /** Quita una operación (ya resuelta a mano). */
  descartar: quitar,
};

/** Error de un socio que no aparece al enviar un préstamo. */
function socioDesconocido(texto) {
  return new ErrorApi(404, "NO_ENCONTRADO", `No hay ningún socio con el carnet o documento ${texto}.`);
}

/** Envía una operación con su día real. */
async function enviar(op) {
  const codigo = encodeURIComponent(op.codigo);
  if (op.tipo === "PRESTAMO") {
    const socio = await buscarSocio(op.socio);
    if (!socio) throw socioDesconocido(op.socio);
    return api.post("/prestamos", { socio_id: socio.id, codigo_barras: op.codigo, fecha: op.fecha });
  }
  return api.post(`/prestamos/${codigo}/devolver`, { fecha: op.fecha, ...(op.estado ? { estado: op.estado } : {}) });
}

/** Tras un envío cortado: ¿la copia ya está como se quería? */
async function yaEstaHecha(op) {
  try {
    const copia = await api.get(`/ejemplares/${encodeURIComponent(op.codigo)}`);
    if (op.tipo === "DEVOLUCION") return !copia.prestamo;
    const socio = await buscarSocio(op.socio);
    return Boolean(socio && copia.prestamo?.socio_id === socio.id);
  } catch {
    return false;
  }
}

let enCurso = null;

/**
 * Envía las operaciones pendientes, en orden. Solo una sincronización a la vez.
 * @returns {Promise<{hechas: number, conflictos: number, pendientes: number}>}
 */
export function sincronizar() {
  enCurso ??= (async () => {
    let hechas = 0;
    try {
      for (const op of cola.pendientes()) {
        const cortada = op.situacion === "ENVIANDO"; // Un intento anterior no supo si llegó.
        cambiar(op.id, { situacion: "ENVIANDO" });
        try {
          await enviar(op);
          quitar(op.id);
          hechas += 1;
        } catch (error) {
          if (sinServidor(error)) {
            conexion.perdida();
            break; // Se queda ENVIANDO: al volver se comprueba si llegó.
          }
          if (error.estado === 401) { // No se volvió a entrar: no se aplicó nada.
            cambiar(op.id, { situacion: cortada ? "ENVIANDO" : "PENDIENTE" });
            break;
          }
          if (cortada && await yaEstaHecha(op)) {
            quitar(op.id);
            hechas += 1;
          } else {
            cambiar(op.id, { situacion: "CONFLICTO", mensaje: error.message });
          }
        }
      }
    } finally {
      enCurso = null;
    }
    return { hechas, conflictos: cola.conflictos().length, pendientes: cola.pendientes().length };
  })();
  return enCurso;
}

let temporizador = null;
let alVolver = async () => {};

/** Estado de la conexión con el servidor, comprobado con /salud mientras falta. */
export const conexion = {
  conectado: true,

  /**
   * Qué hacer cuando vuelve la conexión (p. ej. sincronizar si hay sesión).
   * @param {() => Promise<void>} funcion
   */
  alVolver(funcion) {
    alVolver = funcion;
  },

  /** Se perdió el servidor: se avisa y se empieza a comprobar cada 15 s. */
  perdida() {
    if (this.conectado) {
      this.conectado = false;
      avisarCambio();
    }
    temporizador ??= setInterval(() => this.comprobar(), CADA_MS);
  },

  /**
   * Pregunta al servidor si ya responde (aplicación y base de datos).
   * @returns {Promise<boolean>}
   */
  async comprobar() {
    let ok = false;
    try {
      ok = (await fetch(`${BASE}/salud`, { cache: "no-store" })).ok;
    } catch {
      ok = false;
    }
    if (ok && !this.conectado) {
      this.conectado = true;
      clearInterval(temporizador);
      temporizador = null;
      avisarCambio();
      await alVolver();
    }
    return ok;
  },
};

window.addEventListener("online", () => { if (!conexion.conectado) conexion.comprobar(); });
