#!/usr/bin/env bash
# Run in a terminal from the settings card ("AI key"): gives the characters their brain.
# The key is typed at a prompt that does not show it, kept in a file only this account can
# read, and used for nothing but asking the AI service for what a character says.
config="${CHARACTEROS_FIRST_CONFIG:-${XDG_CONFIG_HOME:-$HOME/.config}}/characteros"
echo
echo "  The Owl thinks with an AI service (Anthropic's Claude). It needs a key of yours."
echo "  You can make one at console.anthropic.com. What it sends is listed by:"
echo "      python3 -m chard journal"
echo
if grep -q '^ANTHROPIC_API_KEY=' "$config/env" 2>/dev/null; then
  echo "  A key is already saved. Enter a new one to replace it, or just press Enter to keep it."
fi
read -rsp "  Paste the key and press Enter (it will not be shown): " key; echo
if [ -z "$key" ]; then
  echo "  Nothing entered; nothing changed."
else
  umask 077; mkdir -p "$config"
  # Only this key's line is replaced: any other key saved there (TypeSafe's) is kept.
  { grep -v '^ANTHROPIC_API_KEY=' "$config/env" 2>/dev/null || true
    printf 'ANTHROPIC_API_KEY=%s\n' "$key"; } > "$config/env.new"
  mv "$config/env.new" "$config/env"
  echo "  Saved. Waking the characters up again..."
  pkill -f 'python3 -m [c]hard'
fi
echo "  You can close this window."
sleep 4
