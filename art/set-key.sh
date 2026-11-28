#!/usr/bin/env bash
# Run on the Mac: stores your Google Gemini API key for the character art generator.
# The key is typed at a hidden prompt and saved outside this repo.
set -euo pipefail
read -rsp "Paste your Gemini API key and press Enter (it will not be shown): " key; echo
[ -n "$key" ] || { echo "Nothing entered; no change."; exit 1; }
umask 077
mkdir -p ~/.config/characteros
printf 'GEMINI_API_KEY=%s\n' "$key" > ~/.config/characteros/gemini.env
echo "Saved at ~/.config/characteros/gemini.env (readable only by you)."
