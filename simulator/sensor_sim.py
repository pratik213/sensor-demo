# Fake farm sensors: every 5 seconds each sensor posts a soil moisture reading to the API.
#
# Run it directly (python3 simulator/sensor_sim.py) and it posts over HTTP, as before.
# The API can also import DEVICES / INTERVAL_SECONDS / next_value to run the same
# simulation in-process (SIMULATOR_ENABLED=true), so importing must not start the loop.
import random
import time
from datetime import datetime, timezone

API_URL = "http://localhost:8000/readings"
DEVICES = ["paddock-1", "paddock-2", "paddock-3"]
INTERVAL_SECONDS = 5
MIN_MOISTURE, MAX_MOISTURE = 10.0, 45.0


def initial_moisture():
    """Each sensor starts at a random value, then drifts a little each tick."""
    return {d: random.uniform(20, 35) for d in DEVICES}


def next_value(current):
    """Nudge the value by up to +/-1.5 and keep it inside the 10-45 range."""
    value = current + random.uniform(-1.5, 1.5)
    return max(MIN_MOISTURE, min(MAX_MOISTURE, value))


def main():
    import requests  # only the standalone script needs it, not the API image

    moisture = initial_moisture()
    while True:
        for device in DEVICES:
            moisture[device] = next_value(moisture[device])
            reading = {
                "device_id": device,
                "ts": datetime.now(timezone.utc).isoformat(),
                "moisture": round(moisture[device], 1),
            }
            try:
                requests.post(API_URL, json=reading, timeout=5).raise_for_status()
                print(f"sent {reading}")
            except requests.RequestException as e:
                print(f"FAILED to send {device}: {e}")
        time.sleep(INTERVAL_SECONDS)


if __name__ == "__main__":
    main()
