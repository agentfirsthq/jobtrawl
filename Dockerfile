# syntax=docker/dockerfile:1

# The web UI is static files, so build it natively once for every target arch.
FROM --platform=$BUILDPLATFORM node:22-alpine AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN --mount=type=cache,target=/root/.npm npm ci
COPY web/ ./
RUN npm run build

FROM python:3.13-alpine AS build
ENV PIP_DISABLE_PIP_VERSION_CHECK=1
# No pip inside the venv: the base image's pip installs into it via --python.
RUN python -m venv --without-pip /venv
WORKDIR /src
# Extras to bake in, comma-separated, e.g. jobspy. Empty by default.
ARG EXTRAS=""
# Dependencies first, from pyproject alone, so code edits keep this layer cached.
COPY pyproject.toml README.md ./
RUN --mount=type=cache,target=/root/.cache/pip \
    mkdir jobtrawl && touch jobtrawl/__init__.py \
    && pip --python /venv/bin/python install ".${EXTRAS:+[$EXTRAS]}" \
    && pip --python /venv/bin/python uninstall -y jobtrawl && rm -rf jobtrawl
COPY jobtrawl/ jobtrawl/
COPY --from=web /web/dist jobtrawl/web_dist
# Bytecode stays in the image: the app runs as a user who cannot write it,
# so without it every start recompiles every module.
RUN pip --python /venv/bin/python install --no-deps . && rm -rf /venv/bin/activate*

# The base image minus pip, ensurepip and the GUI/IDE stdlib, flattened into one
# layer so the deleted files are really gone.
FROM python:3.13-alpine AS runtime
RUN cd /usr/local/lib/python3.13 \
    && rm -rf site-packages/pip* ensurepip idlelib tkinter turtledemo /usr/local/bin/pip* /usr/local/bin/idle* \
    && adduser -D -u 1000 jobtrawl && mkdir /data && chown jobtrawl /data

FROM scratch
COPY --from=runtime / /
COPY --from=build /venv /venv
WORKDIR /app
COPY config/config.example.yaml config/config.yaml
COPY config/telegram_channels.txt config/
ENV PATH=/venv/bin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin \
    LANG=C.UTF-8 \
    PYTHONUNBUFFERED=1 \
    DB_PATH=/data/jobs.db \
    JOBTRAWL_HOST=0.0.0.0
USER jobtrawl
VOLUME /data
EXPOSE 8787
ENTRYPOINT ["jobtrawl"]
CMD ["serve"]
