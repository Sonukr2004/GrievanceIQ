FROM python:3.11-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1
COPY backend/requirements*.txt /tmp/
ARG INSTALL_MODELS=true
RUN pip install --no-cache-dir -r /tmp/requirements.txt && \
    if [ "$INSTALL_MODELS" = "true" ]; then \
      pip install --no-cache-dir -r /tmp/requirements-models.txt; \
    fi
COPY backend backend
COPY scripts scripts
COPY ml ml
COPY docs/resource-check.json docs/resource-check.json
CMD ["uvicorn","backend.app.main:app","--host","0.0.0.0","--port","8000","--no-access-log"]
