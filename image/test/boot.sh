#!/bin/bash
# On the Mac: take the disk the dev VM built, boot it as its own VM beside macOS, and wait
# for what it says on its serial console. Prints the CHECK lines and saves the screenshot.
#   image/test/boot.sh [seconds to wait, default 150]
set -u
cd "$(dirname "$0")/../.."
log=~/.lima/characteros-boot/serialv.log
mkdir -p bridge/outbox/os
limactl stop characteros-boot > /dev/null 2>&1
limactl copy characteros:"$(limactl shell characteros bash -c 'echo $HOME' < /dev/null)"/characteros-disk/image/disk.raw bridge/outbox/os/disk.raw || exit 1
limactl delete -f characteros-boot > /dev/null 2>&1
sed "s|@DISK@|$PWD/bridge/outbox/os/disk.raw|" image/test/boot.yaml > bridge/outbox/os/boot.yaml
limactl create --name characteros-boot --tty=false bridge/outbox/os/boot.yaml > /dev/null 2>&1 || exit 1
# Lima waits for a guest agent this image does not have; the machine itself keeps running.
limactl start --tty=false --timeout 60s characteros-boot > /dev/null 2>&1
for _ in $(seq $(( ${1:-150} / 5 ))); do
  grep -aq "CHARACTEROS-CHECK done" "$log" 2> /dev/null && break
  sleep 5
done
grep -a "CHARACTEROS-BEACON" "$log" | tail -1 | tr -d '\r'
grep -a "CHARACTEROS-CHECK" "$log" | tr -d '\r'
sed -n '/CHARACTEROS-SHOT-BEGIN/,/CHARACTEROS-SHOT-END/p' "$log" | tr -d '\r' | grep -a '^[A-Za-z0-9+/=]*$' \
  | base64 -d > bridge/outbox/os/boot.jpg 2> /dev/null && echo "screenshot: bridge/outbox/os/boot.jpg"
sed -n '/CHARACTEROS-COMPANION-BEGIN/,/CHARACTEROS-COMPANION-END/p' "$log" | tr -d '\r' | grep -a '^[A-Za-z0-9+/=]*$' \
  | base64 -d > bridge/outbox/os/boot-companion.jpg 2> /dev/null && echo "the companion's desktop: bridge/outbox/os/boot-companion.jpg"
sed -n '/CHARACTEROS-AFTER-BEGIN/,/CHARACTEROS-AFTER-END/p' "$log" | tr -d '\r' | grep -a '^[A-Za-z0-9+/=]*$' \
  | base64 -d > bridge/outbox/os/boot-after.jpg 2> /dev/null && echo "after the checks: bridge/outbox/os/boot-after.jpg"
