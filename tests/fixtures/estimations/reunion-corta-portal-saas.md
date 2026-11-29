## Estimación: Portal de administración SaaS B2B

### Desglose de tareas

| Tarea | Horas | Coste (EUR) |
|------|------:|-----------:|
| Análisis de requisitos y diseño técnico | 12 | 750 |
| Diseño de base de datos y auditoría de logs | 10 | 625 |
| Autenticación SSO (Google y Microsoft) | 18 | 1,125 |
| API REST: endpoints de clientes y planes | 20 | 1,250 |
| API REST: cambios de plan y validaciones | 16 | 1,000 |
| Control de acceso basado en roles (RBAC) | 12 | 750 |
| Sistema de auditoría y logs de acciones | 14 | 875 |
| Diseño de interfaz: lista de clientes y filtros | 16 | 1,000 |
| Componentes React: búsqueda, filtrado y paginación | 18 | 1,125 |
| Vista de detalle del cliente y métricas de uso | 16 | 1,000 |
| Formularios de cambio de plan | 10 | 625 |
| Panel de auditoría e historial de acciones | 12 | 750 |
| Integración con la base de datos PostgreSQL existente | 14 | 875 |
| Testing (unitarios, integración, E2E) | 22 | 1,375 |
| Revisión de código, QA y corrección de bugs | 14 | 875 |
| Documentación de API y deployment | 8 | 500 |

### Totales

- **Subtotal:** 232 h, 14.500 EUR
- **Contingencia (15%):** 34 h, 2.125 EUR
- **Total:** 266 h, 16.625 EUR
- **Tasa mixta:** 62,5 EUR/h
- Todos los precios excluyen IVA.

### Supuestos

- La base de datos PostgreSQL existente está documentada y accesible.
- Google y Microsoft proporcionan credenciales de OAuth 2.0 configuradas por el cliente.
- Los roles de usuario son dos: admin y solo lectura; sin jerarquías adicionales.
- Las métricas de uso (consumo, límites) ya están calculadas en la base de datos.
- El cliente proporciona la guía de marca y especificaciones de estilo.
- La arquitectura de autenticación usa tokens JWT almacenados en sesión.

### Fuera de alcance

- Integración con sistemas de facturación o contabilidad.
- Notificaciones por email personalizadas.
- Interfaz móvil nativa o aplicación de escritorio.
- Migración de datos históricos de auditoría.
- Soporte para más de dos roles de usuario.
- Integración con proveedores de identidad adicionales (SAML, OpenID).

### Riesgos

- La configuración de SSO con Google y Microsoft puede demorarse si las credenciales no están listas.
- El esquema PostgreSQL existente puede tener inconsistencias que requieran limpieza de datos.
- Los requisitos de auditoría pueden evolucionar (campos adicionales, retención de logs).
- El rendimiento con listas grandes de clientes puede requerir optimizaciones no previstas.
- La integración con la base de datos existente puede revelar dependencias ocultas.

### Equipo recomendado

- 1 Desarrollador Full-Stack Senior (lead) (1,0 FTE)
- 1 Desarrollador Frontend Mid-level (0,5 FTE)
- 1 Ingeniero de QA (0,5 FTE)

### Duración estimada

**6 semanas** con 2,0 FTE (266 h a 30 horas productivas por FTE por semana).
