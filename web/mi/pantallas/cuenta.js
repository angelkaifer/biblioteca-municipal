/**
 * Mi cuenta: datos del carnet, contacto (email y teléfono), avisos, mis datos (descargarlos y cómo se
 * tratan), contraseña y salir.
 *
 * El nombre, el documento y la dirección se cambian en el mostrador, con el DNI delante. Borrar los
 * datos (anonimizar) también se pide en el mostrador: es irreversible y hay que identificarse.
 */

import { api } from "../../comun/api.js";
import { cambiarContrasena } from "../../comun/contrasena.js";
import { TIPOS_SOCIO, euros, fecha, h, poner } from "../../comun/formato.js";
import { bloqueInformacion, descargarDatos } from "../../comun/privacidad.js";
import { avisar, boton, campo, dialogoFormulario } from "../../comun/ui.js";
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

export async function mostrarCuenta(contenedor, ctx) {
  const id = ctx.socioId;
  const [socio, condiciones, info] = await Promise.all([
    api.get(`/socios/${id}`), api.get(`/socios/${id}/condiciones`), api.get("/privacidad/informacion"),
  ]);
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
    tarjeta("Mis datos",
      h("p", null, "Descarga en un fichero todo lo que la biblioteca guarda de ti: ficha, préstamos, pagos, reservas, "
        + "actividades, puntos y avisos."),
      h("div.acciones", null, boton("Descargar mis datos", () => descargarDatos(socio.id, socio.numero_carnet))),
      h("details", null, h("summary", null, "Cómo tratamos tus datos"), bloqueInformacion(info)),
      h("p.suave", null, "Para corregirlos o pedir que se borren, pásate por el mostrador con tu DNI.")),
    tarjeta("Seguridad",
      h("div.acciones", null,
        h("button", { type: "button", onclick: () => cambiarContrasena().then((r) => r && avisar("Contraseña cambiada")) },
          "Cambiar contraseña"),
        h("button.peligro", { type: "button", "data-salir": "" }, "Salir"))));
}
