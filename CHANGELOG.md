# Registro de cambios

Todos los cambios relevantes del proyecto se apuntan aquí. El formato sigue
[Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/) y las versiones siguen
[Versionado Semántico](https://semver.org/lang/es/).

## [Sin publicar]

## [1.0.0] - 2026-12-08

Primera versión estable.

### Añadido

- **Catálogo**: obras (libro, revista, audiovisual) separadas de sus ejemplares, secciones y plantas
  configurables, signatura propuesta, «Rellenar desde ISBN» (BNE y Open Library) e importación de
  MARCXML con simulación previa y perfiles por fuente.
- **Mostrador**: préstamos, devoluciones, renovaciones y multas con tope en el valor de reposición.
  Funciona sin conexión con el servidor: las operaciones se guardan en el navegador y se sincronizan
  al volver, con aviso de conflictos.
- **Lista de espera**: copia apartada por turno, plazo para aceptarla y recordatorios antes de perderlo.
- **Portal del socio** (`/mi/`, PWA): préstamos, reservas, historial, multas, avisos, actividades y
  plan de fidelidad.
- **Avisos** por email y web push con bandeja de salida idempotente, reintentos y plantillas editables.
- **Plan de fidelidad**: nivel por antigüedad y uso, temporadas trimestrales con retos y sellos.
- **Actividades**: aforo, lista de espera, asistencia, valoraciones y calendario `.ics`.
- **Quiosco** (`/quiosco/`): búsqueda pública con copia local del catálogo para seguir sin conexión.
- **Personal**: roles administrador y bibliotecario, contraseña provisional con cambio obligatorio.
- **Registro de auditoría** de cada petición que cambia datos, con plazo de conservación.
- **Protección de datos (RGPD/LOPDGDD)**: exportación de datos del socio, anonimización que conserva
  el histórico y plazos de conservación configurables.
- **Operación**: Docker Compose endurecido, HTTPS con Caddy, copias diarias con rotación y
  restauración simulada por defecto.

[Sin publicar]: https://github.com/angelkaifer/biblioteca-municipal/compare/v1.0.0...HEAD
[1.0.0]: https://github.com/angelkaifer/biblioteca-municipal/releases/tag/v1.0.0
