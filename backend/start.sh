#!/bin/sh
# Production entry point (Render start command: `sh start.sh`).
set -e

# Apply pending migrations first. If they fail the new release never starts,
# and Render keeps serving the previous deploy.
alembic upgrade head

# Render sets PORT; default to 8000 for local runs.
PORT=${PORT:-8000}

# --forwarded-allow-ips: the service is only reachable through Render's proxy,
# so trust its X-Forwarded-For. Without it every request appears to come from
# the proxy and per-IP rate limits (e.g. 5 logins/minute) are shared by all users.
exec gunicorn -k uvicorn.workers.UvicornWorker app.main:app \
    --bind "0.0.0.0:$PORT" \
    --forwarded-allow-ips="*"
