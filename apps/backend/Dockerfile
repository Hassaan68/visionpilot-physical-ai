FROM python:3.12-slim

WORKDIR /workspace

RUN apt-get update && apt-get install -y --no-install-recommends \
    libglib2.0-0 libgl1 && \
    rm -rf /var/lib/apt/lists/*

RUN pip install --no-cache-dir uv

COPY packages/device-protocol /workspace/packages/device-protocol
COPY apps/backend /workspace/apps/backend

WORKDIR /workspace/apps/backend
RUN uv sync --frozen --no-dev --python 3.12

ENV VISIONPILOT_HOST=0.0.0.0
ENV VISIONPILOT_PORT=8000
EXPOSE 8000

CMD ["uv", "run", "--no-dev", "python", "-m", "visionpilot_backend.main"]
