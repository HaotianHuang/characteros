#!/usr/bin/env bash
# Run once on the Mac: what mac/gaze.py needs, in mac/.venv (not committed). Only the parts gaze
# uses: MediaPipe without its plotting and audio extras, OpenCV without a GUI, and the face model.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
python3 -m venv "$here/.venv"
"$here/.venv/bin/pip" install -q --upgrade pip
"$here/.venv/bin/pip" install -q --no-deps mediapipe==1.2.3 absl-py flatbuffers certifi "numpy<2.1" opencv-python-headless
mkdir -p "$here/models"
[ -f "$here/models/face_landmarker.task" ] || curl -sSfL -o "$here/models/face_landmarker.task" \
  "https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task"
echo "ready: mac/gaze.sh calibrate"
