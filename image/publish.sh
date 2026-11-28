#!/usr/bin/env bash
# Run inside the Fedora VM, from the repository root: build today's CharacterOS and push it
# to a registry, where every installed computer that follows that place will find it within
# a day and start on it the next time it is turned on.
#
#   image/publish.sh ghcr.io/you/characteros:latest            (log in first: sudo podman login ghcr.io)
#   image/publish.sh 127.0.0.1:5055/characteros:latest --insecure   (a registry on this machine, for trying it)
#
# Run it every week or so (a scheduled job is the usual way): the rebuild is what brings a
# newer browser and Fedora's fixes. Disks made with CHARACTEROS_UPDATE_FROM=<the same place>
# follow it (see image/build-disk.sh).
set -euo pipefail
where="${1:?where to publish, e.g. ghcr.io/you/characteros:latest}"
tls=(); [ "${2:-}" = --insecure ] && tls=(--tls-verify=false)
version="$(date +%Y.%m.%d)"
sudo podman build --pull=newer --build-arg "VERSION=$version" --build-arg "UPDATE_FROM=$where" \
  -f image/Containerfile -t characteros-publish .
sudo podman push "${tls[@]}" localhost/characteros-publish:latest "docker://$where"
echo "published version $version to $where"
