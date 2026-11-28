#!/usr/bin/env bash
# Run on the Mac: connects the Fox's minds inside the VM (chard/connect.py). Keys are typed at a
# hidden prompt and never touch this repo.
#   ./vm/set-key.sh            TypeSafe first (Jev: how the Fox reads what's in front of it), then
#                              any AI you like for its words: Claude, OpenAI, Gemini, OpenRouter,
#                              Ollama on your Mac, or another OpenAI-compatible service
#   ./vm/set-key.sh typesafe   only the TypeSafe key
#   ./vm/set-key.sh gemini     only the words, from that service (anthropic, openai, gemini,
#                              openrouter, ollama, other)
# Everything goes in ~/.config/characteros/env inside the VM; saving one keeps the others.
set -euo pipefail
repo="$(cd "$(dirname "$0")/.." && pwd)"
limactl shell --workdir "$repo" "${CHARACTEROS_VM:-characteros}" python3 -m chard.connect "$@"
