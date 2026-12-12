FROM python:3.12-slim
WORKDIR /app
# Send print() output straight to the logs instead of buffering it.
ENV PYTHONUNBUFFERED=1
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
# Shell form so ${PORT} expands: Render sets PORT, locally it falls back to 8000.
# "exec" makes uvicorn PID 1 so it receives the stop signal and shuts down cleanly.
CMD ["sh", "-c", "exec uvicorn main:app --host 0.0.0.0 --port ${PORT:-8000}"]
