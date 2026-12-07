/**
 * Vista del bibliotecario: sesión, menú y router por "#/ruta".
 *
 * Cada pantalla es un módulo de `pantallas/` con `mostrar(contenedor, ctx, parametros)`.
 * `ctx` lleva los datos compartidos: la biblioteca (nombre, municipio, hoy), la cuenta
 * y `ir(ruta)` para navegar.
 */

import { api, alCaducarLaSesion, entrar, sesion } from "../comun/api.js";
import { cambiarContrasena } from "../comun/contrasena.js";
import { fecha, h, poner } from "../comun/formato.js";
import { avisar, cajaError } from "../comun/ui.js";
import * as mostrador from "./pantallas/mostrador.js";
import * as catalogo from "./pantallas/catalogo.js";
import * as secciones from "./pantallas/secciones.js";
import * as socios from "./pantallas/socios.js";
import * as avisos from "./pantallas/avisos.js";
import * as fidelidad from "./pantallas/fidelidad.js";
import * as temporadas from "./pantallas/temporadas.js";
import * as actividades from "./pantallas/actividades.js";
import * as mensajes from "./pantallas/mensajes.js";
import * as informes from "./pantallas/informes.js";
import * as privacidad from "./pantallas/privacidad.js";
import * as personal from "./pantallas/personal.js";
import * as auditoria from "./pantallas/auditoria.js";

const RUTAS = [
  [/^\/mostrador(?:\/(?<codigo>[^/]+))?$/, "mostrador", mostrador.mostrar],
  [/^\/catalogo\/nueva$/, "catalogo", catalogo.mostrarNueva],
  [/^\/catalogo\/obra\/(?<id>\d+)$/, "catalogo", catalogo.mostrarObra],
  [/^\/catalogo$/, "catalogo", catalogo.mostrar],
  [/^\/secciones$/, "secciones", secciones.mostrar],
  [/^\/socios\/nuevo$/, "socios", socios.mostrarNuevo],
  [/^\/socios\/(?<id>\d+)$/, "socios", socios.mostrarSocio],
  [/^\/socios$/, "socios", socios.mostrar],
  [/^\/avisos$/, "avisos", avisos.mostrar],
  [/^\/actividades\/(?<id>\d+)$/, "actividades", actividades.mostrarActividad],
  [/^\/actividades$/, "actividades", actividades.mostrar],
  [/^\/fidelidad$/, "fidelidad", fidelidad.mostrar],
  [/^\/temporadas\/nueva$/, "temporadas", temporadas.mostrarEditor],
  [/^\/temporadas\/(?<id>\d+)$/, "temporadas", temporadas.mostrarEditor],
  [/^\/temporadas$/, "temporadas", temporadas.mostrar],
  [/^\/mensajes$/, "mensajes", mensajes.mostrar],
  [/^\/informes$/, "informes", informes.mostrar],
  [/^\/privacidad$/, "privacidad", privacidad.mostrar],
  [/^\/personal$/, "personal", personal.mostrar],
  [/^\/registro$/, "registro", auditoria.mostrar],
];

const ROLES_PERSONAL = ["BIBLIOTECARIO", "ADMINISTRADOR"];

const $ = (id) => document.getElementById(id);
const ctx = {
  biblioteca: { nombre: "Biblioteca", municipio: "", hoy: new Date().toISOString().slice(0, 10) },
  cuenta: null,
  ir: (ruta) => { location.hash = "#" + ruta; },
};

let navegacion = 0;

async function enrutar() {
  const ruta = location.hash.replace(/^#/, "") || "/mostrador";
  const contenedor = $("contenido");
  const numero = ++navegacion;
  for (const [patron, seccion, mostrar] of RUTAS) {
    const encaje = ruta.match(patron);
    if (!encaje) continue;
    for (const enlace of document.querySelectorAll(".lateral a")) {
      enlace.classList.toggle("activa", enlace.dataset.seccion === seccion);
    }
    poner(contenedor, h("div.vacio", null, "Cargando…"));
    try {
      const pantalla = h("div.pila");
      await mostrar(pantalla, ctx, encaje.groups || {});
      if (numero === navegacion) poner(contenedor, pantalla); // Ignora pantallas que llegan tarde.
    } catch (error) {
      if (numero === navegacion) poner(contenedor, cajaError(error, "No se ha podido cargar la pantalla"));
    }
    contenedor.focus({ preventScroll: true });
    return;
  }
  ctx.ir("/mostrador");
}

function mostrarAplicacion() {
  $("pantalla-entrar").hidden = true;
  $("aplicacion").hidden = false;
  $("cuenta-email").textContent = ctx.cuenta.nombre || ctx.cuenta.email;
  // Enlaces solo para un rol (p. ej. Personal, solo administradores).
  for (const enlace of document.querySelectorAll(".lateral [data-rol]")) {
    enlace.hidden = enlace.dataset.rol !== ctx.cuenta.rol;
  }
  $("fecha-hoy").textContent = `Hoy: ${fecha(ctx.biblioteca.hoy)}`;
  enrutar();
}

/** Aviso para un socio que entra por la puerta del personal: le lleva a su portal. */
function avisoZonaPersonal() {
  return h("div.mensaje.aviso", { role: "alert" }, h("strong", null, "Esta zona es del personal de la biblioteca"),
    "Tus préstamos, reservas y avisos están en ", h("a", { href: "/mi/" }, "tu portal de socio"), ".");
}

function mostrarEntrada(mensaje) {
  $("aplicacion").hidden = true;
  $("pantalla-entrar").hidden = false;
  poner($("entrar-error"), mensaje instanceof Node ? mensaje
    : mensaje ? cajaError({ message: mensaje }, "No se ha podido entrar") : null);
  $("formulario-entrar").email.focus();
}

class NoEsPersonal extends Error {}

async function entrarComoPersonal(email, contrasena) {
  const cuenta = await entrar(email, contrasena);
  if (!ROLES_PERSONAL.includes(cuenta.rol)) {
    sesion.borrar();
    throw new NoEsPersonal("Esta zona es del personal de la biblioteca.");
  }
  ctx.cuenta = await exigirContrasenaPropia(cuenta);
  return ctx.cuenta;
}

/**
 * Con una contraseña provisional (la dio un administrador) hay que cambiarla antes de seguir.
 * Si se cancela, se cierra la sesión.
 */
async function exigirContrasenaPropia(cuenta) {
  if (!cuenta.debe_cambiar_contrasena) return cuenta;
  const cambiada = await cambiarContrasena({
    titulo: "Pon tu propia contraseña",
    etiquetaActual: "Contraseña provisional",
    explicacion: "Has entrado con una contraseña provisional. Elige una que solo sepas tú para seguir.",
  });
  if (!cambiada) {
    sesion.borrar();
    throw new Error("Hay que cambiar la contraseña provisional para entrar.");
  }
  return api.get("/auth/yo");
}

/** Diálogo de sesión caducada: vuelve a entrar sin perder la pantalla. */
function pedirEntrarDeNuevo() {
  if (!ctx.cuenta) return Promise.resolve(false); // Aún no había sesión: no hay nada que recuperar.
  return new Promise((resolver) => {
    const error = h("div");
    const formulario = h("form", { method: "dialog" },
      h("h2", null, "La sesión ha caducado"),
      h("p.suave", null, "Vuelve a escribir tu contraseña para seguir donde estabas."),
      h("label", null, "Email", h("input", { name: "email", type: "email", value: ctx.cuenta?.email || "", required: true })),
      h("label", null, "Contraseña", h("input", { name: "contrasena", type: "password", required: true })),
      error,
      h("div.fila", null, h("button.primario", { type: "submit" }, "Entrar"),
        h("button", { type: "button", value: "salir", onclick: () => dialogo.close() }, "Salir")));
    const dialogo = h("dialog", null, formulario);
    let ok = false;
    formulario.addEventListener("submit", async (evento) => {
      evento.preventDefault();
      try {
        await entrarComoPersonal(formulario.email.value, formulario.contrasena.value);
        ok = true;
        dialogo.close();
      } catch (e) {
        poner(error, cajaError(e, "No se ha podido entrar"));
      }
    });
    dialogo.addEventListener("close", () => {
      dialogo.remove();
      if (!ok) mostrarEntrada();
      resolver(ok);
    });
    document.body.append(dialogo);
    dialogo.showModal();
    formulario.contrasena.focus();
  });
}

async function iniciar() {
  try {
    ctx.biblioteca = await api.get("/biblioteca");
  } catch {
    // Sin datos de cabecera se sigue con los valores por defecto.
  }
  document.title = `${ctx.biblioteca.nombre} · Personal`;
  $("nombre-biblioteca").textContent = ctx.biblioteca.nombre;
  $("municipio").textContent = ctx.biblioteca.municipio;
  $("entrar-titulo").textContent = ctx.biblioteca.nombre;

  alCaducarLaSesion(pedirEntrarDeNuevo);
  window.addEventListener("hashchange", () => { if (ctx.cuenta) enrutar(); });

  $("formulario-entrar").addEventListener("submit", async (evento) => {
    evento.preventDefault();
    const f = evento.currentTarget;
    const boton = f.querySelector("button");
    boton.disabled = true;
    try {
      await entrarComoPersonal(f.email.value, f.contrasena.value);
      f.reset();
      mostrarAplicacion();
    } catch (e) {
      mostrarEntrada(e instanceof NoEsPersonal ? avisoZonaPersonal() : e.message);
    } finally {
      boton.disabled = false;
    }
  });
  $("cambiar-contrasena").addEventListener("click", async () => {
    if (await cambiarContrasena()) avisar("Contraseña cambiada");
  });
  $("salir").addEventListener("click", () => {
    sesion.borrar();
    ctx.cuenta = null;
    history.replaceState(null, "", "#/mostrador"); // Quien entre después empieza en el mostrador.
    mostrarEntrada();
  });

  if (sesion.token) {
    try {
      const cuenta = await api.get("/auth/yo");
      if (ROLES_PERSONAL.includes(cuenta.rol)) {
        ctx.cuenta = await exigirContrasenaPropia(cuenta);
        mostrarAplicacion();
        return;
      }
    } catch {
      // Token caducado o no válido: se pide entrar.
    }
    sesion.borrar();
  }
  mostrarEntrada();
}

iniciar();
