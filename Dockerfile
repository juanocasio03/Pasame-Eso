# PasameEso web app
FROM python:3.12-slim

# Print logs right away; keep the database and uploads in /app/data
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DATA_DIR=/app/data

WORKDIR /app

# Install dependencies first so Docker can reuse this step when only the code changes
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy the app code (.dockerignore keeps out .env, the database, uploads and the venv)
COPY . .

# Run as a regular user instead of root
RUN useradd --create-home appuser \
    && mkdir -p /app/data \
    && chown -R appuser /app/data
USER appuser

EXPOSE 8000

# Create the tables if needed, then start the app with gunicorn
CMD ["sh", "-c", "python db.py && exec gunicorn --bind 0.0.0.0:8000 --workers 2 --access-logfile - app:app"]