/**
 * Préstamos en curso (con renovar) e historial de todo lo que el socio se ha llevado.
 */

import { api } from "../../comun/api.js";
import { euros, fecha, h, poner } from "../../comun/formato.js";
import { elementoPrestamo, lista, plural, tarjeta } from "./comunes.js";

/** Préstamos del historial por página: se pagina en el navegador (la API los da todos). */
export const POR_PAGINA = 20;

export async function mostrarPrestamos(contenedor, ctx) {
  const prestamos = await api.get(`/socios/${ctx.socioId}/prestamos`, { activos: true });
  poner(contenedor, 
    h("h1", null, "Préstamos"),
    tarjeta(prestamos.length ? `Tienes ${plural(prestamos.length, "préstamo")}` : null,
      lista(prestamos, (p) => elementoPrestamo(p, ctx), "No tienes nada en préstamo ahora mismo.")),
    h("a.enlace-flecha", { href: "#/historial" }, "Ver historial →"));
}

function elementoHistorial(prestamo) {
  const cargo = prestamo.cargo && Number(prestamo.cargo) > 0;
  return h("div.elemento", null,
    h("span.titulo", null, prestamo.titulo),
    h("span.suave", null, `Del ${fecha(prestamo.fecha_salida)} al ${fecha(prestamo.fecha_devolucion)}`),
    cargo ? h("span.texto-mal", null, `Cargo al devolver: ${euros(prestamo.cargo)}`) : null);
}

export async function mostrarHistorial(contenedor, ctx) {
  const todos = await api.get(`/socios/${ctx.socioId}/prestamos`);
  const cerrados = todos.filter((p) => p.fecha_devolucion).reverse(); // Lo último devuelto, primero.
  const zona = h("div.pila");
  const pintar = (desde) => {
    const hasta = Math.min(desde + POR_PAGINA, cerrados.length);
    poner(zona,
      tarjeta(null, lista(cerrados.slice(desde, hasta), elementoHistorial, "Aún no has devuelto ningún préstamo.")),
      cerrados.length > POR_PAGINA ? h("div.fila.separada", null,
        h("button", { type: "button", disabled: desde === 0, onclick: () => pintar(desde - POR_PAGINA) }, "← Más recientes"),
        h("span.suave", null, `${desde + 1}–${hasta} de ${cerrados.length}`),
        h("button", { type: "button", disabled: hasta >= cerrados.length, onclick: () => pintar(hasta) }, "Más antiguos →")) : null);
  };
  pintar(0);
  poner(contenedor, 
    h("a.enlace-flecha", { href: "#/prestamos" }, "← Préstamos"),
    h("h1", null, "Historial"),
    h("p.suave", null, cerrados.length ? `Has devuelto ${plural(cerrados.length, "préstamo")}.` : ""),
    zona);
}
