FROM python:3.13-slim

COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/

WORKDIR /app

COPY requirements.txt ./requirements.txt
RUN uv pip install --system --no-cache -r requirements.txt \
    && uv pip install --system --no-cache django-bolt msgspec django-redis httpx pyjwt

COPY backend/ /app/backend/

USER root
RUN apt-get update \
    && apt-get install -y --no-install-recommends docker-cli gosu ffmpeg \
    && rm -rf /var/lib/apt/lists/* \
    && test -x /usr/bin/docker

RUN useradd --create-home appuser \
    && mkdir -p /app/uploads \
    && chown -R appuser:appuser /app/uploads

COPY backend/docker-entrypoint.sh /entrypoint.sh
RUN sed -i 's/\r$//' /entrypoint.sh && chmod +x /entrypoint.sh

WORKDIR /app/backend

EXPOSE 5050

ENTRYPOINT ["/entrypoint.sh"]
CMD ["python", "manage.py", "runbolt", "--host", "0.0.0.0", "--port", "5050", "--processes", "8"]
