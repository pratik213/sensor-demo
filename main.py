# Sensor demo API: receives sensor readings and stores them in PostgreSQL.
import asyncio
import os
import threading
import time
from contextlib import asynccontextmanager, contextmanager
from datetime import datetime, timezone

import psycopg2
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from psycopg2.pool import SimpleConnectionPool
from pydantic import BaseModel

from simulator.sensor_sim import DEVICES, INTERVAL_SECONDS, initial_moisture, next_value


def database_url():
    """Render hands out postgres:// URLs; psycopg2 is happiest with postgresql://."""
    url = os.environ["DATABASE_URL"]
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    return url


def cors_origins():
    """Comma-separated list from CORS_ORIGINS; defaults to the local Vite dev server."""
    raw = os.environ.get("CORS_ORIGINS", "http://localhost:5173")
    return [o.strip() for o in raw.split(",") if o.strip()]


@asynccontextmanager
async def lifespan(app):
    # Free hosting has no background workers, so the simulator can run inside this
    # process. Off by default: locally the simulator is a separate script.
    task = None
    if os.environ.get("SIMULATOR_ENABLED", "false").lower() == "true":
        task = asyncio.create_task(run_simulator())
    yield
    if task:
        task.cancel()


app = FastAPI(title="Sensor Demo API", lifespan=lifespan)

# Let the front end (a different origin) call this API from the browser.
app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins(),
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)


POOL_SIZE = 5


def create_pool_with_retry(url, attempts=10):
    """The database can take a few seconds to start, so retry."""
    for i in range(attempts):
        try:
            return SimpleConnectionPool(1, POOL_SIZE, url)
        except psycopg2.OperationalError:
            print(f"Database not ready, retrying ({i + 1}/{attempts})...")
            time.sleep(3)
    raise RuntimeError("Could not connect to the database")


pool = create_pool_with_retry(database_url())

# SimpleConnectionPool is not thread-safe, but FastAPI runs these endpoints in a thread
# pool. The lock protects the pool itself; the semaphore makes extra requests wait for a
# free connection instead of failing when all POOL_SIZE are in use.
pool_lock = threading.Lock()
pool_slots = threading.BoundedSemaphore(POOL_SIZE)


def _checkout():
    """Get a working connection. Connections left over from a database restart are
    dead, so test each one and throw away any that fail (the pool then opens a new one)."""
    for _ in range(POOL_SIZE + 1):
        try:
            with pool_lock:
                conn = pool.getconn()
        except psycopg2.Error:  # the pool could not open a new connection: DB is down
            raise HTTPException(status_code=503, detail="Database unavailable")
        try:
            conn.autocommit = True
            with conn.cursor() as c:
                c.execute("SELECT 1")
            return conn
        except psycopg2.Error:
            with pool_lock:
                pool.putconn(conn, close=True)
    raise HTTPException(status_code=503, detail="Database unavailable")


@contextmanager
def get_conn():
    """Borrow a connection for one request and always give it back."""
    with pool_slots:
        conn = _checkout()
        broken = False
        try:
            yield conn
        except (psycopg2.OperationalError, psycopg2.InterfaceError):
            broken = True  # the connection died mid-request: do not reuse it
            raise HTTPException(status_code=503, detail="Database unavailable")
        finally:
            with pool_lock:
                pool.putconn(conn, close=broken or bool(conn.closed))


# Create the table once. The primary key (device_id, ts) stops duplicate readings.
with get_conn() as conn, conn.cursor() as c:
    c.execute("""
        CREATE TABLE IF NOT EXISTS readings (
            device_id TEXT NOT NULL,
            ts        TIMESTAMPTZ NOT NULL,
            moisture  REAL NOT NULL,
            PRIMARY KEY (device_id, ts)
        )
    """)


class Reading(BaseModel):
    device_id: str
    ts: datetime
    moisture: float


@app.get("/")
def root():
    return {"status": "ok"}


@app.get("/health")
def health():
    # Really checks the database (get_conn runs SELECT 1; 503 if the DB is down).
    with get_conn() as conn, conn.cursor() as c:
        c.execute("SELECT 1")
        c.fetchone()
    return {"status": "ok"}


def save_reading(device_id, ts, moisture):
    # ON CONFLICT DO NOTHING makes this idempotent: the same reading sent twice is stored once.
    with get_conn() as conn, conn.cursor() as c:
        c.execute(
            "INSERT INTO readings (device_id, ts, moisture) VALUES (%s, %s, %s) "
            "ON CONFLICT DO NOTHING",
            (device_id, ts, moisture),
        )


@app.post("/readings")
def add_reading(r: Reading):
    save_reading(r.device_id, r.ts, r.moisture)
    return {"status": "saved"}


async def run_simulator():
    """Same simulation as simulator/sensor_sim.py, but writing straight to the database
    instead of calling our own HTTP endpoint. Never lets one failed tick stop the loop."""
    moisture = initial_moisture()
    while True:
        for device in DEVICES:
            moisture[device] = next_value(moisture[device])
            ts = datetime.now(timezone.utc)
            value = round(moisture[device], 1)
            try:
                # psycopg2 blocks, so run it in a thread to keep the event loop free.
                await asyncio.to_thread(save_reading, device, ts, value)
                print(f"simulated {device} {ts.isoformat()} {value}")
            except Exception as e:
                print(f"simulator: could not save {device}: {e}")
        await asyncio.sleep(INTERVAL_SECONDS)


@app.get("/readings/{device_id}")
def latest_readings(device_id: str, limit: int = 10):
    with get_conn() as conn, conn.cursor() as c:
        c.execute(
            "SELECT ts, moisture FROM readings WHERE device_id = %s "
            "ORDER BY ts DESC LIMIT %s",
            (device_id, limit),
        )
        return [{"ts": ts, "moisture": m} for ts, m in c.fetchall()]
