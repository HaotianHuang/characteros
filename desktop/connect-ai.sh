#!/usr/bin/env bash
# Run in a terminal from the settings card ("AI key"): connects the characters' minds. TypeSafe's
# Jev first (how the Fox reads what's in front of it), then any AI the person likes for its words.
# Keys are typed at a prompt that does not show them, kept in a file only this account can read,
# and used for nothing but asking those services. What is sent is listed by: python3 -m chard journal
cd "$(dirname "$0")/.." || exit 1
python3 -m chard.connect --config "${CHARACTEROS_FIRST_CONFIG:-${XDG_CONFIG_HOME:-$HOME/.config}}" --restart
echo "  You can close this window."
sleep 4
