/**
 * Service worker de Mi biblioteca: solo recibe las notificaciones push y abre la pantalla del aviso.
 *
 * No guarda nada en caché: el portal siempre muestra datos al día desde la API.
 * El contenido de cada notificación llega cifrado desde el servidor de la biblioteca:
 * {title, body, url}.
 */

self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (evento) => evento.waitUntil(self.clients.claim()));

self.addEventListener("push", (evento) => {
  let datos = {};
  try {
    datos = evento.data ? evento.data.json() : {};
  } catch {
    datos = { body: evento.data?.text() };
  }
  evento.waitUntil(self.registration.showNotification(datos.title || "Biblioteca", {
    body: datos.body || "",
    icon: "icono-192.png",
    badge: "icono-192.png",
    lang: "es",
    data: { url: datos.url || "/mi/" },
  }));
});

self.addEventListener("notificationclick", (evento) => {
  evento.notification.close();
  // Solo se abren direcciones de este mismo sitio.
  const destino = new URL(evento.notification.data?.url || "/mi/", self.location.origin);
  const url = destino.origin === self.location.origin ? destino.href : new URL("/mi/", self.location.origin).href;
  evento.waitUntil((async () => {
    const ventanas = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
    for (const ventana of ventanas) {
      if (ventana.url.startsWith(new URL("/mi/", self.location.origin).href)) {
        await ventana.focus();
        return ventana.navigate(url);
      }
    }
    return self.clients.openWindow(url);
  })());
});
