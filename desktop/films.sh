#!/usr/bin/env bash
# Lets the browser play protected films (Netflix, Disney+ and the like).
#
# Those sites need Google's Widevine module, which cannot be shipped inside this system.
# So, like Firefox does, the computer fetches it for itself from Google the first time the
# browser starts, checks it against the published fingerprint, and tells the browser where
# it is. It needs no password and nothing from the grown-up. Only for ordinary PCs
# (x86-64): Google publishes no such module for ARM Linux.
#
#   desktop/films.sh <browser profile folder>      prints "films: ..." and why
#   touch ~/.config/characteros/no-films            to never fetch it
set -u
profile="${1:?the browser profile folder}"
arch="${CHARACTEROS_FILMS_ARCH:-$(uname -m)}"
store="${XDG_DATA_HOME:-$HOME/.local/share}/characteros/widevine"
hint="$profile/WidevineCdm/latest-component-updated-widevine-cdm"
[ -f "${XDG_CONFIG_HOME:-$HOME/.config}/characteros/no-films" ] && { echo "films: switched off by a grown-up"; exit 0; }
[ "$arch" = x86_64 ] || { echo "films: not available for this kind of processor ($arch)"; exit 0; }
if [ -f "$hint" ] && [ -f "$(sed -n 's/.*"Path": *"\([^"]*\)".*/\1/p' "$hint")/manifest.json" ]; then
  echo "films: ready"; exit 0
fi
# Mozilla's public list says where Google's current module is, and its SHA-512.
list="$(curl -fsS -m 30 'https://aus5.mozilla.org/update/3/GMP/128.0/default/Linux_x86_64-gcc3/en-US/release/default/default/default/update.xml')" \
  || { echo "films: could not ask where the module is (no internet?)"; exit 1; }
entry="$(printf '%s' "$list" | tr '>' '\n' | grep -i 'id="gmp-widevinecdm"' | head -1)"
url="$(printf '%s' "$entry" | sed -n 's/.*URL="\([^"]*\)".*/\1/p')"
sum="$(printf '%s' "$entry" | sed -n 's/.*hashValue="\([0-9a-f]*\)".*/\1/p')"
version="$(printf '%s' "$entry" | sed -n 's/.* version="\([0-9.]*\)".*/\1/p')"
case "$url" in https://*.gvt1.com/*|https://dl.google.com/*|https://*.google.com/*) ;; *) echo "films: the list pointed somewhere unexpected"; exit 1 ;; esac
[ -n "$sum" ] && [ -n "$version" ] || { echo "films: the list was not as expected"; exit 1; }
tmp="$(mktemp -d)"; trap 'rm -rf "$tmp"' EXIT
curl -fsS -m 180 -o "$tmp/module.crx3" "$url" || { echo "films: the download failed"; exit 1; }
[ "$(sha512sum "$tmp/module.crx3" | cut -d' ' -f1)" = "$sum" ] || { echo "films: the download did not match its fingerprint"; exit 1; }
mkdir -p "$tmp/out"
unzip -q -o "$tmp/module.crx3" -d "$tmp/out" > /dev/null 2>&1   # a .crx3 is a zip with a header; unzip grumbles and copes
[ -f "$tmp/out/manifest.json" ] && [ -f "$tmp/out/_platform_specific/linux_x64/libwidevinecdm.so" ] \
  || { echo "films: the module was not laid out as expected"; exit 1; }
mkdir -p "$store" "$(dirname "$hint")"
rm -rf "$store/$version"; mv "$tmp/out" "$store/$version"
printf '{"Path":"%s"}\n' "$store/$version" > "$hint"
echo "films: ready (Widevine $version fetched from Google)"
