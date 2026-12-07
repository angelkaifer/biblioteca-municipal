# Protección de datos (RGPD y LOPDGDD)

El programa ayuda a cumplir el Reglamento (UE) 2016/679 (RGPD) y la Ley Orgánica 3/2018 (LOPDGDD),
pero **cumplir es responsabilidad de quien trata los datos**: el ayuntamiento o la entidad titular de la
biblioteca. Antes de usarlo con socios reales, el responsable debe:

1. Nombrar o consultar a su **delegado de protección de datos (DPD)**: es obligatorio en las
   administraciones públicas (art. 37 RGPD, art. 34 LOPDGDD). Escribe su contacto en *Privacidad*.
2. Añadir este tratamiento a su **registro de actividades de tratamiento** (art. 30 RGPD; plantilla abajo).
3. Revisar el **texto informativo** (art. 13 RGPD) que ve el socio y entregarlo en la inscripción
   (*Privacidad → Imprimir hoja informativa*). El que trae el programa es un punto de partida, no un texto legal.
4. Fijar los **plazos de conservación** de acuerdo con su normativa de archivos y su DPD.
5. Proteger el servidor: HTTPS, copias de seguridad cifradas y acceso solo del personal (ver [despliegue.md](despliegue.md)).

## Qué hace el programa

| Derecho u obligación | Dónde |
|---|---|
| Información (art. 13 RGPD) | Texto editable en *Privacidad*; el socio lo ve en *Mi cuenta → Cómo tratamos tus datos* y se imprime para la inscripción. API pública `GET /api/v1/privacidad/informacion`. |
| Menores de 14 años (art. 7 LOPDGDD) | El alta exige los datos de su madre, padre o tutor legal. Si el tutor tiene email, los avisos del menor le llegan a él hasta que cumple 14. *Privacidad* lista los menores inscritos antes de exigirlo. |
| Acceso y portabilidad (arts. 15 y 20) | *Mi cuenta → Descargar mis datos* (el socio) o *Descargar sus datos* en la ficha (el personal): un JSON con ficha, tutor, cuenta (sin contraseña), préstamos, pagos, listas de espera, actividades y valoraciones, puntos, sellos, avisos y dispositivos. API `GET /api/v1/socios/{id}/datos`. |
| Rectificación (art. 16) | Ficha del socio → *Editar* (el personal); email y teléfono, también el socio desde el portal. |
| Supresión (art. 17) | Ficha → *Anonimizar…* (solo el personal, escribiendo el número de carnet). No se puede con préstamos sin devolver ni con deuda. Si el socio sigue activo, antes se le da de baja. |
| Limitación del plazo de conservación (art. 5.1.e) | Plazos en *Privacidad*, aplicados solos una vez al día por el proceso de avisos (también con los avisos en pausa). |
| Minimización (art. 5.1.c) | Los códigos de acceso se borran a los 30 días de caducar; el registro de avisos, a los meses fijados en *Mensajes*. |
| Seguridad del tratamiento (art. 32) | El mostrador sin conexión guarda en el navegador del puesto solo el código de la copia, el carnet o DNI/NIE escrito y quién lo apuntó, y lo borra al enviarlo. La aplicación guardada por el navegador (service worker) no incluye datos de la API. Los puestos del mostrador deben tener sesión de usuario propia en el sistema operativo. |

### Anonimizar no es borrar la fila

Al anonimizar se borran el nombre, los apellidos, el documento, la fecha de nacimiento, el contacto y el
tutor; la cuenta, los códigos de acceso, los dispositivos, los avisos, los puntos y los sellos; y el
comentario de sus valoraciones (las estrellas se quedan). El socio queda como «Socio anónimo nº 000042»
con su tramo de edad (Infantil, Adulto, Mayor). Sus préstamos y pagos se conservan **sin nombre**: así
cuadran la contabilidad y las estadísticas. Es irreversible.

### Plazos (valores de fábrica)

| Ajuste | Fábrica | Margen | Efecto |
|---|---|---|---|
| Meses tras la baja hasta anonimizar | 12 | 0–72 | Con 12, el 07/12/2026 se anonimiza a quien se dio de baja el 07/12/2025 o antes. Quien debe dinero espera (aparece en *Pendiente de anonimizar*). |
| Meses de historial ligado al socio | 36 | 12–240 o sin límite | Los préstamos devueltos antes se pasan a un «Lector anónimo» de su tramo de edad (la edad que tenía el día del préstamo): las estadísticas siguen igual pero ya no consta quién leyó qué. Nunca menos que los meses de uso del plan de fidelidad. |
| Años con el carnet caducado hasta la baja | sin baja | 1–20 | Baja automática de quien no renueva. Se avisa por email 30 días antes y solo se da de baja si los avisos llevan activos al menos 30 días. Luego corre el plazo para anonimizar. |
| Meses del registro de auditoría | 24 | 6–120 | Quién cambió qué (cuenta, operación, objeto, resultado e IP; nunca lo enviado). Con 24, el 07/12/2026 se borran los apuntes de antes del 07/12/2024. Es también un dato personal del personal y de los socios que usan el portal. |
| Copias de seguridad (en `.env`, no en *Privacidad*) | 7 días, 4 semanas, 6 meses | `BIBLIOTECA_COPIAS_*` | Una copia guarda la base tal como estaba: un socio anonimizado sigue identificado en las copias anteriores hasta que la rotación las borra (unos 6 meses con los valores de fábrica). Si se restaura una copia, vuelve a aplicarse el plazo en la siguiente pasada diaria; las anonimizaciones hechas a petición después de la copia hay que repetirlas a mano. |

La migración 0011 pone como día de baja de los socios que ya estaban de baja el de la propia migración:
el plazo para anonimizarlos empieza ese día.

## Plantilla para el registro de actividades de tratamiento

Adáptala con el DPD; los corchetes son lo que hay que rellenar.

- **Nombre del tratamiento**: Gestión de socios y préstamos de la biblioteca [nombre].
- **Responsable**: [Ayuntamiento de …], [CIF], [dirección]. **DPD**: [contacto].
- **Finalidad**: inscripción de socios, préstamos y reservas, cobro de cargos por retraso o daño, actividades
  culturales, plan de fidelidad y avisos al socio.
- **Base jurídica**: art. 6.1.e RGPD (misión de interés público: servicio público de biblioteca, [Ley de
  bibliotecas autonómica], art. 26 Ley 7/1985 de Bases de Régimen Local); art. 6.1.a para los avisos opcionales
  (recordatorios, notificaciones en el móvil).
- **Categorías de interesados**: socios y, si son menores de 14 años, su madre, padre o tutor legal.
- **Categorías de datos**: identificativos (nombre, DNI/NIE, fecha de nacimiento), contacto (email, teléfono,
  dirección), préstamos, reservas, pagos, inscripciones y valoraciones de actividades, puntos y sellos del plan
  de fidelidad. No se tratan categorías especiales (art. 9 RGPD).
- **Destinatarios**: ninguno, salvo obligación legal. Encargados del tratamiento: [proveedor del servidor o del
  correo, si lo hay, con su contrato del art. 28 RGPD].
- **Transferencias internacionales**: ninguna [revisar si el correo o las notificaciones push pasan por
  servidores fuera del EEE].
- **Plazos de supresión**: los configurados en *Privacidad* (anonimización a los [12] meses de la baja; historial
  de préstamos [36] meses); registro de avisos [12] meses; recibos de pago según la normativa contable y de archivos.
- **Medidas de seguridad**: las del Esquema Nacional de Seguridad que correspondan; acceso con usuario y contraseña
  (argon2) solo del personal; HTTPS; copias de seguridad; usuario de base de datos sin permisos de estructura;
  contenedores sin root.
