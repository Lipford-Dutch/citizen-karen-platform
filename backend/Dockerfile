ARG PYTHON_BASE_IMAGE=python:3.14-alpine3.24@sha256:5862d971d1f0ae26b258cefa4e893556b1d3aba81bd2ff30888704ad378bab67
FROM ${PYTHON_BASE_IMAGE} AS build

RUN python -m venv /opt/venv
COPY requirements.txt /tmp/requirements.txt
RUN /opt/venv/bin/pip install --no-cache-dir -r /tmp/requirements.txt \
    && /opt/venv/bin/python -m pip uninstall -y setuptools wheel pip

FROM ${PYTHON_BASE_IMAGE} AS runtime

ARG VCS_REF
LABEL org.opencontainers.image.title="Citizen Karen API" \
      org.opencontainers.image.source="https://github.com/Lipford-Dutch/citizen-karen-platform" \
      org.opencontainers.image.revision="${VCS_REF}" \
      org.opencontainers.image.licenses="MIT"

ENV PATH="/opt/venv/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    CELERY_BEAT_SCHEDULE=/app/data/celerybeat-schedule

WORKDIR /app
RUN /usr/local/bin/python -m pip uninstall -y setuptools wheel pip \
    && rm -rf /usr/local/lib/python*/ensurepip \
    && addgroup -S -g 10001 appuser \
    && adduser -S -D -H -u 10001 -G appuser -s /sbin/nologin appuser \
    && install -d -m 0750 -o 10001 -g 10001 /app/data

COPY --from=build /opt/venv /opt/venv
COPY app ./app
COPY alembic ./alembic
COPY alembic.ini ./alembic.ini

USER 10001:10001
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
