# syntax=docker/dockerfile:1

FROM node:18-bookworm-slim@sha256:f9ab18e354e6855ae56ef2b290dd225c1e51a564f87584b9bd21dd651838830e AS panel
WORKDIR /build/panel
COPY panel/package.json panel/yarn.lock ./
RUN yarn install --frozen-lockfile
COPY panel/ ./
# the panel build copies the help pages into the panel
COPY docs/help/ /build/docs/help/
RUN CI=true yarn build

FROM python:3.9-slim-bookworm@sha256:a02e9c5406c416c504d6c9a1a306ff4080c3173f1008d192f953bd20382a2d5c AS packages
# psycopg2 is compiled
RUN apt-get update && apt-get install -y --no-install-recommends gcc libc6-dev libpq-dev
COPY requirements.txt .
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt

FROM python:3.9-slim-bookworm@sha256:a02e9c5406c416c504d6c9a1a306ff4080c3173f1008d192f953bd20382a2d5c
# The Python 3.9 image is no longer rebuilt, so Debian security fixes come from here.
RUN apt-get update \
  && apt-get upgrade -y \
  && apt-get install -y --no-install-recommends libpq5 tzdata \
  && rm -rf /var/lib/apt/lists/* \
  && useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin elora
ENV ELORA_DOCKER=1 PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
COPY --from=packages /install /usr/local
COPY --chmod=755 docker/entrypoint.sh docker/entrypoint.sh
COPY docker/wait_for_db.py docker/wait_for_db.py
# by name: deploy/ can also hold a server's private settings
COPY deploy/Caddyfile deploy/compose.env.example deploy/compose.yaml \
  deploy/compose.certificate.yaml deploy/compose.config.yaml deploy/compose.https.yaml deploy/compose.port.yaml \
  deploy/migrate.sh server-files/
COPY --chmod=755 deploy/elora deploy/elora-deploy server-files/
COPY main.py alembic.ini ./
COPY src/ src/
COPY --from=panel /build/panel/build/ static/

# last, because they change with every release
ARG VERSION=dev
ARG BUILD_DATE=Unknown
LABEL org.opencontainers.image.source="https://github.com/NaderJafari/EloraVPNManager" \
  org.opencontainers.image.version="$VERSION"
RUN printf '__version__ = "%s"\n__build_date__ = "%s"\n' "$VERSION" "$BUILD_DATE" > version.py

USER 10001
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=10s --start-period=90s --start-interval=3s --retries=3 \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=8)"]
ENTRYPOINT ["/app/docker/entrypoint.sh"]
CMD ["serve"]
