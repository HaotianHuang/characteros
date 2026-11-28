#!/usr/bin/env bash
# Run on the Mac: stores an API key inside the VM for the character's brain. The key is
# typed at a hidden prompt and never touches this repo.
#   ./vm/set-key.sh            the Anthropic key (Claude: what the Fox says)
#   ./vm/set-key.sh typesafe   the TypeSafe AI key (Jev: the Fox's quick decisions)
# Each key is its own line of ~/.config/characteros/env; saving one keeps the others.
set -euo pipefail
case "${1:-anthropic}" in
  anthropic) var=ANTHROPIC_API_KEY; label=Anthropic ;;
  typesafe)  var=TYPESAFE_API_KEY;  label="TypeSafe AI" ;;
  *) echo "usage: $0 [anthropic|typesafe]" >&2; exit 2 ;;
esac
limactl shell "${CHARACTEROS_VM:-characteros}" bash -c "
  read -rsp 'Paste your $label API key and press Enter (it will not be shown): ' key; echo
  [ -n \"\$key\" ] || { echo 'Nothing entered; no change.'; exit 1; }
  umask 077; mkdir -p ~/.config/characteros
  saved=~/.config/characteros/env
  { grep -v '^$var=' \"\$saved\" 2>/dev/null || true; printf '%s=%s\n' $var \"\$key\"; } > \"\$saved.new\"
  mv \"\$saved.new\" \"\$saved\"
  echo 'Saved inside the VM at ~/.config/characteros/env (readable only by you; any other keys there kept).'"
