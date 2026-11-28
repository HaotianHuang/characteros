#!/usr/bin/env python3
"""Runs inside the VM. Executes jobs dropped in bridge/inbox by the host and
writes logs, results and any files the job produced to bridge/outbox/<id>/."""
from __future__ import annotations

import json
import os
import signal
import subprocess
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent


def process_once(inbox: Path, outbox: Path, repo: Path = REPO) -> int:
    done = 0
    for job_file in sorted(inbox.glob("*.json")):
        job = json.loads(job_file.read_text())
        out = outbox / job["id"]
        out.mkdir(parents=True, exist_ok=True)
        job_file.rename(out / "job.json")
        started = time.time()
        env = dict(os.environ, CHARACTEROS_OUT=str(out))
        with (out / "output.log").open("w") as log:
            proc = subprocess.Popen(
                ["bash", "-c", job["cmd"]], cwd=repo, env=env,
                stdout=log, stderr=subprocess.STDOUT, start_new_session=True,
            )
            try:
                code = proc.wait(timeout=job.get("timeout", 120))
            except subprocess.TimeoutExpired:
                os.killpg(proc.pid, signal.SIGKILL)
                proc.wait()
                code = "timeout"
        result = {"exit_code": code, "seconds": round(time.time() - started, 2)}
        tmp = out / "result.json.tmp"
        tmp.write_text(json.dumps(result))
        tmp.rename(out / "result.json")
        done += 1
    return done


if __name__ == "__main__":
    inbox, outbox = REPO / "bridge" / "inbox", REPO / "bridge" / "outbox"
    print(f"bridge agent watching {inbox}", flush=True)
    while True:
        process_once(inbox, outbox)
        time.sleep(0.3)
