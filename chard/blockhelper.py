#!/usr/bin/env python3
"""Root helper that blocks sites for a limited time by editing /etc/hosts.

  blockhelper.py block DOMAIN SECONDS | unblock DOMAIN | expire | list

Every block carries its end time in the file itself and a timer removes it, so a
block cannot outlive its time even if the daemon dies. The longest block allowed
is set by the user in /etc/characteros/limits.json, not by any character.

In the dev VM the daemon runs this from the repo with sudo. In the OS image it
must be installed root-owned, outside anything a character can write to.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time

HOSTS = "/etc/hosts"
LIMITS = "/etc/characteros/limits.json"
DEFAULT_MAX_MINUTES = 60
BEGIN, END = "# >>> characteros blocks >>>", "# <<< characteros blocks <<<"
DOMAIN = re.compile(r"^(?=.{1,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,}$")
ENTRY = re.compile(r"^0\.0\.0\.0 (\S+) .*# until=(\d+)$")


def parse_blocks(text: str) -> dict:
    """domain -> end time (epoch seconds), read from the managed section."""
    blocks, inside = {}, False
    for line in text.splitlines():
        if line == BEGIN:
            inside = True
        elif line == END:
            inside = False
        elif inside:
            m = ENTRY.match(line)
            if m:
                blocks[m.group(1)] = int(m.group(2))
    return blocks


def render(text: str, blocks: dict, now: float) -> str:
    """The hosts file with its managed section replaced by the unexpired blocks."""
    kept, inside = [], False
    for line in text.splitlines():
        if line == BEGIN:
            inside = True
        elif line == END:
            inside = False
        elif not inside:
            kept.append(line)
    while kept and not kept[-1].strip():
        kept.pop()
    live = {d: until for d, until in sorted(blocks.items()) if until > now}
    if live:
        kept.append(BEGIN)
        for domain, until in live.items():
            for address in ("0.0.0.0", "::"):
                kept.append(f"{address} {domain} www.{domain} # until={until}")
        kept.append(END)
    return "\n".join(kept) + "\n"


def clamp(seconds: int, max_minutes: int) -> int:
    return max(1, min(int(seconds), max_minutes * 60))


def seconds_left(host: str, blocks: dict, now: float) -> int:
    for domain, until in blocks.items():
        if host == domain or host.endswith("." + domain):
            return max(0, int(until - now))
    return 0


def _max_minutes() -> int:
    try:
        with open(LIMITS) as f:
            return int(json.load(f)["max_block_minutes"])
    except (OSError, ValueError, KeyError):
        return DEFAULT_MAX_MINUTES


def _write(blocks: dict) -> None:
    with open(HOSTS) as f:
        text = f.read()
    tmp = HOSTS + ".characteros"
    with open(tmp, "w") as f:
        f.write(render(text, blocks, time.time()))
    os.chmod(tmp, 0o644)
    os.replace(tmp, HOSTS)
    subprocess.run(["resolvectl", "flush-caches"], capture_output=True)


def main(argv) -> int:
    command = argv[0] if argv else ""
    with open(HOSTS) as f:
        blocks = parse_blocks(f.read())
    if command == "list":
        print(json.dumps(blocks))
        return 0
    if command == "expire":
        _write(blocks)
        return 0
    if command in ("block", "unblock") and len(argv) >= 2 and DOMAIN.match(argv[1]):
        domain = argv[1]
        if command == "unblock":
            blocks.pop(domain, None)
            _write(blocks)
            return 0
        seconds = clamp(int(argv[2]), _max_minutes())
        blocks[domain] = max(blocks.get(domain, 0), int(time.time()) + seconds)
        _write(blocks)
        subprocess.run(["systemd-run", "--quiet", f"--on-active={seconds + 1}",
                        sys.executable, os.path.abspath(__file__), "expire"], check=True)
        print(json.dumps({"domain": domain, "seconds": seconds}))
        return 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
