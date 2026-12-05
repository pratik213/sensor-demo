# Sensor demo API: receives sensor readings and stores them in PostgreSQL.
import os
import threading
import time
from contextlib import contextmanager
from datetime import datetime

import psycopg2
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from psycopg2.pool import SimpleConnectionPool
from pydantic import BaseModel

app = FastAPI(title="Sensor Demo API")

# Let the Vue dev server (a different origin) call this API from the browser.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)


POOL_SIZE = 5


def create_pool_with_retry(url, attempts=10):
    """The database container can take a few seconds to start, so retry."""
    for i in range(attempts):
        try:
            return SimpleConnectionPool(1, POOL_SIZE, url)
        except psycopg2.OperationalError:
            print(f"Database not ready, retrying ({i + 1}/{attempts})...")
            time.sleep(2)
    raise RuntimeError("Could not connect to the database")


pool = create_pool_with_retry(os.environ["DATABASE_URL"])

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
def health():
    return {"status": "ok"}


@app.post("/readings")
def add_reading(r: Reading):
    # ON CONFLICT DO NOTHING makes this idempotent: the same reading sent twice is stored once.
    with get_conn() as conn, conn.cursor() as c:
        c.execute(
            "INSERT INTO readings (device_id, ts, moisture) VALUES (%s, %s, %s) "
            "ON CONFLICT DO NOTHING",
            (r.device_id, r.ts, r.moisture),
        )
    return {"status": "saved"}


@app.get("/readings/{device_id}")
def latest_readings(device_id: str, limit: int = 10):
    with get_conn() as conn, conn.cursor() as c:
        c.execute(
            "SELECT ts, moisture FROM readings WHERE device_id = %s "
            "ORDER BY ts DESC LIMIT %s",
            (device_id, limit),
        )
        return [{"ts": ts, "moisture": m} for ts, m in c.fetchall()]
