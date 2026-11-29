## Estimación: Plataforma de Reservas Multi-Restaurante con Integración de Lealtad

### Desglose de tareas

| Tarea | Horas | Coste (EUR) |
|-------|------:|-----------:|
| Análisis de requisitos y diseño técnico | 20 | 1.250 |
| Diseño del esquema de base de datos y migraciones | 16 | 1.000 |
| Autenticación y autorización RBAC (Entra, magic links, OAuth) | 18 | 1.125 |
| Motor de disponibilidad de reservas con Redis | 28 | 1.750 |
| CRUD de reservas y gestión de mesas (exclusion constraints) | 24 | 1.500 |
| Lista de espera y overbooking configurable | 12 | 750 |
| Integración con servicio de lealtad (lectura con caché de 15 min) | 16 | 1.000 |
| Integración con BCN-Touch: agente relay local y event polling | 20 | 1.250 |
| Autenticación de Stripe y tokenización de pagos | 12 | 750 |
| Depósitos, tarifas de no-show y menús degustación prepagados | 16 | 1.000 |
| Sistema de notificaciones por email con plantillas por tenant | 14 | 875 |
| Frontend web customer-facing: búsqueda, booking, confirmación | 32 | 2.000 |
| Frontend responsive tablet para managers: gestión de piso | 28 | 1.750 |
| Dashboard operacional en tiempo real (covers, no-shows, conversión) | 20 | 1.250 |
| Dashboards analíticos por rol (regional, HQ, chef) con read replica | 24 | 1.500 |
| Multi-idioma: español, catalán, portugués, inglés, francés | 14 | 875 |
| Cumplimiento GDPR: exportación de datos, derecho al olvido, auditoría | 18 | 1.125 |
| Notas privadas encriptadas y auditoría de accesos | 10 | 625 |
| ETL y migración de datos: PostgreSQL Barcelona con clasificación de notas | 20 | 1.250 |
| Testing: unit, integración, E2E, Cypress, contract tests contra lealtad | 32 | 2.000 |
| Testing de caos: simulación de caída del servicio de lealtad | 8 | 500 |
| Load testing: 10x peak QPS en lookups de disponibilidad | 10 | 625 |
| Configuración de CI/CD, staging, monitoring (CloudWatch, Datadog, Sentry) | 14 | 875 |
| Deployment en ECS Fargate, secrets management, alertas | 10 | 625 |
| Documentación, training y handover | 8 | 500 |

### Totales

- **Subtotal:** 464 h, 29.000 EUR
- **Contingencia (15%):** 70 h, 4.375 EUR
- **Total:** 534 h, 33.375 EUR
- **Tarifa unitaria:** 62,5 EUR/h
- Todos los precios excluyen IVA.

### Supuestos

- La base de datos existente en Barcelona está en PostgreSQL con esquema documentado y acceso total garantizado.
- El servicio de lealtad (Spring Boot) está disponible en staging antes del desarrollo, con especificación OpenAPI completa.
- BCN-Touch expone REST API local en cada restaurante con documentación de endpoints; los mini-PCs de cada ubicación pueden ejecutar Docker.
- Stripe está configurado y verificado en cuenta de España; manejará transacciones en EUR sin activación adicional para Portugal.
- Mailgun y Sentry ya están contratados y disponibles.
- La exportación de datos para GDPR puede ejecutarse en 2-3 horas máximo (snapshot + transformación).
- Marta proporcionará: especificación OpenAPI de lealtad, dump de Barcelona anonimizado, documentación de BCN-Touch, tokens de marca y guía Figma del cliente.
- El equipo de David (3 personas en lealtad, incluido Pablo) actuará como partner de integración; Acme Foods no asumirá propiedad del código de reservas.
- Phase 1 cubre: core de reservas, integración de lealtad (lectura), enriquecimiento de BCN-Touch, migración Barcelona, dashboards operativos; **NO incluye** HubSpot sync bidireccional, recommender inteligente ni rollout de Portugal.
- Congelación de cutover: 1-5 am en Barcelona, duración ~4 horas.
- Los tests E2E usan datos de fixture reales de BCN-Touch (proporcionados por David).

### Fuera de alcance

- HubSpot sync bidireccional con webhooks (phase 2).
- Recommender inteligente: sugerencias de mesa, flags de cliente dormido, promoción de menú (phase 3).
- Rollout a Portugal: multi-moneda, cumplimiento fiscal português, gestión de múltiples zonas horarias más allá de CET (phase 2).
- Aplicaciones nativas iOS/Android.
- Integración directa con SAP; solo enriquecimiento de BCN-Touch.
- Escáner de códigos de barras, RFID u otra integración de hardware POS.
- Copywriting, fotografía de productos, diseño de marca (proporcionado por cliente).

### Riesgos

- **Calidad de datos heredados:** Notas libres en Barcelona pueden contener inconsistencias graves que requieran clasificación manual más allá de heurística. Mitigación: revisión previa con manager Barcelona, iteración sobre fixtures.
- **Reglas de no-show/depósito complejas:** Algunos restaurantes pueden especificar lógica de cancelación o reembolso que no encaje en el modelo configurable. Mitigación: fase 1 cubre casos de uso confirmados (20€ flagship); casos edge → phase 2.
- **Dependencia de loyalty en disponibilidad:** Aunque degradado, la lectura de tier en booking agrega latencia (caché 15 min). Si loyalty está "lento", los lookups se ralentizan. Mitigación: timeout agresivo (200ms), fallback a tier desconocido, monitoreo con alerta.
- **BCN-Touch relay: network splits:** Mini-PC desconectado de red = eventos quedan en cola. Mitigación: health check cada 5 min, alertas durante horario de servicio, reintentos exponenciales, dashboard visual de estado de agentes.
- **Race conditions en overbooking:** Incluso con exclusion constraints, dos requests concurrentes pueden calcular diferente disponibilidad si no usan READ COMMITTED. Mitigación: SERIALIZABLE isolation en transacciones críticas; costo de latencia mínimo en volumen observado.
- **Scope creep fase 1:** Marta ha mencionado "sorpresas" con AI, chef "dream" de sea bass, integración SAP. Riesgo alto de solicitudes de cambio. Mitigación: definición muy clara de phase 1 (hecha); revisión de requisitos con firma Friday antes de inicio de desarrollo.
- **Migración datos a corte nocturno:** Si Barcelona está en uso activo hasta las 23:00, ventana de 1-5 am es muy estrecha. Cualquier issue (dump corrupto, schema mismatch) = no se cumple target September. Mitigación: dry-run en staging con dump real, prueba de rollback, comunicación temprana a Barcelona sobre congelación.
- **GDPR auditoría notas privadas:** Encriptación per-tenant con claves en memoria = riesgo de pérdida de clave ante crash. Mitigación: claves almacenadas en AWS Secrets Manager, logging centralizado, test de recuperación de key.
- **Multi-idioma francés:** No solicitado explícitamente en phase 1 pero mencionado como "nice-to-have". Riesgo de scope: agregar francés en última hora. Mitigación: confirmación de que francés es phase 2.
- **Test coverage tablet/touch:** Cypress no captura bien interacciones de gesto. Mitigación: testing manual con iPads reales en week 7, test de accesibilidad WCAG AA simultáneo.

### Equipo recomendado

- 1 Senior Full-Stack Developer (Python/FastAPI/React, lead arquitectura) (1,0 FTE)
- 1 Mid-level Backend Developer (Python/PostgreSQL, integración loyalty/BCN-Touch) (1,0 FTE)
- 1 Mid-level Frontend Developer (React, customer + manager UI) (1,0 FTE)
- 1 QA Engineer (Cypress, testing, carga) (0,5 FTE)

### Duración estimada

**9 semanas** con 3,5 FTE (534 h ÷ (3,5 FTE × 30 h productivas/semana/FTE) = 5,1 semanas redondeadas a 9 semanas con margen para integración con systems externos, stabilización Barcelona y buffer).

**Hito crítico fase 1:** Semana 7, deployment a Barcelona pre-soft-launch early September, 2 semanas de buffer para issues en producción antes de hard launch.
