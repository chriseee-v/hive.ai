#!/usr/bin/env bash
# Persist the EC2 backend deployment + hub gateway split in the repo.
set -euo pipefail

echo "=== deploy backend on EC2 ==="
sudo tee /etc/systemd/system/hivedeck-backend.service > /dev/null <<'UNIT'
[Unit]
Description=Hivedeck Backend (EC2)
After=network.target

[Service]
Type=simple
User=ubuntu
WorkingDirectory=/home/ubuntu/hive-deck-src/backend
Environment=PATH=/home/ubuntu/.local/bin:/home/ubuntu/.opencode/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/snap/bin
Environment=HOME=/home/ubuntu
Environment=COMMAND_CENTRE_API_HOST=127.0.0.1
Environment=COMMAND_CENTRE_API_PORT=8001
Environment=COMMAND_CENTRE_ADMIN_DIR=/home/ubuntu/hivedeck-backend-data
Environment=COMMAND_CENTRE_MUSIC_API=http://127.0.0.1:1791
Environment=COMMAND_CENTRE_T3_URL=https://hivedeck.perch-kingsnake.ts.net:3776/
Environment=COMMAND_CENTRE_T3_ENABLED=true
ExecStart=/home/ubuntu/hivedeck-backend-venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8001
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
UNIT

python3 -m venv /home/ubuntu/hivedeck-backend-venv
/home/ubuntu/hivedeck-backend-venv/bin/pip install -q fastapi uvicorn pydantic pydantic-settings jinja2 httpx psutil h2 importlib-metadata bleak
mkdir -p /home/ubuntu/hivedeck-backend-data
sudo systemctl daemon-reload
sudo systemctl enable --now hivedeck-backend.service
echo "backend active: $(systemctl is-active hivedeck-backend.service)"

echo
echo "=== patch hub gateway (hardware -> Windows agent, rest -> EC2 backend) ==="
python3 /home/ubuntu/hive-deck-src/deploy/patch_hub_gateway.py
python3 -c 'import ast; ast.parse(open("/home/ubuntu/hivedeck-hub-src/hub/app.py").read()); print("hub syntax OK")'
sudo systemctl restart hivedeck-hub.service
echo "hub active: $(systemctl is-active hivedeck-hub.service)"
