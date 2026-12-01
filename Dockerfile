FROM python:3.14-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app

COPY requirements.txt requirements.in requirements.lock.txt ./
# Install the pinned CPU wheel first to keep GPU libraries out of the Linux image.
RUN python -m pip install --no-cache-dir --no-deps --index-url https://download.pytorch.org/whl/cpu \
        -c requirements.lock.txt torch \
    && python -m pip install --no-cache-dir -r requirements.txt \
    && python -m pip check

COPY src/ src/
COPY relay/knowledge/ relay/knowledge/
COPY relay/fixtures/snapshots/rotation_unconfirmed.json relay/fixtures/snapshots/
COPY evaluations/relay-golden-chat-v1.json evaluations/
COPY alembic.ini ./
COPY migrations/ migrations/
COPY scripts/ scripts/

# Generate the index from the exact documents and encoder bundled with this image.
RUN python -m scripts.build_relay_index --download-model \
    && install -d -o 10001 -g 10001 /home/relay

ENV HOME=/home/relay HF_HUB_OFFLINE=1 RELAY_WARM_RETRIEVAL=true
USER 10001:10001
EXPOSE 8000
CMD ["sh", "-c", "exec python -m uvicorn src.relay.api:app --host 0.0.0.0 --port \"${PORT:-8000}\""]
