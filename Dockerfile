FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 DATABASE_PATH=/data/service.sqlite3
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && pip check \
    && mkdir /data && chown 10001:10001 /data
COPY app.py storage.py telemetry.py wsgi.py ./
USER 10001:10001
EXPOSE 5000
HEALTHCHECK --interval=15s --timeout=4s --start-period=5s --retries=3 \
    CMD python -c "from urllib.request import urlopen; urlopen('http://127.0.0.1:5000/ready', timeout=2).close()"
CMD ["gunicorn", "--bind=0.0.0.0:5000", "--no-control-socket", "--workers=1", "--threads=4", "--access-logfile=-", "wsgi:app"]
