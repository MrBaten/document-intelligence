FROM python:3.12-slim
RUN apt-get update \
 && apt-get install -y --no-install-recommends tesseract-ocr \
 && rm -rf /var/lib/apt/lists/*
# The base image has no bytecode, and the app user cannot write any, so without this every
# container compiles each module again when it starts.
RUN python -m compileall -q /usr/local/lib/python3.12
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv
WORKDIR /srv
ENV UV_NO_CACHE=1 UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy PATH="/srv/.venv/bin:$PATH" PYTHONUNBUFFERED=1 FASTEMBED_CACHE_PATH=/srv/models
# A new storage volume takes its owner from this folder.
RUN useradd --system --uid 1001 app && install -d -o app /srv/storage /srv/models
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev
# Downloaded as the user that reads it: a later chown would store the model twice.
# That user has no home folder.
USER app
RUN HOME=/tmp python -c "from fastembed import TextEmbedding; TextEmbedding('BAAI/bge-small-en-v1.5')"
USER root
COPY . .
RUN python -m compileall -q app
USER app
EXPOSE 8080
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080", "--timeout-keep-alive", "75"]
