FROM pgvector/pgvector:pg17

USER root
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        postgresql-17-age postgresql-17-pg-textsearch \
    && rm -rf /var/lib/apt/lists/*
USER postgres
