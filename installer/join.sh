#!/usr/bin/env bash
# Hivedeck device join (Linux/macOS) - run from an invite link.
# Requires: HIVEDECK_PAIRING_CODE exported from the invitation.
set -euo pipefail
CODE="${HIVEDECK_PAIRING_CODE:-}"
if [ -z "$CODE" ]; then echo "HIVEDECK_PAIRING_CODE is not set" >&2; exit 1; fi

HUB="${HIVEDECK_HUB_URL:-https://hivedeck.perch-kingsnake.ts.net:8787}"
ROOT="${HOME}/hivedeck"
APP="${ROOT}/app"

echo "=== Joining Hivedeck ==="
if [ ! -d "${APP}/.git" ]; then
  mkdir -p "$ROOT"
  git clone --depth 1 https://github.com/chriseee-v/hive.ai.git "$APP"
else
  git -C "$APP" pull --ff-only
fi

AGENT_DIR="${APP}/hub/agent"
mkdir -p "$AGENT_DIR" "${AGENT_DIR}/logs"
cat > "${AGENT_DIR}/.env" <<EOF
HUB_URL=${HUB}
PAIRING_CODE=${CODE}
DEVICE_NAME=$(hostname)
DEVICE_CAPABILITIES=status,shell,hivedeck
AGENT_LOG_FILE=${AGENT_DIR}/logs/hive-agent.log
DEVICE_TOKEN_FILE=${AGENT_DIR}/.device_token
EOF
chmod 600 "${AGENT_DIR}/.env"

python3 -m pip install --quiet httpx psutil websockets python-dotenv
(cd "$AGENT_DIR" && nohup python3 agent.py >/dev/null 2>&1 &)
echo "Joined. This device will appear in the Machines map."
