/**
 * Registro: quién cambió qué y cuándo (solo administradores).
 *
 * Cada alta, cambio, baja, cobro o ajuste hecho por la API queda apuntado con la persona, la
 * operación, el objeto, el resultado y la IP. Nunca lo enviado (podría llevar datos personales).
 * Se guarda los meses fijados en Privacidad.
 */

import { api } from "../../comun/api.js";
import { chapa, fechaHora, h, poner } from "../../comun/formato.js";
import { cajaError, campo, casilla, leerFormulario, paginador, tabla } from "../../comun/ui.js";

const VERBOS = { POST: "Hacer", PUT: "Poner", PATCH: "Cambiar", DELETE: "Borrar" };

/** La ruta sin el prefijo de la API: «/socios/{id_socio}/suspension». */
const operacion = (a) => h("span", null, h("span.suave", null, `${VERBOS[a.metodo] || a.metodo} `),
  h("span.mono", null, a.ruta.replace(/^\/api\/v1/, "")));

const resultado = (a) => (a.hecho ? chapa(`Hecho (${a.estado})`, "ok")
  : chapa(a.estado === 401 || a.estado === 403 ? `Sin permiso (${a.estado})` : `Rechazado (${a.estado})`, "aviso"));

let desde = 0;
let filtros = {};

export async function mostrar(contenedor, ctx) {
  const personal = await api.get("/personal");
  const lista = h("div");

  async function cargar() {
    try {
      const pagina = await api.get("/auditoria", { ...filtros, desde, limite: 50 });
      poner(lista,
        tabla(["Cuándo", "Quién", "Operación", "Objeto", "Resultado", "IP"], pagina.elementos, (a) => [
          fechaHora(a.instante),
          a.quien || (a.cuenta_id ? `Cuenta ${a.cuenta_id} (ya no existe)` : h("span.suave", null, "Sin sesión")),
          operacion(a),
          a.objeto ? h("span.mono", null, a.objeto) : "—",
          resultado(a),
          h("span.mono.suave", null, a.ip || "—"),
        ]),
        paginador(pagina, (nuevo) => { desde = nuevo; cargar(); }));
    } catch (error) {
      poner(lista, cajaError(error));
    }
  }

  const formulario = h("form.pila", {
    onsubmit: (evento) => {
      evento.preventDefault();
      const datos = leerFormulario(evento.currentTarget);
      filtros = {
        cuenta: datos.cuenta, ruta: datos.ruta, desde_dia: datos.desde_dia, hasta_dia: datos.hasta_dia,
        solo_hechos: datos.solo_hechos || undefined,
      };
      desde = 0;
      cargar();
    },
  },
  h("div.rejilla", null,
    campo("Persona", "cuenta", { opciones: [["", "Todas"], ...personal.map((p) => [p.id, p.nombre])], value: filtros.cuenta ?? "" }),
    campo("Operación contiene", "ruta", { value: filtros.ruta || "", placeholder: "Ej.: anonimizar, personal, prestamos" }),
    campo("Desde el día", "desde_dia", { type: "date", value: filtros.desde_dia || "" }),
    campo("Hasta el día", "hasta_dia", { type: "date", value: filtros.hasta_dia || "", max: ctx.biblioteca.hoy })),
  h("div.fila", null, casilla("Solo lo que se hizo (sin intentos rechazados)", "solo_hechos", Boolean(filtros.solo_hechos)),
    h("button.primario", { type: "submit" }, "Buscar")));

  poner(contenedor,
    h("h1", null, "Registro de cambios"),
    h("p.suave", null, "Quién hizo cada alta, cambio, baja, cobro o ajuste, y los intentos rechazados (por ejemplo, "
      + "contraseñas mal puestas). No guarda lo que se escribió, solo qué se tocó. Se conserva los meses fijados en Privacidad."),
    h("div.tarjeta.pila", null, formulario),
    h("div.tarjeta", null, lista));
  await cargar();
}
