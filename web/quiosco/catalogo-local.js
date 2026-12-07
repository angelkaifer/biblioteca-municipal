/**
 * Copia local del catálogo para el quiosco: si el servidor no responde, se sigue buscando
 * aquí y se dice en qué estantería suele estar cada obra.
 *
 * - Se descarga de GET /api/v1/catalogo al arrancar y cada 30 minutos. Con su ETag, si no
 *   cambió nada el servidor responde 304 y no se descarga otra vez.
 * - Se guarda en IndexedDB (sin límite práctico de tamaño, a diferencia de localStorage).
 * - No dice si una copia está libre: eso cambia a cada momento. Tampoco hay datos de personas.
 * - La búsqueda se parece a la del servidor, algo más tolerante: todas las palabras, en
 *   cualquier orden y sin distinguir mayúsculas ni acentos, en título, autoría y temas
 *   (o solo en el campo del atajo).
 */

import { BASE } from "../comun/api.js";

const BASE_DATOS = "biblioteca-quiosco";
const ALMACEN = "catalogo";
const CLAVE = "actual";
const CADA_MS = 30 * 60 * 1000;

let actual = null; // {etag, guardado (ISO), secciones: Map, obras: [...] con texto normalizado}

/** Texto en minúsculas y sin acentos, para comparar. */
export function normalizar(texto) {
  return String(texto ?? "").normalize("NFD").replace(/\p{Diacritic}/gu, "").toLowerCase();
}

function abrir() {
  return new Promise((resolver, rechazar) => {
    const peticion = indexedDB.open(BASE_DATOS, 1);
    peticion.onupgradeneeded = () => peticion.result.createObjectStore(ALMACEN);
    peticion.onsuccess = () => resolver(peticion.result);
    peticion.onerror = () => rechazar(peticion.error);
  });
}

async function operar(modo, accion) {
  const bd = await abrir();
  try {
    return await new Promise((resolver, rechazar) => {
      const peticion = accion(bd.transaction(ALMACEN, modo).objectStore(ALMACEN));
      peticion.onsuccess = () => resolver(peticion.result);
      peticion.onerror = () => rechazar(peticion.error);
    });
  } finally {
    bd.close();
  }
}

/** Prepara lo guardado para buscar rápido: secciones por código y texto normalizado por obra. */
function preparar(guardado) {
  const secciones = new Map(guardado.datos.secciones.map((s) => [s.codigo, s]));
  const obras = guardado.datos.obras.map((o) => {
    const autoria = normalizar(o.contribuciones.map((c) => c.nombre).join(" "));
    const temas = o.materias.map(normalizar);
    return { ...o, _titulo: normalizar(`${o.titulo} ${o.subtitulo || ""}`), _autoria: autoria, _temas: temas };
  });
  return { etag: guardado.etag, guardado: guardado.guardado, secciones, obras };
}

/**
 * Carga la copia guardada en este navegador (si la hay).
 * @returns {Promise<boolean>} Si hay copia.
 */
export async function cargar() {
  try {
    const guardado = await operar("readonly", (almacen) => almacen.get(CLAVE));
    actual = guardado ? preparar(guardado) : null;
  } catch {
    actual = null; // Sin IndexedDB (p. ej. navegación privada estricta): solo búsqueda en línea.
  }
  return Boolean(actual);
}

/**
 * Descarga el catálogo si cambió desde la última vez y lo guarda.
 * @returns {Promise<boolean>} Si se descargó una versión nueva.
 */
export async function actualizar() {
  const cabeceras = { Accept: "application/json" };
  if (actual?.etag) cabeceras["If-None-Match"] = actual.etag;
  let respuesta;
  try {
    respuesta = await fetch(`${BASE}/catalogo`, { headers: cabeceras, cache: "no-store" });
  } catch {
    return false; // Sin conexión: se sigue con la copia que haya.
  }
  if (respuesta.status === 304 || !respuesta.ok) return false;
  const guardado = { etag: respuesta.headers.get("ETag"), guardado: new Date().toISOString(), datos: await respuesta.json() };
  try {
    await operar("readwrite", (almacen) => almacen.put(guardado, CLAVE));
  } catch {
    // No se pudo guardar (cuota): se usa en memoria mientras la página siga abierta.
  }
  actual = preparar(guardado);
  return true;
}

/** Actualiza la copia ya cargada y vuelve a mirar cada 30 minutos. */
export async function mantener() {
  await actualizar();
  setInterval(actualizar, CADA_MS);
}

/** @returns {string|null} Cuándo se descargó la copia (ISO), o null si no hay. */
export const guardadoEl = () => actual?.guardado ?? null;

/** @returns {boolean} Si hay copia local para buscar. */
export const hayCopia = () => Boolean(actual);

/**
 * Busca como GET /obras, en la copia local.
 * @param {object} filtros
 * @param {string} [filtros.texto]
 * @param {""|"autor"|"materia"} [filtros.campo] Solo en ese campo (atajos de autor y tema).
 * @param {string} [filtros.tipo] libro, revista o audiovisual.
 * @param {number} [limite]
 * @returns {{elementos: object[], total: number}}
 */
export function buscar({ texto = "", campo = "", tipo = "" }, limite = 30) {
  if (!actual) return { elementos: [], total: 0 };
  const palabras = normalizar(texto).split(/\s+/).filter(Boolean);
  const tema = normalizar(texto).trim();
  const encaja = (o) => {
    if (tipo && o.tipo !== tipo) return false;
    if (campo === "materia") return !tema || o._temas.some((t) => t.includes(tema));
    const donde = campo === "autor" ? o._autoria : `${o._titulo} ${o._autoria} ${o._temas.join(" ")}`;
    return palabras.every((p) => donde.includes(p));
  };
  const encontradas = actual.obras.filter(encaja);
  return { elementos: encontradas.slice(0, limite), total: encontradas.length };
}

/**
 * Temas con cuántas obras tiene cada uno, como GET /materias.
 * @returns {{materia: string, obras: number}[]}
 */
export function materias() {
  const cuenta = new Map();
  for (const o of actual?.obras || []) for (const m of o.materias) cuenta.set(m, (cuenta.get(m) || 0) + 1);
  return [...cuenta].sort(([a], [b]) => a.localeCompare(b, "es")).map(([materia, obras]) => ({ materia, obras }));
}

/**
 * Una obra con sus sitios en forma de copia ({ubicacion, seccion}) para pintarlos igual que en línea.
 * @param {number} id
 * @returns {object|null}
 */
export function obra(id) {
  const encontrada = actual?.obras.find((o) => o.id === Number(id));
  if (!encontrada) return null;
  const sitios = encontrada.sitios.map((s) => ({ ...s, seccion: actual.secciones.get(s.seccion) }));
  return { ...encontrada, sitios };
}
