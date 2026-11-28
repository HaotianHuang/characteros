#!/usr/bin/env bash
# Opens a URL in the desktop's Chromium (the one carrying the CharacterOS extension).
repo="$(cd "$(dirname "$0")/.." && pwd)"
# Tests point this at a throwaway profile; a real session keeps one for good.
# CHARACTEROS_DEN=1: the characters' own browser, in their own room (chard/den.py): a profile of
# its own, a window name of its own, and it reports to the room's link, not to the person's.
den=""
if [ -n "$CHARACTEROS_DEN" ]; then
  profile="${XDG_DATA_HOME:-$HOME/.local/share}/characteros/den-browser"
  mkdir -p "$profile"
  den=1
elif [ -f "$XDG_RUNTIME_DIR/characteros-browser-profile" ]; then
  profile="$(cat "$XDG_RUNTIME_DIR/characteros-browser-profile")"
else
  profile="${XDG_DATA_HOME:-$HOME/.local/share}/characteros/browser"
  mkdir -p "$profile"
fi
# Let the desktop draw the browser's title bar like every other window's, so it gets the
# same red dot to close it. Only set on a new profile; a grown-up can change it back.
if [ ! -f "$profile/Default/Preferences" ]; then
  mkdir -p "$profile/Default"
  echo '{"browser": {"custom_chrome_frame": false}}' > "$profile/Default/Preferences"
fi
# With no address given it opens this child's own start page, which the system keeps up to date.
start="${XDG_STATE_HOME:-$HOME/.local/state}/characteros/start.html"
[ -f "$start" ] && start="file://$start" || start="https://simple.wikipedia.org/"
# Protected films (Netflix and the like): fetched once, in the background; ready from the
# next time the browser starts. See desktop/films.sh.
[ -n "$den" ] || [ -f "$profile/WidevineCdm/latest-component-updated-widevine-cdm" ] || \
  ("$repo/desktop/films.sh" "$profile" > "$profile/films.log" 2>&1 &)
# The extension is loaded from a copy named after what is in it. A browser profile goes on
# running the background script it first saw in a folder, however the files there change, so
# an update to the system would otherwise never reach a browser that had been used before.
# (CHARACTEROS_PORT: a test session beside a live one reports to its own daemon; the room's
#  browser to the port after the next.)
base="${CHARACTEROS_PORT:-7878}"
port=$([ -n "$den" ] && echo $((base + 2)) || echo "$base")
sum="$(cat "$repo"/extension/* | sha1sum | cut -c1-12)"
kept="${XDG_CACHE_HOME:-$HOME/.cache}/characteros"
extension="$kept/${den:+den-}extension-$sum-$port"
if [ ! -f "$extension/manifest.json" ]; then
  # (older copies for this port go; another port's, a test session's, are its own)
  mkdir -p "$kept" && rm -rf "$kept"/${den:+den-}extension-*-"$port" "$kept"/${den:+den-}extension-???????????? && \
    cp -r "$repo/extension" "$extension" || extension="$repo/extension"
  [ "$port" != 7878 ] && [ "$extension" != "$repo/extension" ] && \
    sed -i "s#127.0.0.1:7878/browser#127.0.0.1:$port/browser#" "$extension/background.js"
fi
if [ -n "$den" ]; then
  exec chromium-browser --ozone-platform=wayland --disable-gpu --no-first-run --no-default-browser-check --hide-crash-restore-bubble \
    --class=characteros-den --user-data-dir="$profile" --load-extension="$extension" --silent-debugger-extension-api \
    --disable-features=DisableLoadExtensionCommandLineSwitch "${1:-about:blank}"
fi
# (--hide-crash-restore-bubble: a child's computer is often simply switched off.
#  --silent-debugger-extension-api: the characters' hands press inside a page through the
#  extension's debugger; without it a bar drops in over the page each time, and moves it.)
exec chromium-browser --ozone-platform=wayland --disable-gpu --no-first-run --no-default-browser-check --hide-crash-restore-bubble \
  --user-data-dir="$profile" --load-extension="$extension" --silent-debugger-extension-api \
  --disable-features=DisableLoadExtensionCommandLineSwitch "${1:-$start}"
