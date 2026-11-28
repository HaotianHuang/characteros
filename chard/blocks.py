"""Site blocks, as the daemon sees them. The root helper does the actual work."""
from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

from . import blockhelper


class SudoBlocker:
    def __init__(self, hosts=blockhelper.HOSTS):
        self.hosts = hosts

    def block(self, domain: str, seconds: int) -> int:
        """Returns the seconds actually granted, which the user's limit may have shortened."""
        done = subprocess.run(
            ["sudo", "-n", sys.executable, str(Path(blockhelper.__file__).resolve()),
             "block", domain, str(int(seconds))],
            check=True, capture_output=True, text=True,
        )
        return json.loads(done.stdout)["seconds"]

    def seconds_left(self, host: str) -> int:
        try:
            text = Path(self.hosts).read_text()
        except OSError:
            return 0
        return blockhelper.seconds_left(host, blockhelper.parse_blocks(text), time.time())


class FakeBlocker:
    def __init__(self, clock=time.time, max_minutes=60):
        self.blocks = {}
        self.clock = clock
        self.max_minutes = max_minutes

    def block(self, domain, seconds):
        seconds = blockhelper.clamp(seconds, self.max_minutes)
        self.blocks[domain] = self.clock() + seconds
        return seconds

    def seconds_left(self, host):
        return blockhelper.seconds_left(host, self.blocks, self.clock())
