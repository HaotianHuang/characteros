#!/usr/bin/env python3
"""The Fox's context, for another AI on this Mac: a local MCP server (stdio, Python's own library only).

Add it to Claude Code with:
    claude mcp add characteros -- python3 /path/to/characteros/mac/context-mcp.py
(or to any MCP client as a stdio server). It only reads, and only what the memory page shows:
what the Fox took in over a span, one moment rebuilt, a search of its library, its model of you,
and what is in front of you in the browser now. It asks the VM (live mode's folder while live mode
runs, else the VM's own) through limactl, as vm/context.sh does. Nothing is sent anywhere by it;
what the client then does with it is the client's.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
VM = os.environ.get("CHARACTEROS_VM", "characteros")
VERSION = "2025-06-18"

TOOLS = [
    {"name": "fox_context", "description": "What the Fox (CharacterOS's companion) took in over a span: what they read, what held "
                                          "them, what they searched for and asked, its model of them and what it made of each night. Markdown.",
     "inputSchema": {"type": "object", "properties": {
         "span": {"type": "string", "enum": ["hour", "day", "week", "all"], "description": "how far back (default: day)"},
         "brief": {"type": "boolean", "description": "leave out exactly what was sent to the AI with each question (default: true)"}}}},
    {"name": "fox_moment", "description": "One moment rebuilt: what was on their screen in the browser then, and what happened in "
                                         "the ten minutes before and five after. Markdown.",
     "inputSchema": {"type": "object", "properties": {"at": {"type": "string", "description": '"20:15", "8pm", "yesterday 20:15" or "30m ago"'}},
                     "required": ["at"]}},
    {"name": "fox_search", "description": "Search what the Fox keeps of what they read, wrote, were held by and searched for, "
                                         "on any day: the best passages, with where and when.",
     "inputSchema": {"type": "object", "properties": {"query": {"type": "string"}, "most": {"type": "integer", "minimum": 1, "maximum": 10}},
                     "required": ["query"]}},
    {"name": "fox_model", "description": "The Fox's model of them, thought over night by night, and lines they wrote themselves.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "fox_now", "description": "What is in front of them in the browser right now (nothing if the browser is not in front).",
     "inputSchema": {"type": "object", "properties": {}}},
]


def ask_the_vm(tool, args):
    script = (f"cd {json.dumps(str(REPO))} && state=/tmp/characteros-live-state/characteros; "
              "[ -d \"$state\" ] || state=\"$HOME/.local/state/characteros\"; "
              f"python3 -m chard.context --tool {json.dumps(tool)} --args {json.dumps(json.dumps(args))} --state \"$state\"")
    try:
        done = subprocess.run(["limactl", "shell", VM, "bash", "-c", script], capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError) as e:
        return f"The VM could not be asked: {e}", True
    if done.returncode != 0:
        return f"The VM could not answer: {done.stderr.strip()[-400:]}", True
    return done.stdout, False


def reply(message, ask=ask_the_vm):
    """The answer to one JSON-RPC message, or None (a notification)."""
    method, rid = message.get("method"), message.get("id")
    if rid is None:
        return None
    if method == "initialize":
        asked = (message.get("params") or {}).get("protocolVersion") or VERSION
        result = {"protocolVersion": asked, "capabilities": {"tools": {}},
                  "serverInfo": {"name": "characteros", "version": "1.0"},
                  "instructions": "The Fox's context from CharacterOS: what this person read, was held by, searched for and asked "
                                  "about, by span or moment, plus its model of them. Read-only."}
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": TOOLS}
    elif method == "tools/call":
        params = message.get("params") or {}
        name, args = params.get("name"), params.get("arguments") or {}
        if name not in {t["name"] for t in TOOLS}:
            return {"jsonrpc": "2.0", "id": rid, "error": {"code": -32602, "message": f"no tool {name}"}}
        text, failed = ask(name, args)
        result = {"content": [{"type": "text", "text": text}], "isError": failed}
    else:
        return {"jsonrpc": "2.0", "id": rid, "error": {"code": -32601, "message": f"no method {method}"}}
    return {"jsonrpc": "2.0", "id": rid, "result": result}


def main(stdin=sys.stdin, stdout=sys.stdout, ask=ask_the_vm):
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except ValueError:
            stdout.write(json.dumps({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "not JSON"}}) + "\n")
            stdout.flush()
            continue
        answer = reply(message, ask) if isinstance(message, dict) else None
        if answer is not None:
            stdout.write(json.dumps(answer) + "\n")
            stdout.flush()


if __name__ == "__main__":
    main()
