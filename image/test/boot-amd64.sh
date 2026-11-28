#!/bin/bash
# Inside the dev VM: boot the x86-64 test disk in an emulated PC and wait for what it says
# on its serial port. There is no real x86 processor here, so every instruction is
# emulated and a boot takes minutes; it proves the image starts on that kind of machine.
#   image/test/boot-amd64.sh [seconds to wait, default 1500]
set -u
disk="$HOME/characteros-disk-amd64/image/disk.raw"
log=/tmp/amd64-serial.log
command -v qemu-system-x86_64 > /dev/null || sudo dnf install -y -q qemu-system-x86-core qemu-device-display-virtio-gpu-pci edk2-ovmf
pkill -f "qemu-system-x86_64.*characteros-disk-amd64" 2> /dev/null
cp /usr/share/edk2/ovmf/OVMF_VARS.fd /tmp/amd64-vars.fd
: > "$log"
# snapshot=on: the disk file itself is left as built.
setsid nohup qemu-system-x86_64 -machine q35 -cpu max -smp 4 -m 2560 -accel tcg,thread=multi \
  -drive if=pflash,format=raw,readonly=on,file=/usr/share/edk2/ovmf/OVMF_CODE.fd \
  -drive if=pflash,format=raw,file=/tmp/amd64-vars.fd \
  -drive "file=$disk,format=raw,if=virtio,snapshot=on" \
  -vga none -device virtio-gpu-pci -vnc 127.0.0.1:7 -serial "file:$log" \
  -netdev user,id=net0 -device virtio-net-pci,netdev=net0 < /dev/null > /tmp/amd64-qemu.log 2>&1 &
for _ in $(seq $(( ${1:-1500} / 10 ))); do
  grep -aq "CHARACTEROS-CHECK done" "$log" && break
  sleep 10
done
grep -a "CHARACTEROS-BEACON" "$log" | tail -2 | tr -d '\r'
grep -a "CHARACTEROS-CHECK" "$log" | tr -d '\r'
sed -n '/CHARACTEROS-SHOT-BEGIN/,/CHARACTEROS-SHOT-END/p' "$log" | tr -d '\r' | grep -a '^[A-Za-z0-9+/=]*$' \
  | base64 -d > /tmp/amd64-boot.jpg 2> /dev/null && echo "screenshot: /tmp/amd64-boot.jpg"
sed -n '/CHARACTEROS-COMPANION-BEGIN/,/CHARACTEROS-COMPANION-END/p' "$log" | tr -d '\r' | grep -a '^[A-Za-z0-9+/=]*$' \
  | base64 -d > /tmp/amd64-companion.jpg 2> /dev/null && echo "the companion's desktop: /tmp/amd64-companion.jpg"
sed -n '/CHARACTEROS-AFTER-BEGIN/,/CHARACTEROS-AFTER-END/p' "$log" | tr -d '\r' | grep -a '^[A-Za-z0-9+/=]*$' \
  | base64 -d > /tmp/amd64-after.jpg 2> /dev/null && echo "after the checks: /tmp/amd64-after.jpg"
pkill -f "qemu-system-x86_64.*characteros-disk-amd64" 2> /dev/null
uname -m > /dev/null
