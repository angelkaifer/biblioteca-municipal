/**
 * Inicio: lo que el socio tiene que saber hoy, de lo más urgente a lo menos.
 *
 * Copias apartadas para recoger, préstamos (con renovar), deuda, su nivel en el plan de fidelidad
 * su ruta de la temporada y sus condiciones de préstamo.
 */

import { api } from "../../comun/api.js";
import { euros, fecha, h, poner } from "../../comun/formato.js";
import { elementoAviso, elementoPrestamo, lista, plural, tarjeta } from "./comunes.js";
import { tarjetaNivel } from "./nivel.js";
import { tarjetaRuta } from "./ruta.js";

/** Texto de los plazos: "libros 21 días, revistas 7 días y películas 3 días". */
function textoPlazos(plazos) {
  const nombres = { libro: "libros", revista: "revistas", audiovisual: "películas" };
  const partes = Object.entries(plazos).map(([tipo, dias]) => `${nombres[tipo] || tipo} ${plural(dias, "día")}`);
  return partes.length > 1 ? `${partes.slice(0, -1).join(", ")} y ${partes.at(-1)}` : partes.join("");
}

/** Tarjeta "Tus condiciones": de dónde salen y qué permiten. */
export function tarjetaCondiciones(condiciones) {
  return tarjeta("Tus condiciones",
    h("p", null, `Puedes tener ${plural(condiciones.limite_prestamos, "préstamo")} a la vez; ahora tienes `,
      h("strong", null, String(condiciones.prestamos_abiertos)), "."),
    h("p", null, `Plazos: ${textoPlazos(condiciones.plazos)}.`),
    h("p", null, condiciones.renovaciones
      ? `Puedes renovar cada préstamo ${condiciones.renovaciones === 1 ? "una vez" : `${condiciones.renovaciones} veces`} si nadie lo espera.`
      : "Tus préstamos no se pueden renovar."),
    h("p", null, `Cuando te toca una copia de la lista de espera, tienes ${plural(condiciones.dias_para_aceptar, "día")} `
      + `para aceptarla (contando ese día) y luego ${plural(condiciones.dias_para_recoger, "día")} más para recogerla. `
      + "El préstamo empieza el día que te la llevas."),
    h("p.suave", null, `Condiciones de ${condiciones.motivo}.`));
}

export async function mostrarInicio(contenedor, ctx) {
  const id = ctx.socioId;
  const [socio, prestamos, avisos, condiciones, nivel, temporada] = await Promise.all([
    api.get(`/socios/${id}`), api.get(`/socios/${id}/prestamos`, { activos: true }),
    api.get(`/socios/${id}/avisos`), api.get(`/socios/${id}/condiciones`), api.get(`/socios/${id}/fidelidad`),
    api.get(`/socios/${id}/temporada`),
  ]);
  const deuda = Number(socio.multas_pendientes);
  poner(contenedor, 
    h("h1.saludo", null, `Hola, ${socio.nombre}`),
    socio.estado === "SUSPENDIDO" ? h("div.mensaje.mal", { role: "alert" }, h("strong", null, "Carnet suspendido"),
      socio.suspendido_hasta ? `Hasta el ${fecha(socio.suspendido_hasta)} no puedes llevarte préstamos.` : "No puedes llevarte préstamos.") : null,
    avisos.length ? h("section.tarjeta.pila.destacado", null,
      h("h2", null, avisos.length === 1 ? "¡Tienes una copia esperándote!" : `¡Tienes ${avisos.length} copias esperándote!`),
      lista(avisos, (a) => elementoAviso(a, ctx), "")) : null,
    tarjeta("Tus préstamos", lista(prestamos, (p) => elementoPrestamo(p, ctx), "No tienes nada en préstamo ahora mismo."),
      h("a.enlace-flecha", { href: "#/historial" }, "Ver lo que has leído →")),
    deuda > 0 ? h("section.tarjeta.pila.destacado.mal", null,
      h("h2", null, "Tienes una multa pendiente"),
      h("span.cifra-grande.texto-mal", null, euros(deuda)),
      h("p", null, "Mientras la tengas no puedes llevarte préstamos nuevos ni renovar. Puedes pagarla en el mostrador."),
      h("a.enlace-flecha", { href: "#/multas" }, "Ver detalle y recibos →")) : null,
    tarjetaNivel(nivel),
    tarjetaRuta(temporada),
    tarjetaCondiciones(condiciones));
}
