/**
 * Personal: cuentas de bibliotecarios y administradores (solo la ve un administrador).
 *
 * Nadie conoce la contraseña de otro: el alta, la reactivación y «Nueva contraseña» dan una
 * contraseña provisional que se enseña una vez y que la persona cambia al entrar.
 */

import { api } from "../../comun/api.js";
import { chapa, h, poner } from "../../comun/formato.js";
import { avisar, boton, campo, dialogoFormulario, tabla } from "../../comun/ui.js";

const ROLES = [["BIBLIOTECARIO", "Bibliotecario/a"], ["ADMINISTRADOR", "Administrador/a"]];
const textoRol = (rol) => Object.fromEntries(ROLES)[rol] || rol;

function camposPersona(persona = {}) {
  return [
    campo("Nombre", "nombre", { value: persona.nombre || "", required: true, maxlength: 200, autocomplete: "off" }),
    campo("Email de acceso", "email", { type: "email", value: persona.email || "", required: true, autocomplete: "off" }),
    campo("Rol", "rol", { opciones: ROLES, value: persona.rol || "BIBLIOTECARIO" }),
    h("p.suave.ayuda", null, "Administrador/a: además gestiona al personal. Bibliotecario/a: todo lo demás."),
  ];
}

/** Enseña una contraseña provisional una sola vez. */
function mostrarProvisional({ contrasena, cuenta }) {
  return dialogoFormulario(`Entrégale estos datos a ${cuenta.nombre}`,
    h("div.pila", null,
      h("dl.datos", null,
        h("dt", null, "Email"), h("dd.mono", null, cuenta.email),
        h("dt", null, "Contraseña provisional"), h("dd.mono.codigo-acceso", null, contrasena)),
      h("p.suave", null, "No se volverá a mostrar. Al entrar tendrá que cambiarla por una suya; "
        + "hasta entonces no puede hacer nada más.")),
    () => true, { textoBoton: "Hecho" });
}

function alta() {
  return dialogoFormulario("Dar de alta a una persona", h("div.pila", null, camposPersona()),
    (datos) => api.post("/personal", datos), { textoBoton: "Dar de alta" })
    .then((r) => r && mostrarProvisional(r).then(() => r));
}

function editar(persona) {
  return dialogoFormulario(`Editar a ${persona.nombre}`, h("div.pila", null, camposPersona(persona)),
    (datos) => api.patch(`/personal/${persona.id}`, datos));
}

export async function mostrar(contenedor, ctx) {
  const personal = await api.get("/personal");
  const recargar = () => mostrar(contenedor, ctx);
  const provisional = (ruta, texto) => boton(texto, async () => {
    await mostrarProvisional(await api.post(ruta));
    await recargar();
  }, "enlace");
  poner(contenedor,
    h("div.fila.separada", null, h("h1", null, "Personal"),
      h("button", { type: "button", onclick: () => alta().then((r) => r && recargar()) }, "+ Dar de alta")),
    h("p.suave", null, "Quién puede entrar en esta zona. Dar de baja impide entrar y cierra sus sesiones; "
      + "la cuenta se conserva y se puede reactivar. Nadie puede darse de baja ni cambiarse el rol a sí mismo."),
    h("div.tarjeta", null, tabla(["Nombre", "Email", "Rol", "Estado", ""], personal, (p) => {
      const propia = p.id === ctx.cuenta.id;
      return [
        h("span", null, p.nombre, propia ? h("span.suave", null, " (tú)") : null),
        h("span.mono", null, p.email),
        textoRol(p.rol),
        !p.activa ? chapa("De baja", "aviso")
          : p.debe_cambiar_contrasena ? chapa("Contraseña provisional", "aviso") : chapa("Activa", "ok"),
        h("div.fila", null,
          h("button.enlace", { type: "button", onclick: () => editar(p).then((r) => r && recargar()) }, "Editar"),
          propia ? null
            : p.activa ? [
              provisional(`/personal/${p.id}/contrasena-provisional`, "Nueva contraseña"),
              boton("Dar de baja", async () => {
                await api.post(`/personal/${p.id}/desactivar`);
                avisar(`${p.nombre} ya no puede entrar`);
                await recargar();
              }, "enlace"),
            ]
              : provisional(`/personal/${p.id}/reactivar`, "Reactivar")),
      ];
    })));
}
