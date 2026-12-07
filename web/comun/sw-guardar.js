/**
 * Pieza común de los service workers de la vista del personal y del quiosco: guarda la
 * aplicación (HTML, módulos y estilos) para poder abrirla sin conexión con el servidor.
 *
 * Se carga con importScripts() (script clásico, no módulo) y se llama una vez:
 * `guardarAplicacion("biblioteca-personal-v1")`.
 *
 * - Primero la red: con servidor siempre se usa la versión al día y se refresca la copia.
 *   Solo si la red falla se sirve la copia guardada.
 * - Nunca guarda la API (/api/): ningún dato de socios ni préstamos queda en la caché.
 * - La página le pasa los ficheros que ya cargó ({guardar: [url, …]}) para tenerlos
 *   desde la primera visita.
 */

/* exported guardarAplicacion */
function guardarAplicacion(cache) {
  const prefijo = cache.replace(/-v\d+$/, "-");

  /** ¿Se puede guardar esta petición? Solo GET de este sitio y fuera de la API. */
  function guardable(url, metodo = "GET") {
    const destino = new URL(url, self.location.origin);
    return metodo === "GET" && destino.origin === self.location.origin && !destino.pathname.startsWith("/api/");
  }

  self.addEventListener("install", () => self.skipWaiting());

  self.addEventListener("activate", (evento) => evento.waitUntil((async () => {
    const nombres = await caches.keys();
    await Promise.all(nombres.filter((n) => n.startsWith(prefijo) && n !== cache).map((n) => caches.delete(n)));
    await self.clients.claim();
  })()));

  self.addEventListener("message", (evento) => {
    const ficheros = (evento.data?.guardar || []).filter((url) => typeof url === "string" && guardable(url));
    evento.waitUntil((async () => {
      const abierta = await caches.open(cache);
      // Uno a uno: si falla uno (p. ej. el servidor se cae a mitad) se guardan los demás.
      await Promise.all(ficheros.map((url) => abierta.add(url).catch(() => undefined)));
    })());
  });

  self.addEventListener("fetch", (evento) => {
    const peticion = evento.request;
    if (!guardable(peticion.url, peticion.method)) return; // La API va siempre a la red.
    evento.respondWith((async () => {
      const abierta = await caches.open(cache);
      try {
        const respuesta = await fetch(peticion);
        if (respuesta.ok) await abierta.put(peticion, respuesta.clone());
        return respuesta;
      } catch (error) {
        const guardada = await abierta.match(peticion, { ignoreSearch: true });
        if (guardada) return guardada;
        throw error;
      }
    })());
  });
}
