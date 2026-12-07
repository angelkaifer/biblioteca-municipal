/**
 * Portal del socio ("Mi biblioteca"): sesión, activación con código, pestañas y router por "#/ruta".
 *
 * - Cada pantalla es una función de `pantallas/` con `(contenedor, ctx, parametros)`.
 * - `ctx` lleva la biblioteca (nombre, municipio, hoy), la cuenta, el id del socio,
 *   `ir(ruta)` para navegar y `recargar()` para volver a pintar la pantalla actual.
 * - El personal que entra aquí va a su vista (/app/): este portal es solo para socios.
 */

import { api, alCaducarLaSesion, entrar, pedir, sesion } from "../comun/api.js";
import { fecha, h, poner } from "../comun/formato.js";
import { cajaError } from "../comun/ui.js";
import { mostrarInicio } from "./pantallas/inicio.js";
import { mostrarHistorial, mostrarPrestamos } from "./pantallas/prestamos.js";
import { mostrarReservas } from "./pantallas/reservas.js";
import { mostrarMultas } from "./pantallas/multas.js";
import { mostrarBuscar, mostrarObra } from "./pantallas/buscar.js";
import { mostrarCuenta } from "./pantallas/cuenta.js";
import { mostrarNivel } from "./pantallas/nivel.js";
import { mostrarActividades } from "./pantallas/actividades.js";
import { mostrarCertificado, mostrarRuta } from "./pantallas/ruta.js";

const RUTAS = [
  [/^\/?$/, "inicio", mostrarInicio],
  [/^\/prestamos$/, "prestamos", mostrarPrestamos],
  [/^\/historial$/, "prestamos", mostrarHistorial],
  [/^\/reservas$/, "reservas", mostrarReservas],
  [/^\/multas$/, "cuenta", mostrarMultas],
  [/^\/buscar(?:\?(?<consulta>.*))?$/, "buscar", mostrarBuscar],
  [/^\/obra\/(?<id>\d+)$/, "buscar", mostrarObra],
  [/^\/cuenta$/, "cuenta", mostrarCuenta],
  [/^\/nivel$/, "inicio", mostrarNivel],
  [/^\/actividades$/, "actividades", mostrarActividades],
  [/^\/ruta$/, "inicio", mostrarRuta],
  [/^\/ruta\/certificado$/, "inicio", mostrarCertificado],
];

const $ = (id) => document.getElementById(id);
const ctx = {
  biblioteca: { nombre: "Mi biblioteca", municipio: "", hoy: new Date().toISOString().slice(0, 10) },
  cuenta: null,
  get socioId() { return this.cuenta?.socio_id; },
  ir: (ruta) => { location.hash = "#" + ruta; },
  recargar: () => enrutar(),
};

let navegacion = 0;
let modoActivar = false;

async function enrutar() {
  const ruta = location.hash.replace(/^#/, "") || "/";
  const contenedor = $("contenido");
  const numero = ++navegacion;
  for (const [patron, seccion, mostrar] of RUTAS) {
    const encaje = ruta.match(patron);
    if (!encaje) continue;
    for (const enlace of document.querySelectorAll(".pestanas a")) {
      const activa = enlace.dataset.seccion === seccion;
      enlace.classList.toggle("activa", activa);
      if (activa) enlace.setAttribute("aria-current", "page");
      else enlace.removeAttribute("aria-current");
    }
    poner(contenedor, h("div.vacio", null, "Cargando…"));
    try {
      const pantalla = h("div.pila");
      await mostrar(pantalla, ctx, encaje.groups || {});
      if (numero === navegacion) poner(contenedor, pantalla); // Ignora pantallas que llegan tarde.
    } catch (error) {
      if (numero === navegacion) poner(contenedor, cajaError(error, "No se ha podido cargar"));
    }
    if (numero === navegacion) contenedor.focus({ preventScroll: true });
    return;
  }
  ctx.ir("/");
}

function mostrarAplicacion() {
  modoActivar = false; // Al salir, la próxima vez se entra con email y contraseña.
  $("pantalla-entrar").hidden = true;
  $("aplicacion").hidden = false;
  $("fecha-hoy").textContent = fecha(ctx.biblioteca.hoy);
  enrutar();
}

// ---------------------------------------------------------------- entrar y activar

function cambiarModo(activar) {
  modoActivar = activar;
  $("formulario-entrar").hidden = activar;
  $("formulario-activar").hidden = !activar;
  $("cambiar-modo").textContent = activar ? "Ya tengo cuenta: entrar" : "Tengo un código del mostrador";
  poner($("entrar-error"));
  (activar ? $("formulario-activar").numero_carnet : $("formulario-entrar").email).focus();
}

function mostrarEntrada(mensaje = null) {
  ctx.cuenta = null;
  $("aplicacion").hidden = true;
  $("pantalla-entrar").hidden = false;
  cambiarModo(modoActivar);
  if (mensaje) poner($("entrar-error"), mensaje instanceof Node ? mensaje : h("div.mensaje.aviso", { role: "alert" }, mensaje));
}

/** El personal tiene su propia vista: se le lleva allí con la sesión abierta. */
function aceptarCuenta(cuenta) {
  if (cuenta.rol === "BIBLIOTECARIO") {
    location.assign("/app/");
    return false;
  }
  ctx.cuenta = cuenta;
  return true;
}

/** Envía un formulario de la pantalla de entrada con el botón desactivado mientras tanto. */
function alEnviar(formulario, accion) {
  formulario.addEventListener("submit", async (evento) => {
    evento.preventDefault();
    const boton = formulario.querySelector("button[type=submit]");
    boton.disabled = true;
    poner($("entrar-error"));
    try {
      if (aceptarCuenta(await accion(formulario))) {
        formulario.reset();
        mostrarAplicacion();
      }
    } catch (e) {
      poner($("entrar-error"), cajaError(e, modoActivar ? "No se ha podido activar" : "No se ha podido entrar"));
    } finally {
      boton.disabled = false;
    }
  });
}

async function activar(f) {
  if (f.contrasena.value !== f.repetida.value) throw new Error("Las dos contraseñas no coinciden.");
  const token = await pedir("POST", "/auth/activar", {
    reintento: true,
    cuerpo: {
      numero_carnet: f.numero_carnet.value.trim(), codigo: f.codigo.value.trim(),
      contrasena: f.contrasena.value, email: f.email.value.trim() || null,
    },
  });
  sesion.guardar(token.access_token);
  return api.get("/auth/yo");
}

// ---------------------------------------------------------------- arranque

async function iniciar() {
  try {
    ctx.biblioteca = await api.get("/biblioteca");
  } catch {
    // Sin datos de cabecera se sigue con los valores por defecto.
  }
  document.title = `Mi biblioteca · ${ctx.biblioteca.nombre}`;
  $("nombre-biblioteca").textContent = ctx.biblioteca.nombre;
  $("entrar-titulo").textContent = ctx.biblioteca.nombre;
  $("entrar-municipio").textContent = `Mi biblioteca${ctx.biblioteca.municipio ? " · " + ctx.biblioteca.municipio : ""}`;

  // Sesión caducada o cerrada desde otro sitio (p. ej. al cambiar la contraseña): se vuelve a entrar.
  alCaducarLaSesion(async () => {
    if (ctx.cuenta) mostrarEntrada("Tu sesión ha terminado. Vuelve a entrar.");
    return false;
  });
  window.addEventListener("hashchange", () => { if (ctx.cuenta) enrutar(); });

  alEnviar($("formulario-entrar"), (f) => entrar(f.email.value.trim(), f.contrasena.value));
  alEnviar($("formulario-activar"), activar);
  $("cambiar-modo").addEventListener("click", () => cambiarModo(!modoActivar));
  document.addEventListener("click", (e) => {
    if (e.target.closest?.("[data-salir]")) {
      sesion.borrar();
      mostrarEntrada();
    }
  });

  if (sesion.token) {
    try {
      if (aceptarCuenta(await api.get("/auth/yo"))) mostrarAplicacion();
      return;
    } catch {
      sesion.borrar(); // Token caducado o no válido: se pide entrar.
    }
  }
  mostrarEntrada();
}

iniciar();
