FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    HOST=0.0.0.0 PORT=8000 \
    FEAI_TRUST_PROXY=1 FEAI_REQUIRE_LIVE=1 FEAI_CACHE_DIR=/tmp/feai-cache
WORKDIR /srv
COPY app ./app
COPY frontend ./frontend
RUN useradd -r -u 10001 feai
USER feai
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD python -c "import os,urllib.request;urllib.request.urlopen('http://127.0.0.1:%s/healthz' % os.environ.get('PORT','8000'),timeout=3)"
CMD ["python", "-m", "app.serve"]
