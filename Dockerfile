FROM python:3.12-slim

WORKDIR /app

COPY mcp_server/pyproject.toml ./mcp_server/pyproject.toml
COPY mcp_server/src ./mcp_server/src

RUN pip install --no-cache-dir ./mcp_server && \
    mkdir -p /data && \
    chmod 700 /data

ENV MODERN_MILKMAN_DATA_DIR=/data \
    MODERN_MILKMAN_MCP_HOST=0.0.0.0 \
    MODERN_MILKMAN_MCP_PORT=8104

EXPOSE 8104

CMD ["modern-milkman-mcp"]
