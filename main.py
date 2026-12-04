# Sensor demo API: receives sensor readings and stores them in PostgreSQL.
import os
import time
from datetime import datetime

import psycopg2
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

app = FastAPI(title="Sensor Demo API")

# Let the Vue dev server (a different origin) call this API from the browser.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)


def connect_with_retry(url, attempts=10):
    """The database container can take a few seconds to start, so retry."""
    for i in range(attempts):
        try:
            return psycopg2.connect(url)
        except psycopg2.OperationalError:
            print(f"Database not ready, retrying ({i + 1}/{attempts})...")
            time.sleep(2)
    raise RuntimeError("Could not connect to the database")


conn = connect_with_retry(os.environ["DATABASE_URL"])
conn.autocommit = True

# Create the table once. The primary key (device_id, ts) stops duplicate readings.
with conn.cursor() as c:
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
    with conn.cursor() as c:
        c.execute(
            "INSERT INTO readings (device_id, ts, moisture) VALUES (%s, %s, %s) "
            "ON CONFLICT DO NOTHING",
            (r.device_id, r.ts, r.moisture),
        )
    return {"status": "saved"}


@app.get("/readings/{device_id}")
def latest_readings(device_id: str, limit: int = 10):
    with conn.cursor() as c:
        c.execute(
            "SELECT ts, moisture FROM readings WHERE device_id = %s "
            "ORDER BY ts DESC LIMIT %s",
            (device_id, limit),
        )
        return [{"ts": ts, "moisture": m} for ts, m in c.fetchall()]
