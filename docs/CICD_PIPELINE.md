# Pipeline CI/CD — Evaluación Sumativa 4

Documento de evidencia del pipeline de Integración y Despliegue Continuo con
security gate bloqueante (requisito de la Etapa 4). Describe la arquitectura,
cada etapa, la gestión de secretos y el procedimiento completo de un ciclo.

## Arquitectura

```
┌──────────────────────────┐        ┌───────────────────────────┐
│  Pull Request a `main`   │        │  Push a `main` (mergeado) │
└────────────┬─────────────┘        └─────────────┬─────────────┘
             ▼                                    ▼
┌──────────────────────────┐        ┌───────────────────────────┐
│ ci-security-gate.yml     │        │ deploy-cloud.yml          │
│  1. checkout + Python    │        │  1. checkout              │
│  2. dependencias         │        │  2. ping al deploy hook   │
│  3. check + tests        │        │     de Render (secret)    │
│     (BD efímera SQLite)  │        │  3. espera estado deploy  │
│  4. Bandit SAST >= MEDIUM│        │  4. URL pública del sitio │
│  5. artefacto de reporte │        └─────────────┬─────────────┘
└────────────┬─────────────┘                      ▼
             ▼                       ┌───────────────────────────┐
   check requerido en la             │  Render: Web service      │
   protección de rama `main`         │  (gunicorn + migrate      │
   (PR + 2 aprobaciones)             │   post-deploy + Postgres) │
                                     └───────────────────────────┘
```

## Workflow 1: `ci-security-gate.yml` (security gate)

Se dispara en cada Pull Request hacia `main` (`on: pull_request`). Etapas:

| # | Paso | Qué hace | Por qué |
|---|------|----------|---------|
| 1 | Checkout | Clona el código del PR | Base de todo análisis |
| 2 | Python 3.13 + caché pip | Runtime fijo y reproducible | Mismos artefactos en cada corrida (lección EV2: reproducibilidad de escaneos) |
| 3 | Dependencias | `requirements.txt` + `bandit==1.9.4` fijado | Herramientas versionadas, sin sorpresas |
| 4 | Check + tests | `manage.py check` y `manage.py test` sobre BD efímera | La BD de producción NUNCA se toca; SQLite en memoria del runner |
| 5 | SAST Bandit | `bandit -r . -ll` (umbral MEDIUM) | Gate bloqueante: MEDIUM/HIGH ⇒ exit 1 ⇒ PR bloqueado |
| 6 | Artefacto | Sube `bandit-report.txt` y `.json` | Evidencia descargable para el informe |

Detalle del gate (paso 5):

- `-ll` filtra a severidad MEDIUM y ALTA; LOW no bloquea pero queda en el
  reporte completo (paso 6) para trazabilidad.
- Las exclusiones justificadas usan `# nosec B608` en el código (dos casos en
  `inventario/test_functionalities.py`, donde el nombre de tabla proviene de
  `model._meta.db_table`, una constante de Django, y el id viaja parametrizado).
- La clave de Django que necesitan los tests se genera de forma efímera dentro
  del runner (`secrets.token_urlsafe`) y se borra al terminar: ningún secreto
  literal en el workflow ni en el repositorio.

### Protección de rama asociada

En GitHub (Settings → Branches → `main`):

- Pull request obligatorio, **required status check**: el job
  `Tests + SAST (Bandit)` del workflow `CI Security Gate`.
- 2 aprobaciones requeridas (política heredada de EV1) y force-push deshabilitado.
- Sin bypass para administradores: el gate aplica a todos.

Con esto, un PR con tests fallidos o con un hallazgo MEDIUM/HIGH de Bandit
**no puede fusionarse**: el botón de merge queda bloqueado hasta corregir.

## Workflow 2: `deploy-cloud.yml` (despliegue continuo)

Se dispara en `push` a `main` (solo código ya fusionado con gate verde).

1. Valida que el secret `RENDER_DEPLOY_HOOK_URL` esté configurado (si falta,
   falla con mensaje claro — nunca se inventa un valor).
2. Llama al deploy hook de Render (POST) y valida la respuesta HTTP: si no es
   2xx, el job falla con `::error::`. Render vuelve a construir y desplegar el
   web service (build `pip install -r requirements.txt && python manage.py collectstatic
   --noinput && python manage.py migrate`, arranque `gunicorn sitio.wsgi:application`;
   en el plan Free de Render no hay comando pre-deploy, por eso `migrate` —idempotente—
   viaja en el build command).
3. La verificación del resultado se hace en el dashboard de Render (estado del
   deploy y logs de build) y probando la URL pública del sitio.

El deploy hook nativo de Render queda **desactivado** en el dashboard: el único
disparador de despliegues es el pipeline (trazabilidad completa en Actions).

## Gestión de secretos

| Secreto | Dónde vive | Cómo llega al entorno |
|---------|------------|----------------------|
| `RENDER_DEPLOY_HOOK_URL` | GitHub Secrets del repo | `secrets.` en el workflow; nunca en el YAML |
| `DJANGO_SECRET_KEY` (prod) | Dashboard de Render (variables del web service) | Entorno del contenedor; generada nueva, distinta a cualquier clave del historial git |
| `DATABASE_URL` (prod) | Dashboard de Render (internal database URL) | Entorno del contenedor; la parses `settings.py` |
| `SEED_PASSWORD` (opcional) | Solo local, en `.env` (gitignored) | `seed.py` exige su presencia; sin valor por defecto |
| Clave para tests CI | Efímera, generada en el runner | `secrets.token_urlsafe(64)` dentro del job; se borra al terminar |

Política: **ningún valor real en el repositorio, en los workflows, en capturas
o en el informe**. `.env` está en `.gitignore`; `.env.example` es plantilla sin
secretos. Los secretos quemados en el historial público de git se tratan en la
sección de divulgación del informe EV4 (rotación obligatoria).

## Ciclo completo paso a paso (reproducible)

1. **Rama de trabajo**: `git checkout -b feature/DSE-XX-descripcion` (incluir la
   clave Jira real de la historia: los smart commits `DSE-XX #done` /
   `DSE-XX #comment ...` en los mensajes de commit hacen la transición
   verificable Git↔Jira).
2. **Cambios + pruebas locales**: `python manage.py test` y
   `python -m bandit -r . -ll -x ./.venv,./staticfiles` en verde.
3. **Push y PR**: `git push -u origin feature/...` y abrir Pull Request hacia
   `main` contra el repo `Margelrox/EV1-DesarrolloSeguro-ERP`.
4. **Observar el gate**: pestaña Checks del PR → `CI Security Gate` → job
   `Tests + SAST (Bandit)`. Evidencia: captura del check en verde (o del rojo
   si es una corrida de prueba de bloqueo).
5. **Fusión**: tras 2 aprobaciones y check verde, merge a `main`.
6. **Despliegue automático**: el merge dispara `deploy-cloud.yml`; Evidencia:
   corrida verde en Actions + logs de Render.
7. **Verificación en producción**: abrir la URL pública de Render (calentar la
   URL si el servicio estuvo dormido), verificar login y que las cabeceras de
   seguridad responden (herramienta de desarrollo del navegador → red).
8. **Jira**: confirmar que la historia transiciona vía smart commit.

## Caso de fallo demostrado (evidencia para el informe)

Para demostrar que el gate bloquea de verdad:

1. Crear una rama con un cambio que introduzca un hallazgo MEDIUM (p. ej.
   `subprocess.call(cmd, shell=True)` con comando variable, o una clave
   hardcodeada en `settings.py`).
2. Abrir PR: el job `Tests + SAST (Bandit)` falla en el paso de Bandit con
   `::error::` y el merge queda bloqueado (capture: PR checks en rojo +
   mensaje de Bandit).
3. Corregir el cambio (o justificar con `# nosec` documentado), nuevo push,
   gate verde, merge.

## Evidencias mínima para el informe

- [ ] Captura del workflow `CI Security Gate` en verde (PR real).
- [ ] Captura del gate en rojo por un hallazgo intencional (paso anterior).
- [ ] Artefacto `reporte-sast-bandit` descargado del run.
- [ ] Captura de `deploy-cloud.yml` tras el merge + logs de Render.
- [ ] URL pública funcionando (login + cabeceras de seguridad).
- [ ] Smart commit verificado en Jira (transición de la historia).
