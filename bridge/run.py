#!/usr/bin/env python3
"""Runs on the host. Sends one command to the VM through the shared folder,
waits for it, prints its log, and exits with its exit code.

  python3 bridge/run.py -- python3 tests/vm/first_trick.py
"""
from __future__ import annotations

import argparse
import json
import shlex
import sys
import time
import uuid
from pathlib import Path

BRIDGE = Path(__file__).resolve().parent


def submit(cmd: str, timeout: int = 120, bridge: Path = BRIDGE) -> Path:
    job_id = time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6]
    tmp = bridge / "inbox" / f"{job_id}.tmp"
    tmp.write_text(json.dumps({"id": job_id, "cmd": cmd, "timeout": timeout}))
    tmp.rename(bridge / "inbox" / f"{job_id}.json")
    return bridge / "outbox" / job_id


def wait(out: Path, timeout: int) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if (out / "result.json").exists():
            return json.loads((out / "result.json").read_text())
        time.sleep(0.2)
    return {"exit_code": "no-reply", "seconds": timeout}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--timeout", type=int, default=120)
    ap.add_argument("cmd", nargs="+")
    args = ap.parse_args()
    out = submit(shlex.join(args.cmd), args.timeout)
    result = wait(out, args.timeout + 15)
    log = out / "output.log"
    if log.exists():
        sys.stdout.write(log.read_text())
    print(f"--- {result} · files in {out}")
    if result["exit_code"] == "no-reply":
        print("No reply from the VM. Is bridge/agent.py running there?")
    sys.exit(result["exit_code"] if isinstance(result["exit_code"], int) else 1)
