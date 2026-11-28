#!/usr/bin/env bash
# Run on the Mac: creates the Fedora guest if needed (only this repo is shared
# into it), starts it, and installs the desktop packages and bridge agent.
set -euo pipefail
repo="$(cd "$(dirname "$0")/.." && pwd)"
vm="${CHARACTEROS_VM:-characteros}"   # another name gives a second, separate VM
if ! limactl list -q | grep -qx "$vm"; then
  limactl create --name "$vm" --tty=false \
    --vm-type vz --mount-type virtiofs --mount-only "$repo:w" \
    --cpus 4 --memory 6 --disk 30 \
    --set '.containerd.user=false | .containerd.system=false' \
    template:fedora
fi
if [ "$(limactl list --format '{{.Status}}' "$vm")" != "Running" ]; then
  limactl start --tty=false "$vm"
fi
limactl shell "$vm" bash "$repo/vm/provision.sh"
