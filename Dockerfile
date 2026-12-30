FROM python:3.11-slim
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install ".[server]" && useradd --system --uid 10001 keysdetc
USER keysdetc
EXPOSE 8443
# applies database migrations, then serves the API
CMD ["keysdetc-server", "serve", "--host", "0.0.0.0", "--port", "8443"]
