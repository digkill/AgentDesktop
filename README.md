# Agent Web Wrapper

Web wrapper for `interpreter` with:
- Task management and run control
- Realtime run output over WebSocket
- Run reports
- Multi-tenant RBAC (`admin`, `operator`, `viewer`)
- Audit trail
- MySQL + Redis + Celery queue
- Auth with `httpOnly` access/refresh cookies

## Stack
- Backend: FastAPI, SQLAlchemy, Celery, Redis, MySQL
- Frontend: Next.js (App Router), React, TypeScript, Tailwind

## Security note
Your previously posted API key must be revoked and replaced.  
Use only `INTERPRETER_API_KEY` in `backend/.env`.

## Local setup
1. Create env files:
```bash
cp backend/.env.example backend/.env
cp frontend/.env.local.example frontend/.env.local
```

2. Ensure backend env points to Docker services:
```env
DATABASE_URL=mysql+pymysql://agent:agent@mysql:3306/agent_wrapper
REDIS_URL=redis://redis:6379/0
CELERY_BROKER_URL=redis://redis:6379/0
CELERY_RESULT_BACKEND=redis://redis:6379/1
INTERPRETER_API_KEY=<new-key>
ADMIN_PASSWORD=<strong-password>
JWT_SECRET=<long-random-secret>
```

3. Run:
```bash
docker compose up --build
```

4. Open:
- Web UI: `http://localhost:3000`
- API docs: `http://localhost:8000/docs`

## Auth flow
- `POST /api/auth/login` sets `httpOnly` cookies
- `POST /api/auth/refresh` rotates refresh token and renews access token
- `POST /api/auth/logout` revokes current refresh token and clears cookies

## Main API
- `GET /api/me`
- `GET/POST /api/users` (admin)
- `GET/POST /api/tasks` (create for admin/operator)
- `POST /api/tasks/{id}/start` (admin/operator)
- `GET /api/runs`
- `GET /api/runs/{id}`
- `POST /api/runs/{id}/stop` (admin/operator)
- `GET /api/audit` (admin)
- `WS /ws/runs/{id}`
