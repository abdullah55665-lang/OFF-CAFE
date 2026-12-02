# سلمى — SALMA

منصة بيع ورقابة مالية وتقفيل يومي للمطاعم الثلاثة: أوف كافيه، ركن المزاج، ليت نايت.

Restaurant POS, financial control and daily closing for three restaurants. Arabic-first, works on iPhone, Android, Sunmi and desktop.

## الملفات المهمة

- `SALMA_MASTER_PROMPT_v3.md`: التلقين الشامل، وهو مرجع المتطلبات.
- `docs/DEPLOY_AR.md`: خطوات التنزيل على الـ VPS.
- `docs/OWNER_GUIDE_AR.md`: دليل المالك.
- `STATUS.md`: ما تم بناؤه واختباره، وما لم يتم بعد.
- `DECISIONS.md`, `ASSUMPTIONS.md`, `docs/TRACEABILITY.md`: القرارات الهندسية، والافتراضات المطلوب تأكيدها، وربط كل متطلب بالكود والاختبار.

## Structure

```
backend/    FastAPI + SQLAlchemy + PostgreSQL (app/, tests/)
frontend/   React + TypeScript PWA (src/, e2e/walkthrough.cjs)
deploy/     Dockerfile, docker-compose.yml, Caddyfile, backup/restore scripts, .env.example
tools/      print_bridge.py (kitchen printer bridge for the restaurant LAN)
docs/       deployment and owner guides (Arabic), traceability
```

## Run locally (development)

```bash
# database
createdb salma_dev   # role salma/salma, see backend/app/config.py

# backend
cd backend && python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
export SALMA_DATABASE_URL=postgresql+psycopg://salma:salma@localhost:5432/salma_dev SALMA_REQUIRE_OWNER_MFA=false
.venv/bin/python -m app.cli init-db
.venv/bin/python -m app.cli bootstrap --name "Owner" --username owner --password 'owner-pass-123' --pin 4321
.venv/bin/python -m app.cli seed-demo          # demo staff (PIN 1234), menu, terminals, demo devices
.venv/bin/uvicorn app.main:app --port 8000

# frontend (dev server proxies /api to :8000; or `npx vite build` and the backend serves frontend/dist)
cd frontend && npm install && npm run dev
```

## Tests

```bash
# backend: 47 tests against a real PostgreSQL test database (salma_test)
cd backend && .venv/bin/python -m pytest -q

# browser walkthrough (server running with seed-demo data)
cd frontend && OUT=./shots node e2e/walkthrough.cjs
```

## Deploy

See `docs/DEPLOY_AR.md`. In short:

```bash
cd deploy && cp .env.example .env    # fill in the values
docker compose up -d --build
docker compose exec app python -m app.cli bootstrap ...
```
