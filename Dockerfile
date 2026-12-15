# Battleship AI - container image for cloud deployment.
# Builds a small Python image, installs the web dependencies, and serves the
# FastAPI app with uvicorn. The platform injects $PORT; we bind to it.

FROM python:3.12-slim

WORKDIR /app

# Install dependencies first (better layer caching)
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy the application (engine, api, web, benchmark, tests)
COPY . .

# Cloud platforms set $PORT; default to 8000 for local `docker run`.
ENV PORT=8000
EXPOSE 8000

# Use shell form so $PORT is expanded at runtime.
CMD uvicorn api.main:app --host 0.0.0.0 --port ${PORT}
