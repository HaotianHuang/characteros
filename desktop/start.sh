#!/usr/bin/env bash
# Starts the characters for a desktop session: their bodies (the shell), then the daemon
# that senses and acts for them. Run by sway from session.config. If either dies it is
# started again, so a crash never leaves a child with a bare desktop.
#
# Who is on screen: one pack folder per line in ~/.config/characteros/cast, or the
# default cast. Overrides for demos and tests: CHARACTEROS_SETTINGS, CHARACTEROS_MEMORY,
# CHARACTEROS_HOUSEHOLD, CHARACTEROS_AWAY_SECONDS.
repo="$(cd "$(dirname "$0")/.." && pwd)"
export CHARACTEROS_REPO="$repo" PYTHONPATH="$repo" GSK_RENDERER="${GSK_RENDERER:-cairo}"
cd "$repo"
logs="${XDG_STATE_HOME:-$HOME/.local/state}/characteros"
mkdir -p "$logs"
# Somewhere a child can find what they made: Draw saves into Pictures.
mkdir -p "$HOME/Pictures" "$HOME/Stories"
[ -n "${CHARACTEROS_PICTURES:-}" ] && export CHARACTEROS_FIRST_PICTURES="$CHARACTEROS_PICTURES"

# Credentials for the characters' AI brain, if the user saved any (the settings card's
# "AI key", or vm/set-key.sh in development). Read afresh each time the characters start,
# so a key just entered is used at once.
# A key already in the environment wins over the saved one.
load_key() {
  local saved="${CHARACTEROS_FIRST_CONFIG:-${XDG_CONFIG_HOME:-$HOME/.config}}/characteros/env"
  [ -f "$saved" ] || return 0
  local name value
  while IFS='=' read -r name value; do
    [[ "$name" =~ ^[A-Za-z_][A-Za-z0-9_]*$ ]] && [ -z "${!name:-}" ] && export "$name=$value"
  done < "$saved"
  return 0
}
load_key

# More than one child: each has their own name, pets' memories, week, screen time, drawings
# and browser, in a folder of their own. Whoever it is today is asked on the screen
# (desktop/who.py) at the start, and again whenever somebody says it is someone else.
first_config="${XDG_CONFIG_HOME:-$HOME/.config}"; first_state="${XDG_STATE_HOME:-}"; first_data="${XDG_DATA_HOME:-}"
export CHARACTEROS_FIRST_CONFIG="$first_config" CHARACTEROS_FIRST_STATE="${first_state:-$HOME/.local/state}"
who_file="$XDG_RUNTIME_DIR/characteros-child"
rm -f "$who_file"
become_child() {
  [ -f "$who_file" ] || python3 desktop/who.py > "$who_file" 2>> "$logs/who.log"
  local child; child="$(cat "$who_file" 2>/dev/null)"
  if [ -n "$child" ]; then
    local room="${CHARACTEROS_CHILDREN:-$HOME/.local/share/characteros/children}/$child"
    export XDG_CONFIG_HOME="$room/config" XDG_STATE_HOME="$room/state" XDG_DATA_HOME="$room/data"
    export CHARACTEROS_PICTURES="$HOME/Pictures/child-$child"
    mkdir -p "$room/config/characteros" "$room/state" "$room/data" "$CHARACTEROS_PICTURES"
  else
    export XDG_CONFIG_HOME="$first_config" CHARACTEROS_PICTURES="${CHARACTEROS_FIRST_PICTURES:-$HOME/Pictures}"
    [ -n "$first_state" ] && export XDG_STATE_HOME="$first_state" || unset XDG_STATE_HOME
    [ -n "$first_data" ] && export XDG_DATA_HOME="$first_data" || unset XDG_DATA_HOME
  fi
}

start_daemon() {
  become_child
  load_key
  # Read afresh each time: the grown-ups' settings restart the daemon to change the cast.
  local cast_file="${XDG_CONFIG_HOME:-$HOME/.config}/characteros/cast" packs=() args=()
  if [ -s "$cast_file" ]; then
    mapfile -t packs < <(grep -v '^[[:space:]]*#' "$cast_file" | grep -v '^[[:space:]]*$')
  elif [ "$(python3 -c 'import os; from chard import household, who; print(household.load(os.environ.get("CHARACTEROS_HOUSEHOLD")).for_person(who.kind()).kid)' 2>/dev/null)" = "False" ]; then
    packs=(characters/fox)        # a grown-up's: one companion, the Fox (the Owl can be added in the settings)
  else
    packs=(characters/fox characters/teacher characters/companion)
  fi
  for pack in "${packs[@]}"; do args+=(--pack "$pack"); done
  [ -n "${CHARACTEROS_SETTINGS:-}" ] && args+=(--settings "$CHARACTEROS_SETTINGS")
  [ -n "${CHARACTEROS_MEMORY:-}" ] && args+=(--memory "$CHARACTEROS_MEMORY")
  [ -n "${CHARACTEROS_HOUSEHOLD:-}" ] && args+=(--household "$CHARACTEROS_HOUSEHOLD")
  python3 -m chard "${args[@]}" --dock "${CHARACTEROS_DOCK:-desktop/dock.json}" watch
}

# On a big, sharp screen everything would be tiny for a child: draw it one and a half times
# the size. (A 1280-wide test screen is left alone.)
python3 - <<'PY'
from chard.backend import SwayBackend
try:
    sway = SwayBackend()
    for out in sway._ask(sway.GET_OUTPUTS):
        mode = out.get("current_mode") or {}
        if out.get("active") and mode.get("width", 0) >= 1900 and out.get("scale", 1) == 1:
            sway._run(f"output {out['name']} scale 1.5")
except Exception as e:  # never stop the desktop coming up over this
    print("could not set the screen scale:", e)
PY

sock="$XDG_RUNTIME_DIR/characteros-stage.sock"
trim_log() {  # a log kept across restarts for good would fill the disk in the end: past 8 MB, its last 2 MB
  local log="$1"
  if [ -f "$log" ] && [ "$(stat -c %s "$log" 2>/dev/null || echo 0)" -gt 8000000 ]; then
    tail -c 2000000 "$log" > "$log.new" && mv "$log.new" "$log"
  fi
}
keep_running() {  # name, then the command
  local name="$1"; shift
  while true; do
    trim_log "$logs/$name.log"
    "$@" >> "$logs/$name.log" 2>&1
    sleep 2
  done
}

rm -f "$sock"
keep_running shell python3 shell/puppet.py &
for _ in $(seq 100); do [ -S "$sock" ] && break; sleep 0.1; done

away="${CHARACTEROS_AWAY_SECONDS:-300}"
# Left alone for ten minutes, the screen goes dark until a key or the mouse is touched
# (a laptop's lid does the rest). The characters notice you leave much sooner than that.
swayidle -w timeout "$away" "$repo/desktop/poke.py away" resume "$repo/desktop/poke.py returned" \
  timeout "${CHARACTEROS_SCREEN_OFF:-600}" 'swaymsg "output * power off"' resume 'swaymsg "output * power on"' \
  >> "$logs/swayidle.log" 2>&1 &

keep_running chard start_daemon
