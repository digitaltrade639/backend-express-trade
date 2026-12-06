FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
# Safe default for a deployed container (HTTPS only, DEBUG off). docker-compose overrides it with
# the dev settings for local work. Production on Hostinger does not use Docker (config.settings.prod).
ENV DJANGO_SETTINGS_MODULE=config.settings.staging
# OCR for image-only product PDFs (apps/catalog/pdf_text.py); indexing still works without them.
RUN apt-get update && apt-get install -y --no-install-recommends poppler-utils tesseract-ocr tesseract-ocr-eng \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
RUN chmod +x docker-entrypoint.sh deploy/bootstrap.sh
ENTRYPOINT ["./docker-entrypoint.sh"]
# One line per request (with its status) and every error go to the platform log. $PORT is set by
# Render; 8000 otherwise.
CMD ["sh", "-c", "exec gunicorn config.wsgi:application --bind 0.0.0.0:${PORT:-8000} --workers ${GUNICORN_WORKERS:-2} --threads ${GUNICORN_THREADS:-4} --timeout 60 --access-logfile - --error-logfile - --capture-output"]
