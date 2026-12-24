FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 MODEL_DIR=/app/models
COPY requirements.txt requirements-text-model.txt requirements-anthropic.txt ./
RUN pip install --no-cache-dir -r requirements-text-model.txt -r requirements-anthropic.txt
COPY app ./app
# Bake the model in, checked against its pinned SHA-256, so containers start offline.
RUN python -m app.recommender.embedder
RUN useradd --system bookve
USER bookve
EXPOSE 8000
HEALTHCHECK --interval=5s --timeout=3s --start-period=20s --retries=10 \
  CMD python -c "import urllib.request as u; u.urlopen('http://localhost:8000/health', timeout=2)"
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
