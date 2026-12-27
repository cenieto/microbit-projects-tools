ARG PYTHON_IMAGE_VERSION=3.14
FROM python:${PYTHON_IMAGE_VERSION} AS common

COPY --from=ghcr.io/astral-sh/uv:0.9.5 /uv /uvx /usr/local/bin/

# The venv lives outside /app so mounting the source over /app does not hide it.
ENV UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_CACHE_DIR=/tmp/uv-cache \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PATH=/opt/venv/bin:$PATH \
    PYTHONUNBUFFERED=1

WORKDIR /app

# Dependencies first, so code edits do not invalidate this layer.
COPY pyproject.toml uv.lock ./
COPY packages/roby/pyproject.toml packages/roby/
COPY packages/microbit-tools/pyproject.toml packages/microbit-tools/
RUN --mount=type=cache,target=/tmp/uv-cache \
    uv sync --locked --no-dev --no-install-workspace

COPY . .
RUN --mount=type=cache,target=/tmp/uv-cache \
    uv sync --locked --no-dev

FROM common AS dev

# Run as a user with the host UID/GID so files written to the mounted project belong to the host user.
ARG USER_ID=1000
ARG GROUP_ID=1000
RUN groupadd -o -g ${GROUP_ID} dev \
    && useradd -o -m -u ${USER_ID} -g ${GROUP_ID} -s /bin/bash dev \
    && chown -R dev:dev /opt/venv /app
USER dev

RUN --mount=type=cache,target=/tmp/uv-cache,uid=${USER_ID},gid=${GROUP_ID} \
    uv sync --locked --dev
