#!/usr/bin/env bash
set -euo pipefail

LAN_IP="$(ipconfig getifaddr en0 2>/dev/null || ipconfig getifaddr en1 2>/dev/null || echo 'YOUR_MAC_LAN_IP')"
PAIRING_TOKEN="${VISIONPILOT_PAIRING_TOKEN:-vp-local-dev-pairing-token}"

echo "=================================================================="
echo " VisionPilot Physical Hardware Mode (Explicit LAN Binding)"
echo "=================================================================="
echo " Backend HTTP:      http://${LAN_IP}:8000"
echo " Android WS URL:    ws://${LAN_IP}:8000/ws/devices"
echo " Pairing Token:     Configured via VISIONPILOT_PAIRING_TOKEN (not printed)"
echo ""
echo " SECURITY NOTICE:"
echo "  - Only run on a trusted local LAN/Wi-Fi network."
echo "  - Set a strong VISIONPILOT_PAIRING_TOKEN and VISIONPILOT_API_KEY in .env."
echo "  - Never forward port 8000 to the public internet."
echo "=================================================================="

export VISIONPILOT_HOST=0.0.0.0
export VISIONPILOT_PORT="${VISIONPILOT_PORT:-8000}"
export VISIONPILOT_PAIRING_TOKEN="${PAIRING_TOKEN}"

exec uv run --directory apps/backend python -m visionpilot_backend.main
