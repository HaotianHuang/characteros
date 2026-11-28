#!/usr/bin/env python3
"""Try Jev (TypeSafe AI's decision model) from inside the VM, with made-up pages, and time it.

    limactl shell characteros python3 vm/try-jev.py            # the standard probe
    limactl shell characteros python3 vm/try-jev.py <file.json> # send one saved request body

The key is taken from TYPESAFE_API_KEY, or the one vm/set-key.sh saved. Nothing personal is sent:
only the invented page below.
"""
import http.client, json, os, sys, time
from pathlib import Path


def key():
    if os.environ.get("TYPESAFE_API_KEY"):
        return os.environ["TYPESAFE_API_KEY"]
    for line in (Path.home() / ".config/characteros/env").read_text().splitlines():
        name, _, value = line.partition("=")
        if name == "TYPESAFE_API_KEY":
            return value
    sys.exit("No TYPESAFE_API_KEY: run ./vm/set-key.sh typesafe on the Mac.")


conn = http.client.HTTPSConnection("api.typesafe.ai", timeout=10)


def ask(body):
    t = time.monotonic()
    conn.request("POST", "/v1/systemone", json.dumps(body),
                 {"Authorization": f"Bearer {key()}", "Content-Type": "application/json"})
    r = conn.getresponse()
    data = r.read()
    ms = (time.monotonic() - t) * 1000
    if r.status != 200:
        print(r.status, data[:600].decode(errors="replace"))
        return None, ms
    return json.loads(data), ms


PAGE = {
    "event": "A new tab was opened and finished loading.",
    "page": {
        "title": "Rust ownership and borrowing explained - The Rust Book",
        "url": "https://doc.rust-lang.org/book/ch04-01-what-is-ownership.html",
        "excerpt": "Ownership is a set of rules that govern how a Rust program manages memory. "
                   "Each value in Rust has an owner. There can only be one owner at a time. "
                   "When the owner goes out of scope, the value will be dropped.",
    },
    "person": {"said_they_are_working_on": "learning Rust for a new job",
               "seconds_on_this_page": 4, "typing": False},
    "fox": {"seconds_since_it_last_spoke": 1800},
}

QUESTIONS = {
    "kind": {"type": "choice", "instructions": "What is the person doing on `page`?",
             "criteria": {"reading_to_learn": "Reading an article, documentation or tutorial to understand something.",
                          "writing": "Writing or editing their own text, code or document.",
                          "watching": "Watching a video or stream.",
                          "shopping": "Looking at products or prices.",
                          "socialising": "Reading or writing messages, posts or comments with other people.",
                          "admin": "Doing a chore: forms, settings, email triage, bills, bookings."}},
    "on_goal": {"type": "noul", "instructions": "Is `page` about what the person said they are working on?"},
    "distraction": {"type": "noul", "instructions": "Is `page` entertainment unrelated to work or study?"},
    "interest": {"type": "score", "instructions": "How interesting would a curious, well-read friend find `page`?",
                 "criteria": ["Routine: nothing a friend would remark on.",
                              "Mildly interesting: a friend might glance over.",
                              "Interesting: a friend would want to say something about it.",
                              "Fascinating: a friend would lean in at once."]},
    "focus": {"type": "choice", "instructions": "Which part of `page` would a reader look at first?",
              "criteria": {"title": "The page title.", "excerpt": "The opening text of the page.",
                           "address": "The web address."}},
}


def main():
    if len(sys.argv) > 1:
        out, ms = ask(json.loads(Path(sys.argv[1]).read_text()))
        print(f"{ms:.0f} ms"); print(json.dumps(out, indent=1))
        return
    body = {"model": "jev-latest", "state": PAGE, "questions": QUESTIONS}
    for i in range(4):
        out, ms = ask(body)
        print(f"call {i + 1}: {ms:.0f} ms", "(cold: new connection)" if i == 0 else "")
    print(json.dumps(out, indent=1))
    one = {"model": "jev-latest", "state": PAGE, "questions": {"on_goal": QUESTIONS["on_goal"]}}
    for i in range(3):
        _, ms = ask(one)
        print(f"one question: {ms:.0f} ms")


if __name__ == "__main__":
    main()
