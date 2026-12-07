/**
 * Service worker de la vista del personal: guarda la aplicación (HTML, módulos y estilos)
 * para poder abrirla sin conexión con el servidor y usar el mostrador sin conexión.
 *
 * - Primero la red: con servidor siempre se usa la versión al día y se refresca la copia.
 *   Solo si la red falla se sirve la copia guardada.
 * - Nunca guarda la API (/api/): ningún dato de socios ni préstamos queda en la caché.
 * - La página le pasa los ficheros que ya cargó ({guardar: [url, …]}) para tenerlos
 *   desde la primera visita.
 */

const CACHE = "biblioteca-personal-v1";

/** ¿Se puede guardar esta petición? Solo GET de este sitio y fuera de la API. */
function guardable(url, metodo = "GET") {
  const destino = new URL(url, self.location.origin);
  return metodo === "GET" && destino.origin === self.location.origin && !destino.pathname.startsWith("/api/");
}

self.addEventListener("install", () => self.skipWaiting());

self.addEventListener("activate", (evento) => evento.waitUntil((async () => {
  const nombres = await caches.keys();
  await Promise.all(nombres.filter((n) => n.startsWith("biblioteca-personal-") && n !== CACHE).map((n) => caches.delete(n)));
  await self.clients.claim();
})()));

self.addEventListener("message", (evento) => {
  const ficheros = (evento.data?.guardar || []).filter((url) => typeof url === "string" && guardable(url));
  evento.waitUntil((async () => {
    const cache = await caches.open(CACHE);
    // Uno a uno: si falla uno (p. ej. el servidor se cae a mitad) se guardan los demás.
    await Promise.all(ficheros.map((url) => cache.add(url).catch(() => undefined)));
  })());
});

self.addEventListener("fetch", (evento) => {
  const peticion = evento.request;
  if (!guardable(peticion.url, peticion.method)) return; // La API va siempre a la red.
  evento.respondWith((async () => {
    const cache = await caches.open(CACHE);
    try {
      const respuesta = await fetch(peticion);
      if (respuesta.ok) await cache.put(peticion, respuesta.clone());
      return respuesta;
    } catch (error) {
      const guardada = await cache.match(peticion, { ignoreSearch: true });
      if (guardada) return guardada;
      throw error;
    }
  })());
});
