#!/usr/bin/env bash
# Run inside the Fedora VM, from the repository root: builds the OS image and turns it
# into a bootable disk image at ~/characteros-disk/image/disk.raw.
#
#   image/build-disk.sh               the real image, for this machine's kind of processor
#   image/build-disk.sh test          plus the boot beacon (image/test), for checking a boot
#   CHARACTEROS_UPDATE_FROM=ghcr.io/you/characteros:latest image/build-disk.sh
#                                     ...that fetches newer versions of itself from there
#   image/build-disk.sh amd64         for an ordinary PC (x86-64). Built under emulation
#   image/build-disk.sh test amd64    here, so slower; lands in ~/characteros-disk-amd64
set -euo pipefail
variant="" arch=""
for word in "$@"; do
  case "$word" in
    test) variant=test ;;
    amd64|arm64) arch="$word" ;;
    *) echo "usage: image/build-disk.sh [test] [amd64|arm64]" >&2; exit 2 ;;
  esac
done
case "$(uname -m)" in aarch64) native=arm64 ;; x86_64) native=amd64 ;; *) native="$(uname -m)" ;; esac
arch="${arch:-$native}"
suffix=""
[ "$arch" = "$native" ] || suffix="-$arch"
# Always say which processor, even for this machine's own: after a build for the other
# kind, the base image kept locally is the other kind's, and a plain build would use it.
platform=(--platform "linux/$arch")
target=(--target-arch "$arch")
out="$HOME/characteros-disk$suffix"
mkdir -p "$out"
sudo podman build "${platform[@]}" --build-arg "VERSION=${CHARACTEROS_VERSION:-$(date +%Y.%m.%d)}" \
  --build-arg "UPDATE_FROM=${CHARACTEROS_UPDATE_FROM:-}" -f image/Containerfile -t "characteros$suffix" .
image="localhost/characteros$suffix:latest"
config=()
if [ "$variant" = test ]; then
  sudo podman build "${platform[@]}" --build-arg "BASE=$image" -f image/test/Containerfile -t "characteros-test$suffix" .
  image="localhost/characteros-test$suffix:latest"
  cp "image/test/disk$suffix.toml" "$out/config.toml"
  config=(-v "$out/config.toml:/config.toml:ro")
fi
sudo podman run --rm --privileged --pull=newer --security-opt label=type:unconfined_t \
  -v /var/lib/containers/storage:/var/lib/containers/storage -v "$out:/output" "${config[@]}" \
  quay.io/centos-bootc/bootc-image-builder:latest --type raw --rootfs ext4 "${target[@]}" "$image"
sudo chown -R "$USER" "$out"
ls -la "$out/image"
