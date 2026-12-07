#!/usr/bin/env bash
# Install DEQ2496 Control as a headless web server on Linux (e.g. a home server with the UM-ONE plugged in).
# Usage: ./install-linux.sh [port]      (default port 8765)
set -euo pipefail
cd "$(dirname "$0")"
PORT="${1:-8765}"
DIR="$(pwd)"
python3 -m venv .venv
.venv/bin/pip install -q --upgrade pip
.venv/bin/pip install -q python-rtmidi websockets Pillow
# your user must be able to open ALSA MIDI devices
if ! id -nG "$USER" | grep -qw audio; then
  echo "Adding $USER to the 'audio' group (needs sudo; log out/in or reboot afterwards)"
  sudo usermod -aG audio "$USER" || true
fi
mkdir -p ~/.config/systemd/user
cat > ~/.config/systemd/user/deq2496-control.service <<UNIT
[Unit]
Description=DEQ2496 Control web server
After=network-online.target sound.target

[Service]
WorkingDirectory=$DIR
ExecStart=$DIR/.venv/bin/python -m deqctl.headless --port $PORT
Restart=on-failure
RestartSec=5

[Install]
WantedBy=default.target
UNIT
systemctl --user daemon-reload
systemctl --user enable --now deq2496-control.service
loginctl enable-linger "$USER" 2>/dev/null || sudo loginctl enable-linger "$USER" || true
sleep 3
journalctl --user -u deq2496-control -n 12 --no-pager || true
echo
echo "Open http://$(hostname -I | awk '{print $1}'):$PORT/ in a browser. Pairing code: $(cat ~/.config/deq2496-control/token)"
