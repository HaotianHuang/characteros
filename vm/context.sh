#!/usr/bin/env bash
# Run on the Mac: copies what the Fox took in (Markdown) to the Mac's clipboard, to paste into
# another AI or to judge it by.  vm/context.sh hour|day|week|all [--brief] [--save]
#                                 vm/context.sh at "20:15"|"yesterday 8pm"|"30m ago" [--save]   (one moment, rebuilt)
#   --brief  leaves out what was sent to the AI with each question (much shorter)
#   --save   also keeps it in context/<when>-<span>.md in this repository (not committed)
# It reads live mode's folder while live mode has one, else the VM's own.
set -euo pipefail
repo="$(cd "$(dirname "$0")/.." && pwd)"
span="${1:-day}"
shift || true
at=""
if [ "$span" = at ]; then
  at="${1:?usage: vm/context.sh at 20:15}"
  shift
fi
brief="" save=""
for arg in "$@"; do
  case "$arg" in
    --brief) brief="--brief" ;;
    --save) save=1 ;;
    *) echo "usage: vm/context.sh hour|day|week|all [--brief] [--save]" >&2; exit 2 ;;
  esac
done
case "$span" in hour|day|week|all|at) ;; *) echo "usage: vm/context.sh hour|day|week|all [--brief] [--save]" >&2; exit 2 ;; esac
text="$(limactl shell "${CHARACTEROS_VM:-characteros}" bash -c "
  cd '$repo'
  state=/tmp/characteros-live-state/characteros
  [ -d \"\$state\" ] || state=\"\$HOME/.local/state/characteros\"
  if [ -n '$at' ]; then python3 -m chard.context --at '${at//\'/}' --state \"\$state\"
  else python3 -m chard.context '$span' $brief --state \"\$state\"; fi
")"
printf '%s\n' "$text" | pbcopy
if [ -n "$save" ]; then
  mkdir -p "$repo/context"
  out="$repo/context/$(date +%Y%m%d-%H%M)-$span.md"
  printf '%s\n' "$text" > "$out"
  echo "kept in $out"
fi
echo "copied $(printf '%s' "$text" | wc -c | tr -d ' ') characters ($span) to the clipboard"
