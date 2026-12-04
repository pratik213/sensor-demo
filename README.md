# Sensor Demo

A small sensor-data ingestion API: FastAPI + PostgreSQL, run with Docker Compose.

## Run
    docker compose up --build

Then open http://localhost:8000/docs

## Endpoints
- POST /readings            — store a reading {device_id, ts, moisture}
- GET  /readings/{device}   — latest readings for a device
