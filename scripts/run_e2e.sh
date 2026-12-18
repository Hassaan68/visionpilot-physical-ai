#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BACKEND_PORT="${E2E_BACKEND_PORT:-8123}"
WEB_PORT="${E2E_WEB_PORT:-3123}"
TMP_DATA="$(mktemp -d)"

cleanup() {
  if [ -n "${BACKEND_PID:-}" ]; then kill "${BACKEND_PID}" 2>/dev/null || true; fi
  if [ -n "${WEB_PID:-}" ]; then kill "${WEB_PID}" 2>/dev/null || true; fi
  rm -rf "${TMP_DATA}"
}
trap cleanup EXIT

echo "[E2E] Starting VisionPilot backend on 127.0.0.1:${BACKEND_PORT}..."
VISIONPILOT_HOST=127.0.0.1 \
VISIONPILOT_PORT="${BACKEND_PORT}" \
VISIONPILOT_DATA_DIR="${TMP_DATA}/data" \
VISIONPILOT_DATABASE_URL="sqlite+aiosqlite:///${TMP_DATA}/e2e.db" \
VISIONPILOT_LLM_MODE=mock \
VISIONPILOT_CORS_ORIGINS="http://127.0.0.1:${WEB_PORT},http://localhost:${WEB_PORT}" \
  uv run --directory "${ROOT_DIR}/apps/backend" python -m visionpilot_backend.main \
  >"${TMP_DATA}/backend.log" 2>&1 &
BACKEND_PID=$!

for _ in $(seq 1 40); do
  if curl -fsS "http://127.0.0.1:${BACKEND_PORT}/health" >/dev/null 2>&1; then
    break
  fi
  sleep 0.25
done

echo "[E2E] Building & starting Next.js web dashboard on 127.0.0.1:${WEB_PORT}..."
NEXT_PUBLIC_API_BASE_URL="http://127.0.0.1:${BACKEND_PORT}" \
NEXT_PUBLIC_WS_BASE_URL="ws://127.0.0.1:${BACKEND_PORT}" \
  npm --prefix "${ROOT_DIR}/apps/web" run build >/dev/null

NEXT_PUBLIC_API_BASE_URL="http://127.0.0.1:${BACKEND_PORT}" \
NEXT_PUBLIC_WS_BASE_URL="ws://127.0.0.1:${BACKEND_PORT}" \
  npm --prefix "${ROOT_DIR}/apps/web" run start -- --hostname 127.0.0.1 --port "${WEB_PORT}" \
  >"${TMP_DATA}/web.log" 2>&1 &
WEB_PID=$!

for _ in $(seq 1 40); do
  if curl -fsS "http://127.0.0.1:${WEB_PORT}" >/dev/null 2>&1; then
    break
  fi
  sleep 0.25
done

echo "[E2E] Running Playwright simulated workflow test..."
E2E_WEB_URL="http://127.0.0.1:${WEB_PORT}" \
  npm --prefix "${ROOT_DIR}/apps/web" run test:e2e
