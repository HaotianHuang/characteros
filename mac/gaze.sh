#!/usr/bin/env bash
# Run on the Mac: where your eyes are on the Fox's screen, from the FaceTime camera (see mac/gaze.py).
#   mac/gaze.sh calibrate | mac/gaze.sh | mac/gaze.sh show | mac/gaze.sh off | mac/gaze.sh check
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
if [ "${1:-}" = off ]; then
  if pkill -INT -f "$here/gaze.py"; then echo "stopped: the Fox no longer follows your eyes"; else echo "it was not running"; fi
  exit 0
fi
exec "$here/.venv/bin/python" "$here/gaze.py" "$@"
