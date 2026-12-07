# Matriz de Seguridad por Componente del Software (EV4, Etapa 2)

Materia prima del informe: matriz exigida por la rúbrica (Nube, Servicios Web,
Aplicaciones Móviles, Motores de BD) más el análisis OWASP API Top 10 del
servicio web y la evaluación técnica para su consumo desde una futura aplicación
móvil de bodega (no se programa la app, se evalúan sus controles).

Módulo: **Inventario** (Equipo 3). Solución desplegada en Render (web service
Python/Django + PostgreSQL gratuito), API REST en `/api/` con DRF.

## 1. Matriz de Seguridad por Componente

### 1.1 Sistemas y conexiones de nube (criterio 3.1.1)

| Amenazas o riesgos identificados | Controles y solución técnica aplicada | Evidencia o verificación |
|---|---|---|
| Fuga de secretos de despliegue (código, workflows, capturas) | Secretos sólo por variables de entorno: `DJANGO_SECRET_KEY`, `DATABASE_URL` en el dashboard de Render; `RENDER_DEPLOY_HOOK_URL` en GitHub Secrets. `.env` en `.gitignore`; `.env.example` sin valores reales. Fail-fast: sin clave, la app no arranca (`ImproperlyConfigured`). | `sitio/settings.py` (sin literales), `.github/workflows/*.yml` (sólo `secrets.`), auditoría de historial git con rotación de clave quemada (ver informe, Etapa 1). |
| Acceso no autorizado al servidor / depuración expuesta | `DEBUG=False` por defecto en producción; `ALLOWED_HOSTS` explícito; ante errores Django responde 500 genérico (sin stack trace ni configuración). HTTPS forzado (`SECURE_SSL_REDIRECT`) y HSTS 1 año con pre-load cuando `RENDER=true`. Cabeceras de seguridad (CSP, nosniff, Referrer-Policy, Permissions-Policy) y `Server` neutralizado. | `sitio/settings.py`, `inventario/middleware.py`; verificación en vivo: cabeceras de la URL pública (captura del informe). |
| Fuga de trazas internas en CI | La clave usada por los tests se genera efímeramente dentro del runner (`secrets.token_urlsafe`) y se borra al terminar; ningún secreto literal en el workflow. | `.github/workflows/ci-security-gate.yml` (paso heredoc PYEOF). |
| Credenciales de BD en el repositorio | `DATABASE_URL` (internal database URL de Render) inyectada como variable de entorno del web service; nunca escrita en el repo. | Dashboard de Render (captura con valores ocultados) + `settings.py` (parsing de URL). |

### 1.2 Servicios web / API (criterio 3.1.2)

| Amenazas o riesgos identificados | Controles y solución técnica aplicada | Evidencia o verificación |
|---|---|---|
| Consumo no autorizado del endpoint (OWASP API2) | `IsAuthenticated` por defecto; autenticación por token estático (`Authorization: Token …`) emitido en `POST /api/auth/token/` o sesión de navegador. Throttling anti-fuerza-bruta: anónimo 60/h, autenticado 600/h. | `api/views.py`, `REST_FRAMEWORK` en settings; pruebas `ApiTokenTests` (401 anónimo, token válido/inválido). |
| Manipulación de parámetros / BOLA (OWASP API1/API5) | RBAC del módulo re-verificado en CADA petición con `get_user_access` (rol revocado surte efecto de inmediato); GET requiere `view_products`, POST de movimientos requiere `register_movements` (lector recibe 403). Filtros por ORM parametrizado (sin SQL crudo). | `users/permissions.py`, `api/tests.py` (403 lector al registrar, revocación). |
| Exposición excesiva de datos (OWASP API3) | Serializers con lista blanca: la API publica sólo `codigo, nombre, grupo, subgrupo, stock, nivel_optimo` — NO precio, descripción ni ficha técnica. | `api/serializers.py`; prueba `test_rol_lector_consulta_con_exposicion_minima` (`assertNotIn('precio')`). |
| Abuso de recursos (OWASP API4) | Paginación fija de 20 (el parámetro `page_size` del cliente se ignora); throttling global; validación de entrada con serializers (cantidad 1..2147483647, concepto ≤ 200). | `api/views.py` (`InventarioPagination`), prueba `test_tamano_de_pagina_no_ajustable_por_el_cliente`. |
| Flujos de negocio sensibles (OWASP API6) | El registro de movimientos reutiliza `inventario.services.register_movement`: transacción atómica con bloqueo de bodega, constraints de BD (stock ≥ 0, cantidad > 0) y auditoría inmutable (`AuditEntry`, UPDATE/DELETE bloqueados). | `inventario/services.py`, pruebas `ApiMovimientosTests` (201 + auditoría; salida insuficiente 400 sin mutar). |

### 1.3 Aplicaciones móviles — evaluación para consumo futuro (criterio 3.1.3)

La futura App Móvil de bodega consumirá esta API. Controles que debe cumplir
(evaluación técnica, sin programación — detalle en la sección 3):

| Amenaza en el dispositivo | Control requerido en la app móvil | Relación con el servidor |
|---|---|---|
| Robo de token/credencial almacenada | Almacenamiento en Keychain (iOS) / Keystore (Android); nunca en preferencias en claro; biometría para re-autenticar. | El token es revocable fila por fila; el servidor re-valida RBAC en cada llamada. |
| Intercepción en redes públicas (MITM) | TLS obligatorio (HTTPS con certificado válido; el servicio Render ya fuerza HTTPS + HSTS) y certificate pinning en la app. | La API sólo responde sobre HTTPS; sin endpoint en claro. |
| Autorización decidida en el cliente | La app NUNCA decide permisos: cada petición se autoriza en el servidor (`get_user_access`). | Un cliente comprometido sólo obtiene lo que su rol permite. |
| Inyección/parámetros manipulados | Validación de salida en la app y manejo de errores 4xx sin revelar internos. | El servidor valida entrada (serializers) y responde códigos estándar. |

### 1.4 Motores de base de datos (criterio 3.1.4)

| Amenazas o riesgos identificados | Controles y solución técnica aplicada | Evidencia o verificación |
|---|---|---|
| Credenciales expuestas del motor | Usuario y contraseña de PostgreSQL sólo en la `DATABASE_URL` de Render (internal URL, dentro de la red del proveedor); la contraseña se parsea con `unquote` en tiempo de carga, nunca se registra ni se imprime. | `settings.py` (zona DATABASES); `seed.py` sin contraseña por defecto (exige `SEED_PASSWORD`). |
| Acceso excesivo al motor | Usuario de aplicación dedicado (otorgado por Render al crear la BD), sin privilegios de administración del motor; Django opera sólo sobre las tablas de la app. | Dashboard de Render (usuario de la BD); sin superusario de BD en la app. |
| Inyección SQL | 100 % del acceso de datos vía ORM Django (consultas parametrizadas); las dos construcciones SQL dinámicas del repo son pruebas de auditoría con nombre de tabla de metadatos (`model._meta.db_table`) e id parametrizado, marcadas `# nosec B608` justificadas. | `bandit -r . -ll` en verde (gate del pipeline); `inventario/test_functionalities.py`. |
| Impacto en la BD de producción durante CI | El pipeline de PR usa una BD efímera SQLite en memoria del runner; nunca conecta a la BD de producción. En producción, las migraciones corren sólo en el post-deploy command de Render (`manage.py migrate`). | `.github/workflows/ci-security-gate.yml` (sin `DATABASE_URL` de producción), `docs/CICD_PIPELINE.md`. |
| Manipulación de datos de auditoría | `AuditEntry` con triggers/constraints que bloquean UPDATE y DELETE (heredado EV2/EV3); los movimientos se crean dentro de transacción atómica. | `inventario/test_functionalities.py` (pruebas de inmutabilidad). |

## 2. Análisis del servicio web según OWASP API Security Top 10 (2023)

| # | Riesgo | Estado en la API del módulo |
|---|---|---|
| API1 | Broken Object Level Authorization (BOLA) | **Mitigado por diseño:** no hay endpoints por identificador de objeto; los listados aplican RBAC de módulo. Regla para evolves futuras: todo endpoint por id debe re-verificar permiso de objeto. |
| API2 | Broken Authentication | **Mitigado:** token/sesión obligatorios, 401 para anónimo, throttling en el emisor de tokens. *Limitación honesta:* el token DRF es estático y sin expiración nativa — se mitigó con throttling, revocabilidad (fila en `authtoken_token`) y HTTPS forzado; para la app móvil se recomienda evolucionar a tokens de corta duración con rotación. |
| API3 | Broken Object Property Level Authorization | **Mitigado:** serializers con lista blanca; precio, descripción y ficha técnica no se publican. |
| API4 | Unrestricted Resource Consumption | **Mitigado:** paginación fija (tamaño no ajustable por cliente), throttling por IP/usuario, límites de cantidad/concepto en serializers. |
| API5 | Broken Function Level Authorization | **Mitigado:** separación GET (lectura, `view_products`) / POST (registro, `register_movements`) resuelta en el servidor; el rol lector recibe 403. |
| API6 | Unrestricted Access to Sensitive Business Flows | **Mitigado:** el registro de inventario pasa por servicio atómico con auditoría y constraints de BD; los flujos de stock no se pueden corromper por concurrencia (bloqueo de bodega). |
| API7 | Server-Side Request Forgery (SSRF) | **No aplicable:** la API no realiza solicitudes HTTP salientes. El campo `ficha_tecnica`/`fotografia` se almacena pero no se consume ni renderiza en la API. |
| API8 | Security Misconfiguration | **Mitigado:** `DEBUG=False`, `ALLOWED_HOSTS` explícito, cabeceras de seguridad, HSTS, 500 genérico sin trazas. |
| API9 | Improper Inventory Management | **Parcial (documentado):** la API actual es la única versión y está inventariada en el Readme; aún no hay prefijo de versión (`/api/v1/`) ni política de desuso — registrado como mejora para la evolución del proyecto. |
| API10 | Unsafe Consumption of APIs | **No aplicable en la API:** no consume APIs de terceros. El único consumo externo del sistema es el deploy hook de Render desde GitHub Actions (HTTPS, URL en secret). |

## 3. Evaluación técnica para el consumo desde la App Móvil de bodega

Basado en **OWASP Mobile Top 10 (edición 2024)**; no se programa la app, se
definen y justifican sus controles:

| Riesgo (Mobile Top 10 2024) | Aplicación al módulo Inventario | Control requerido en la futura app |
|---|---|---|
| M1 Improper Credential Usage | La app guardará el token de la API y posiblemente credenciales del bodeguero. | Token nunca en código ni en preferencias en claro: Keychain/Keystore con cifrado del dispositivo; sin hardcodeo de secretos en el binario. |
| M3 Insecure Authentication/Authorization | El riesgo clásico: que la app "decida" permisos en el cliente. | La autorización se aplica sólo en el servidor (`get_user_access` por petición); la app trata 401/403 como estados normales (refresh de token, cierre de sesión) y nunca confía en banderas locales. |
| M4 Insufficient Input/Output Validation | Datos de escaneo de código de barras/cámara y entrada manual del bodeguero. | Validar y saneer toda entrada antes de enviarla; la validación final es del servidor (serializers) — la app debe mostrar errores 400 sin romper el flujo. |
| M5 Insecure Communication | Redes públicas de bodega (WiFi compartida, datos móviles). | Sólo HTTPS (el servicio ya fuerza TLS + HSTS); considerar certificate pinning; bloquear tráfico en claro a nivel de red (ATS/NSC). |
| M7 Insufficient Binary Protections | Ingeniería inversa de la APK para extraer el token. | Ofuscación mínima + detección de root/tampering; el token sigue siendo revocable y de bajo valor (sólo lectura/registro de inventario con RBAC). |
| M9 Insecure Data Storage | Caché de listas de stock/movimientos en el dispositivo. | No cachear datos sensibles fuera del almacenamiento cifurado del sistema; limpiar caché al cerrar sesión. |
| M10 Insufficient Cryptography | Cripto de soporte (almacenamiento, pinning). | Algoritmos actuales (AES-256-GCM para datos en reposo local si se cifra algo), claves en hardware-backed storage. |

**Justificación de diseño que facilita la movilidad:** la API es stateless
(token por petición), ya expone errores 4xx estándar, tiene paginación y
throttling definidos, y el RBAC se re-evalúa por petición — una app móvil
puede degradar con seguridad (modo offline limitado a última lectura cacheada
en almacenamiento cifurado) sin ampliar privilegios.

## 4. Punteros de evidencia (para el informe)

- Pruebas de API: `api/tests.py` (13 pruebas; suite total 62 en verde).
- Gate SAST: `bandit -r . -ll` en verde + artefacto `reporte-sast-bandit` del run de Actions.
- Cabeceras de seguridad en la URL pública: captura de herramienta de red del navegador.
- Consumo externo documentado: ejemplos `curl` del Readme (con placeholders, sin tokens reales).
- Gestión de secretos: `.env.example`, workflows sin literales, variables del dashboard de Render.
