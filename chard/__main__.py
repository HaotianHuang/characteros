"""chard: the character daemon.

  python3 -m chard --pack characters/fox install          # choose what the Fox may do
  python3 -m chard --pack characters/fox --pack characters/teacher watch
  python3 -m chard journal                                 # what the characters did
  python3 -m chard journal --seen                          # only what reached the Fox, and what it made of it
  python3 -m chard undo                                    # put back the last thing one moved
  python3 -m chard report                                  # the day, for a grown-up
  python3 -m chard --pack characters/teacher memory show
"""
from __future__ import annotations

import argparse
import faulthandler
import json
import os
import sys
import time
from pathlib import Path

from . import clock, daemon, grants as grants_file, household as households, weekly, who as persons
from .backend import SwayBackend
from .interests import Interests, default_path as default_interests
from .journal import Journal
from .memory import Memory, default_path as default_memory
from .pack import load_pack
from .report import day_report
from .usage import Usage, default_path as default_usage

def site_limits(home, changes):
    """The household's site limits after `SITE=MINUTES` changes, or None if there are none to make."""
    if not changes:
        return None
    limits = dict(home.site_minutes)
    for change in changes:
        site, _, minutes = change.partition("=")
        site = site.strip().lower().removeprefix("www.") if hasattr(str, "removeprefix") else site.strip().lower()
        if int(minutes or 0) > 0:
            limits[site] = int(minutes)
        else:
            limits.pop(site, None)
    return limits


def default_journal():
    state = os.environ.get("XDG_STATE_HOME", os.path.expanduser("~/.local/state"))
    return Path(state) / "characteros" / "journal.jsonl"


def main(argv=None):
    if hasattr(faulthandler, "register"):   # (kill -USR1: where each thread is, into its log; for a hang)
        import signal
        faulthandler.register(signal.SIGUSR1, all_threads=True)
    ap = argparse.ArgumentParser(prog="chard")
    ap.add_argument("--pack", action="append", default=[],
                    help="a character to run; repeat for several on screen at once")
    ap.add_argument("--grants", default=None, help="where the user's permission choices are kept")
    ap.add_argument("--household", default=None,
                    help="who this computer is for (default: /etc/characteros/household.json)")
    ap.add_argument("--journal", default=None)
    ap.add_argument("--memory", default=None, help="where the characters' memory is kept")
    ap.add_argument("--settings", default=None,
                    help="JSON file overriding the packs' default settings")
    ap.add_argument("--dock", default=None,
                    help="JSON list of apps for a dock along the bottom of the screen")
    ap.add_argument("--deny", action="append", default=[], metavar="PERMISSION",
                    help="withhold a permission the packs ask for")
    sub = ap.add_subparsers(dest="command", required=True)
    trig = sub.add_parser("trigger", help="fire one event and exit")
    trig.add_argument("event")
    sub.add_parser("watch", help="watch the desktop and react until stopped")
    mem = sub.add_parser("memory", help="see or erase what the characters remember about you")
    mem.add_argument("action", choices=["show", "forget"])
    inst = sub.add_parser("install", help="choose what a character is allowed to do")
    inst.add_argument("--yes", action="store_true", help="allow everything it asks for")
    log = sub.add_parser("journal", help="what the characters have done, newest last")
    log.add_argument("-n", type=int, default=20)
    log.add_argument("--seen", action="store_true", help="only what reached the Fox (pages, posts, your words, a turn's context) and what it made of each")
    sub.add_parser("undo", help="put back the last thing a character moved")
    daily = sub.add_parser("report", help="the day at this computer in a few plain lines, for a grown-up")
    daily.add_argument("--day", help="YYYY-MM-DD; today if left out")
    daily.add_argument("--week", action="store_true", help="make the grown-up's page for the last seven days")
    house = sub.add_parser("household", help="who this computer is for; bedtime and screen time")
    house.add_argument("action", choices=["show", "set"])
    house.add_argument("--audience", choices=["kid", "grownup"])
    house.add_argument("--bedtime", help="e.g. 20:00; empty to turn off")
    house.add_argument("--wake", help="e.g. 07:00")
    house.add_argument("--daily-minutes", type=int, help="screen time per day; 0 for no limit")
    house.add_argument("--pin", help="a grown-up's 4-digit PIN, to give extra time; empty to remove")
    house.add_argument("--current-pin", default="", help="needed to change anything once a PIN is set")
    house.add_argument("--cloud-for-kids", choices=["on", "off"])
    house.add_argument("--notes-for-kids", choices=["on", "off"])
    house.add_argument("--sound", choices=["on", "off"], help="the characters' little noises")
    house.add_argument("--web", choices=["open", "list"], help="any website, or only the allowed ones")
    house.add_argument("--watch-social", choices=["on", "off"],
                       help="on a child's computer, look out for unkind messages on social sites (on the device)")
    house.add_argument("--site-limit", action="append", metavar="SITE=MINUTES",
                       help="minutes a day on a site, e.g. youtube.com=30 (0 takes the limit off); may be repeated")
    house.add_argument("--homework", help="HH:MM homework time starts each day, or 'off'")
    house.add_argument("--homework-minutes", type=int, help="how long homework time lasts")
    house.add_argument("--homework-sites", help="comma-separated sites allowed during homework")
    house.add_argument("--timezone", help="where the clock is, e.g. Australia/Melbourne")
    house.add_argument("--allowed-sites", help="for --web list: comma-separated sites, e.g. pbskids.org,nasa.gov")
    house.add_argument("--read-aloud", choices=["on", "off"],
                       help="speak their lines in words, for a child who cannot read yet")
    args = ap.parse_args(argv)

    house = households.load(args.household)
    # The settings are the household's; whoever is at the keyboard may be a child or a grown-up.
    home = house.for_person(persons.kind())
    journal = Journal(args.journal or default_journal())
    if args.command == "journal":
        return show_journal(journal, args.n, seen_only=args.seen)
    if args.command == "undo":
        return undo_last(journal)
    if args.command == "report" and args.week:
        from . import children
        everyone = children.rooms("kid" if house.kid else "grownup")
        where = weekly.make_all(everyone) if everyone and len(children.children()) > 1 else weekly.make(journal, args.memory or default_memory())
        print(f"The week is at {where}")
        return 0
    if args.command == "report":
        day = args.day or time.strftime("%Y-%m-%d")
        used = Usage(default_usage()).days.get(day, 0.0) / 60
        print(day_report(journal.read(), used, home, day))
        # ...and what the system and the characters have come to know about this child.
        print("\n".join(Interests(default_interests()).lines()))
        told = Memory(args.memory or default_memory(), "")
        for name, likes in weekly.told_likes(told).items():
            print(f"Told to {name}: they like {', '.join(likes)}.")
        return 0
    if args.command == "household":
        if args.action == "set":
            if home.pin_hash and not home.pin_matches(args.current_pin):
                time.sleep(2)  # no quick guessing
                print("A PIN is set on this computer. Give it with --current-pin to change anything.")
                return 2
            on = {"on": True, "off": False, None: None}
            if args.timezone and not clock.valid(args.timezone):
                print(f"There is no time zone called {args.timezone}.")
                return 2
            home = households.save(args.household, audience=args.audience, bedtime=args.bedtime,
                                   wake=args.wake, daily_minutes=args.daily_minutes,
                                   cloud_for_kids=on[args.cloud_for_kids],
                                   notes_for_kids=on[args.notes_for_kids],
                                   sound=on[args.sound], read_aloud=on[args.read_aloud], web=args.web,
                                   timezone=args.timezone, watch_social=on[args.watch_social],
                                   site_minutes=site_limits(home, args.site_limit),
                                   homework_start=None if args.homework is None else ("" if args.homework == "off" else args.homework),
                                   homework_minutes=args.homework_minutes,
                                   homework_sites=[s.strip().lower() for s in args.homework_sites.split(",") if s.strip()]
                                   if args.homework_sites is not None else None,
                                   allowed_sites=[s.strip().lower() for s in args.allowed_sites.split(",") if s.strip()]
                                   if args.allowed_sites is not None else None,
                                   **({"pin": args.pin} if args.pin is not None else {}))
        print(f"This computer is for a {'child' if home.kid else 'grown-up'}.")
        print(f"Bedtime: {home.bedtime + ' until ' + home.wake if home.bedtime else 'none'}.  "
              f"Screen time a day: {str(home.daily_minutes) + ' minutes' if home.daily_minutes else 'no limit'}.  "
              f"Grown-up PIN: {'set' if home.pin_hash else 'not set'}.")
        if home.kid:
            print(f"AI lines and reading the screen: {'on' if home.cloud_for_kids else 'off'}.  "
                  f"Notes on what they like: {'on' if home.may_learn else 'off'}.")
        if home.allowed() is not None:
            print("Websites: only " + ", ".join(home.allowed()) + ".")
        else:
            print("Websites: any.")
        print(f"Sound: {'on' if home.sound else 'off'}.  "
              f"Lines read aloud: {'on' if home.read_aloud else 'off (creature noises)'}.")
        return 0
    if not args.pack:
        ap.error("--pack is needed for this")

    packs = []
    for path in args.pack:
        try:
            packs.append(load_pack(path))
        except Exception as e:  # one broken or missing pack must not keep the others from starting
            if args.command != "watch":
                raise
            print(f"leaving out {path}: {e}", file=sys.stderr)
    unwelcome = [p for p in packs if not home.welcomes(p)]
    for pack in unwelcome:
        print(f"{pack.name} is for grown-ups and is not started on a child's computer.")
    packs = [p for p in packs if home.welcomes(p)]
    if not packs:
        return 1

    if args.command == "install":
        for pack in packs:
            choice = frozenset(pack.permissions - home.withheld()) if args.yes \
                else grants_file.ask(pack, home)
            grants_file.save(pack.id, choice, args.grants)
            print(f"{pack.name} is installed and may do {len(choice)} of the {len(pack.permissions)} "
                  f"things it asked for.")
        return 0

    overrides = json.loads(Path(args.settings).read_text()) if args.settings else {}
    chosen = grants_file.load(args.grants)
    granted = {p.id: grants_file.allowed(p, chosen, home.withheld(), args.deny) for p in packs}
    memories = {p.id: Memory(args.memory or default_memory() if "memory.keep" in granted[p.id] else None, p.id)
                for p in packs}

    if args.command == "memory":
        for pack in packs:
            memory = memories[pack.id]
            if args.action == "forget":
                print(f"{pack.name} forgot {memory.forget()} moment(s).")
                continue
            for ts, kind, site in memory.moments():
                print(time.strftime("%a %d %b %H:%M", time.localtime(ts)), kind, site or "")
            print(f"{len(memory.moments())} moment(s) remembered by {pack.name}.")
        return 0
    return daemon.run(args, packs, home, journal, granted, memories, overrides, house=house)


SEEN = ("took_in", "routed", "reading_for_a_turn", "noted")


def _judged(judged, most=4):
    """Jev's answers in a few words, the surest first: "private 0.02, their_interest 0.98"."""
    parts = []
    for name, value in (judged or {}).items():
        if isinstance(value, list) and len(value) == 2:
            parts.append(f"{name} {value[0]} ({value[1]:.2f})")
        elif isinstance(value, (int, float)):
            parts.append(f"{name} {value:.2f}")
    return ", ".join(parts[:most]) + (" ..." if len(parts) > most else "")


def seen_line(row):
    """What reached the Fox, in a line a person can read, or None for anything else."""
    a = row["args"]
    if row["action"] == "took_in":
        if a.get("held_them"):
            took = f"took in a post they stayed on: \"{a['held_them'][:60]}\""
        else:
            took = f"took in the page \"{a.get('page', '')[:60]}\""
        kept = "" if a.get("kept", True) else " (not kept)"
        return f"{took} -> {a.get('made_of_it', '?')}{kept}  [Jev {a.get('ms', '?')} ms: {_judged(a.get('judged'))}]"
    if row["action"] == "routed":
        ability = (a.get("judged") or {}).get("ability") or ["?", 0]
        return f"took in your words ({a.get('words', '?')} words) -> wants: {ability[0]} ({ability[1]:.2f})  [Jev {a.get('ms', '?')} ms]"
    if row["action"] == "noted":
        return f"saw what you {a.get('what', '?')} ({a.get('words', '?')} words)"
    if row["action"] == "reading_for_a_turn":
        return "sent to Claude for a turn: " + ", ".join(a.get("took_in") or [])
    return None


def show_journal(journal, count, seen_only=False):
    rows = journal.read()
    if seen_only:
        rows = [r for r in rows if r["action"] in SEEN]
    shown = rows[-count:]
    for row in shown:
        when = time.strftime("%a %H:%M:%S", time.localtime(row["ts"]))
        line = seen_line(row)
        if line is not None:
            print(f"{when}  {row['character']:<10} {line}")
            continue
        what = row["action"].replace("_", " ")
        detail = ", ".join(f"{k}={v}" for k, v in row["args"].items()
                           if k not in ("sent_to_cloud", "screenshot") and v is not None)
        if "sent_to_cloud" in row["args"]:
            detail = (detail + " " if detail else "") + "(sent to the AI service; see the journal file)"
        print(f"{when}  {row['character']:<10} {'' if row['allowed'] else 'REFUSED: '}{what}  {detail}")
    print(f"{len(shown)} of {len(journal.read())} entries{' (what reached the Fox)' if seen_only else ''}. The full journal is {journal.path}.")
    return 0


def undo_last(journal):
    row = journal.last_undoable()
    if row is None:
        print("Nothing to undo.")
        return 1
    undo = row["undo"]
    if "move_window" in undo:
        try:
            SwayBackend().move(undo["move_window"], *undo["to"])
        except (RuntimeError, OSError, KeyError) as e:
            print(f"Could not put that window back: {e}")
            return 1
        journal.record("user", "undo", {"of": row["ts"], "what": row["action"], "by": row["character"]}, True)
        print(f"Put the window back where it was before {row['character']} moved it.")
        return 0
    print(f"Don't know how to undo {row['action']}.")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
