FROM python:3.12-slim-bookworm
ARG ROLE
ENV ROLE=${ROLE} PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN case "$ROLE" in profile|datasets|analysis) ;; *) exit 1 ;; esac \
    && groupadd --gid 10001 app \
    && useradd --uid 10001 --gid app --no-create-home app \
    && install -d -o app -g app /state
WORKDIR /app
COPY requirements.txt .
RUN pip install --disable-pip-version-check --no-cache-dir -r requirements.txt
COPY *.py ./
COPY data/ ./data/
COPY web/ ./web/
COPY templates/ ./templates/
COPY deploy/migrate.py ./deploy/migrate.py
USER 10001:10001
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=3s --start-period=20s \
  CMD python -c "from urllib.request import urlopen; urlopen('http://127.0.0.1:8000/health',timeout=2).close()"
CMD ["gunicorn","--bind","0.0.0.0:8000","--workers","1","--threads","4","--timeout","90","app:app"]
