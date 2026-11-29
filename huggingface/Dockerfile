FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends git ca-certificates \
    && rm -rf /var/lib/apt/lists/*
RUN useradd -m -u 1000 user
USER user
ENV PYTHONUNBUFFERED=1 HOST=0.0.0.0 PORT=7860 \
    FEAI_REQUIRE_LIVE=1 FEAI_TRUST_PROXY=1 FEAI_CACHE_DIR=/tmp/feai-cache
WORKDIR /home/user/app
RUN git clone --depth 1 https://github.com/Akma304/fantasyEngineAI-project.zip .
EXPOSE 7860
CMD ["python", "-m", "app.serve"]
