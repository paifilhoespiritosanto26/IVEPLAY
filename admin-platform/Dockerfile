FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 IVEPLAY_DB=/data/iveplay.sqlite
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt gunicorn==23.0.0 && useradd --uid 10001 --create-home iveplay && mkdir /data && chown iveplay:iveplay /data
COPY --chown=iveplay:iveplay . .
USER iveplay
EXPOSE 8000
CMD ["sh","-c","python -c 'import server; server.init()' && exec gunicorn --bind 0.0.0.0:8000 --workers 2 --threads 2 --timeout 30 server:app"]
