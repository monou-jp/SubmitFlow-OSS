# SubmitFlow を手軽に試す／小規模運用するための Docker イメージ
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    SUBMITFLOW_DATA_DIR=/data \
    SUBMITFLOW_DEV_HOST=0.0.0.0 \
    SUBMITFLOW_DEV_PORT=8088

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt waitress

COPY submitflow ./submitflow
COPY index.py wsgi.py manage.py config.example.py ./

RUN useradd --create-home --uid 1000 submitflow \
    && mkdir -p /data && chown submitflow:submitflow /data
USER submitflow

VOLUME ["/data"]
EXPOSE 8088

# SECRET_KEY は環境変数 SUBMITFLOW_SECRET_KEY で必ず指定してください
CMD ["python", "manage.py", "runserver", "--server", "waitress"]
