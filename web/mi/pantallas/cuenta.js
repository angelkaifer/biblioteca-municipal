/**
 * Mi cuenta: datos del carnet, contacto (email y teléfono), avisos, contraseña y salir.
 *
 * El nombre, el documento y la dirección se cambian en el mostrador, con el DNI delante.
 */

import { api, sesion } from "../../comun/api.js";
import { TIPOS_SOCIO, euros, fecha, h, poner } from "../../comun/formato.js";
import { avisar, campo, dialogoFormulario } from "../../comun/ui.js";
import { tarjeta } from "./comunes.js";
import { tarjetaAvisos } from "./avisos.js";
import { tarjetaCondiciones } from "./inicio.js";

function cambiarContacto(socio) {
  const c = socio.contacto;
  return dialogoFormulario("Cambiar contacto",
    h("div.pila", null,
      campo("Email de contacto", "email", { type: "email", value: c.email, required: true, autocomplete: "email" }),
      campo("Teléfono (9 cifras)", "telefono", { value: c.telefono || "", inputmode: "tel", autocomplete: "tel", maxlength: 20 }),
      h("p.suave", null, "Es donde te avisamos. Para entrar en el portal sigues usando tu email de acceso.")),
    (datos) => api.patch(`/socios/${socio.id}/contacto`, { email: datos.email, telefono: datos.telefono || null }));
}

function cambiarContrasena() {
  return dialogoFormulario("Cambiar contraseña",
    h("div.pila", null,
      campo("Contraseña actual", "actual", { type: "password", required: true, autocomplete: "current-password" }),
      campo("Contraseña nueva (mínimo 10 caracteres)", "nueva",
        { type: "password", required: true, minlength: 10, maxlength: 128, autocomplete: "new-password" }),
      campo("Repite la nueva", "repetida",
        { type: "password", required: true, minlength: 10, maxlength: 128, autocomplete: "new-password" }),
      h("p.suave", null, "Se cerrará la sesión en tus otros dispositivos.")),
    async (datos) => {
      if (datos.nueva !== datos.repetida) throw new Error("Las dos contraseñas nuevas no coinciden.");
      // La API cierra todas las sesiones y devuelve una nueva para seguir aquí.
      const token = await api.post("/auth/contrasena", { actual: datos.actual, nueva: datos.nueva });
      sesion.guardar(token.access_token);
    }, { textoBoton: "Cambiar" });
}

export async function mostrarCuenta(contenedor, ctx) {
  const id = ctx.socioId;
  const [socio, condiciones] = await Promise.all([api.get(`/socios/${id}`), api.get(`/socios/${id}/condiciones`)]);
  const avisos = await tarjetaAvisos(socio, ctx);
  const c = socio.contacto;
  const deuda = Number(socio.multas_pendientes);
  poner(contenedor,
    h("h1", null, "Mi cuenta"),
    tarjeta(`${socio.nombre} ${socio.apellidos}`,
      h("dl.datos", null,
        h("dt", null, "Carnet"), h("dd.mono", null, socio.numero_carnet),
        h("dt", null, "Tipo"), h("dd", null, TIPOS_SOCIO[socio.tipo] || socio.tipo),
        h("dt", null, "Caduca"), h("dd", null, fecha(socio.caducidad_carnet)),
        h("dt", null, "Email de acceso"), h("dd", null, ctx.cuenta.email))),
    tarjeta("Contacto",
      h("dl.datos", null,
        h("dt", null, "Email"), h("dd", null, c.email),
        h("dt", null, "Teléfono"), h("dd", null, c.telefono || "—")),
      h("div.acciones", null, h("button", {
        type: "button",
        onclick: () => cambiarContacto(socio).then((r) => { if (r) { avisar("Contacto actualizado"); ctx.recargar(); } }),
      }, "Cambiar email o teléfono")),
      h("p.suave", null, "Para cambiar tu nombre o tu dirección, pásate por el mostrador.")),
    avisos,
    tarjeta("Multas y recibos",
      h("p", { clase: deuda > 0 ? "texto-mal" : "texto-ok" }, deuda > 0 ? `Debes ${euros(deuda)}` : "No debes nada."),
      h("a.enlace-flecha", { href: "#/multas" }, "Ver multas y recibos →")),
    tarjetaCondiciones(condiciones),
    tarjeta("Seguridad",
      h("div.acciones", null,
        h("button", { type: "button", onclick: () => cambiarContrasena().then((r) => r && avisar("Contraseña cambiada")) },
          "Cambiar contraseña"),
        h("button.peligro", { type: "button", "data-salir": "" }, "Salir"))));
}
