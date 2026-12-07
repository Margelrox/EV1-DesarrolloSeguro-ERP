# ERP Inventario — Desarrollo Seguro (EV1–EV4)

Sistema ERP de inventario en Django con RBAC por módulos (roles y permisos),
productos, bodegas, movimientos y auditoría a prueba de manipulación.
Incluye pipeline CI/CD con security gate bloqueante y despliegue en Render (EV4).

## Historial

- 26/10/26: se añadieron login, dashboard, apps `inventario` y `users`, con paquetes
  de Django para seguridad.
- EV1: modelado STRIDE, backlog Jira (épica DSE-33) y protección de rama `main`.
- EV2: análisis estático con SonarQube, controles ISO/IEC 27034 y pruebas de entrada.
- EV3: RBAC por módulos, preparación de cuentas y ampliaciones DSE-35/36/37.
- EV4: secretos sólo por entorno, security gate CI (tests + SAST Bandit), CD a
  Render y endpoints de API documentados.

## Ejecución local

Requisitos: Python 3.13 o superior (verificado con 3.15).

```bash
# 1. Entorno virtual
python -m venv .venv
.venv\Scripts\activate          # Windows (cmd/PowerShell)
# source .venv/bin/activate     # Linux/macOS

# 2. Dependencias
python -m pip install -r requirements.txt

# 3. Variables de entorno (ningún secreto en el repositorio)
copy .env.example .env          # Windows; en Linux/macOS: cp .env.example .env
python -c "import secrets; print(secrets.token_urlsafe(64))"
# Pega el valor impreso en .env (clave DJANGO_SECRET_KEY).
# Si vas a sembrar usuarios demo, define también SEED_PASSWORD en .env.

# 4. Migraciones y servidor
python manage.py migrate
python manage.py runserver
```

Abre http://127.0.0.1:8000/. La entrada dirige al login o al panel si ya hay sesión.

Si falta `DJANGO_SECRET_KEY`, el arranque falla de inmediato (fail-fast): los ajustes
no contienen valores de reserva (fallbacks) hardcodeados.

## Pruebas y análisis estático (SAST)

```bash
python manage.py test                                          # batería completa (49 pruebas)
python -m pip install bandit==1.9.4                            # sólo la primera vez
python -m bandit -r . -ll -x ./.venv,./staticfiles             # gate SAST (severidad >= MEDIUM)
```

El gate de Bandit es el mismo que ejecuta el workflow de CI; cualquier hallazgo
MEDIUM/HIGH bloquea la fusión a `main`.

## CI/CD (EV4)

- **Security gate** — `.github/workflows/ci-security-gate.yml`: corre en cada Pull
  Request hacia `main`. Ejecuta `manage.py check`, la batería de pruebas sobre una
  base de datos efímera y el análisis SAST con Bandit (umbral MEDIUM). La protección
  de rama exige este check en verde para poder fusionar.
- **CD a Render** — `.github/workflows/deploy-cloud.yml`: al hacer push a `main`,
  dispara el deploy hook de Render (URL guardada como secret `RENDER_DEPLOY_HOOK_URL`
  en GitHub; nunca se escribe en el repositorio).
- Documentación completa y procedimiento paso a paso:
  [docs/CICD_PIPELINE.md](docs/CICD_PIPELINE.md).

## Despliegue en la nube (Render)

1. Base de datos PostgreSQL gratuita (`erp-inventario-db`, región Oregon).
2. Web service gratuito: build `pip install -r requirements.txt`, arranque
   `gunicorn sitio.wsgi:application`, post-deploy `python manage.py migrate`.
3. Variables de entorno en el dashboard de Render (nombres, sin valores en el repo):
   `DJANGO_SECRET_KEY` (nueva, generada para el entorno), `DATABASE_URL` (internal
   database URL de Render), `DJANGO_DEBUG=False`, `DJANGO_ALLOWED_HOSTS` (dominio del
   servicio), `RENDER=true` (activa HTTPS forzado y HSTS).

El plan gratuito de Render duerme el servicio tras 15 minutos sin tráfico: la primera
petición posterior tarda ~1 minuto en responder (calienta la URL antes de una demo).

## Seguridad

- Cabeceras de seguridad (CSP, `X-Content-Type-Options`, Referrer-Policy,
  Permissions-Policy) desde `inventario/middleware.py`; el cabecero `Server` se
  fija a un valor neutro.
- Con `RENDER=true`: `SECURE_SSL_REDIRECT` y HSTS de 1 año (pre-carga de dominio).
- RBAC por módulo con revocación inmediata y auditoría inmutable (bloqueada ante
  UPDATE/DELETE) — detalle en los informes EV2/EV3.
- Cero secretos en el repositorio: configuración sólo por variables de entorno;
  `.env` está ignorado por git y `.env.example` es una plantilla sin valores reales.
