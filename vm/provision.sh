#!/usr/bin/env bash
# Run once inside the Fedora guest: installs the desktop pieces and starts the bridge agent.
set -euo pipefail
repo="$(cd "$(dirname "$0")/.." && pwd)"
sudo dnf install -y $(grep -v '^#' "$repo/vm/packages.txt")
sudo dnf install -y wtype python3-pyflakes  # for the tests (real keys, lint); not part of the OS image
# The Anthropic SDK is the character's cloud brain; without it the brain stays off.
python3 -m pip install --user --quiet anthropic || echo "anthropic SDK not installed; the brain will stay off"
mkdir -p ~/.config/systemd/user
cat > ~/.config/systemd/user/characteros-bridge.service <<UNIT
[Unit]
Description=CharacterOS bridge agent
[Service]
ExecStart=/usr/bin/python3 $repo/bridge/agent.py
Restart=always
[Install]
WantedBy=default.target
UNIT
sudo loginctl enable-linger "$USER"
systemctl --user daemon-reload
systemctl --user enable --now characteros-bridge.service
