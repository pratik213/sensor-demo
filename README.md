# Sensor Demo

**Live demo:** https://sensor-demo-web.onrender.com

A small IoT data pipeline: simulated soil-moisture sensors send readings to a FastAPI
API, which stores them in PostgreSQL, and a Vue dashboard charts them live.

- **Backend:** FastAPI + PostgreSQL (psycopg2 connection pool), run with Docker Compose
- **Simulator:** three fake farm sensors (`paddock-1`, `paddock-2`, `paddock-3`)
- **Front end:** Vue 3 + Vite + Chart.js (`frontend/`)

## Endpoints
- `POST /readings` — store a reading `{device_id, ts, moisture}` (idempotent)
- `GET /readings/{device_id}?limit=10` — latest readings for a device, newest first
- `GET /health` — checks the database (`SELECT 1`); returns `{"status": "ok"}` or 503
- `GET /` — simple liveness check

## Run locally
1. Create your local `.env` (git-ignored) and set `POSTGRES_PASSWORD` in it, then start
   the API and database and open http://localhost:8000/docs
   ```bash
   cp .env.example .env
   docker compose up --build
   ```
2. Start the simulator in a second terminal (needs `pip install requests` once):
   ```bash
   python3 simulator/sensor_sim.py
   ```
3. Start the dashboard in a third terminal, then open http://localhost:5173
   ```bash
   cd frontend
   npm install
   npm run dev
   ```
   Pick `paddock-1` and click **Get readings**. The chart refreshes every 10 seconds.

## Deployment

### Architecture
```
simulator -> FastAPI (/readings) -> PostgreSQL -> Vue dashboard (polls /readings/{id})
```
On Render's free tier there are no free background workers, so the simulator runs
**inside the API process** (`SIMULATOR_ENABLED=true`) and writes to the database
directly. Locally it stays a separate script that posts over HTTP.

### Environment variables

| Variable | Used by | Purpose | Default |
|---|---|---|---|
| `DATABASE_URL` | API | PostgreSQL connection string. `postgres://` is converted to `postgresql://`. | required |
| `CORS_ORIGINS` | API | Comma-separated list of front-end origins allowed to call the API. | `http://localhost:5173` |
| `PORT` | API | Port uvicorn listens on (Render sets this). | `8000` |
| `SIMULATOR_ENABLED` | API | `true` runs the sensor simulator inside the API process. | `false` |
| `VITE_API_URL` | Front end (build time) | Base URL of the API. | `http://localhost:8000` |

See [.env.example](.env.example). Never commit a real `.env`.

### Deploy on Render (Blueprint)
1. Push this repo to GitHub.
2. In Render: **New → Blueprint**, connect the repo, and select `render.yaml`.
3. Render creates a free PostgreSQL database, the API (Docker) and the static site.
4. After the first deploy, check the two service URLs in the dashboard. They must match
   `CORS_ORIGINS` and `VITE_API_URL` in `render.yaml`. If Render added a suffix to a
   name, fix the values and push again.
5. Open the static site URL, enter `paddock-1` and click **Get readings**.

Free-tier limits: web services sleep after ~15 minutes without traffic (the in-process
simulator pauses while asleep, and the first request wakes it), only one free database
is allowed per workspace, and free databases expire after 30 days.

## Engineering notes

**Stale connection after a database restart.** The first version opened one psycopg2
connection at startup and reused it for every request. When the database container
restarted, that connection died, and every later request failed with a 500 until the API
was restarted too.

**Fix: a connection pool.** Each request now borrows a connection from a
`SimpleConnectionPool` and always returns it. Before use, each connection is tested with
`SELECT 1`; a dead one is discarded and replaced, so the API recovers on its own once the
database is back. While the database is down, requests get a clean 503 instead of a 500.
Because `SimpleConnectionPool` is not thread-safe and FastAPI serves requests from a
thread pool, pool access is guarded by a lock, and a semaphore makes extra requests wait
for a free connection instead of failing.

**Idempotent inserts.** `(device_id, ts)` is the table's primary key and inserts use
`ON CONFLICT DO NOTHING`, so a sensor that retries and sends the same reading twice
stores it once.
