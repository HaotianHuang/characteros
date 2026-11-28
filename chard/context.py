"""What the Fox took in over a stretch of time, as one Markdown page to copy.

Everything here is already kept on this computer: the journal of what each character did
(and, for every question, exactly what was sent to the AI service to think about it), the
notebook, the library, what it noticed you like, where the time went, today's goal. This
puts a span of it (the past hour, day, week, or all of it) on one page, in order, so that
it can be pasted into another AI as context, or read to judge how much of what happened the
Fox actually picked up.

  python3 -m chard.context hour|day|week|all [--brief] [--state DIR]

prints it; the page of what they remember has a button for each span that copies it.
Nothing new is written down to make it, and nothing leaves the computer unless you paste it.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
import sys
import time
from pathlib import Path

SPANS = {"hour": ("the past hour", 3600), "day": ("the past 24 hours", 86400),
         "week": ("the past week", 7 * 86400), "all": ("all time", None)}
WHO = {"fox": "The Fox", "sage": "The Owl", "user": "You"}
NOTEBOOK = {"read": "You read", "letter": "It wrote you a letter", "found": "It looked something up for you",
            "night": "In the night", "you": "You said", "owl": "It said"}
APPS = {"web": "the browser", "write": "Write", "files": "Files", "draw": "Draw", "learn": "the learning games",
        "notebook": "the notebook", "settings": "Settings"}
SHOWN_BY = {"look_up", "point", "open", "look", "answer", "done", "say", "wait", ""}   # (said by lines of their own)
OURS = ("memory.localhost", "What they remember", "What the Fox is following")   # (its own pages are not your reading)
GIVEN_MOST = 3200   # letters of what was sent for one question (the page's words are the bulk of it)


def state_dir() -> Path:
    state = os.environ.get("XDG_STATE_HOME", os.path.expanduser("~/.local/state"))
    return Path(state) / "characteros"


def _clock(ts) -> str:
    return time.strftime("%H:%M", time.localtime(ts))


def _day(ts) -> str:
    return time.strftime("%A %-d %B %Y", time.localtime(ts))


def _quote(text, most=600) -> str:
    text = " ".join(str(text).split())
    return "“" + (text if len(text) <= most else text[:most].rstrip() + "…") + "”"


def _said(reply) -> str:
    """What a model's reply said aloud ({"say": ...}), or the reply itself when it is plain words."""
    if isinstance(reply, dict):
        return str(reply.get("say") or "")
    try:
        found = json.loads(reply)
    except (TypeError, ValueError):
        return str(reply or "")
    return str(found.get("say") or "") if isinstance(found, dict) else str(reply)


def _trim(value, most=700, items=10):
    """What was sent, made shorter to read: long words cut, long lists cut to their first few."""
    if isinstance(value, str):
        value = " ".join(value.split())
        return value if len(value) <= most else value[:most].rstrip() + "…"
    if isinstance(value, list):
        kept = [_trim(v, most, items) for v in value[:items]]
        return kept + [f"(and {len(value) - items} more)"] if len(value) > items else kept
    if isinstance(value, dict):
        return {k: _trim(v, most, items) for k, v in value.items() if v not in (None, "", [], {})}
    return value


def _given(observed) -> str:
    text = json.dumps(_trim(observed), ensure_ascii=False, indent=1)
    while len(text) > GIVEN_MOST and len(text) > 400:   # (tighter each time, till it fits)
        observed = _trim(observed, most=max(80, len(text) // 12), items=6)
        text = json.dumps(observed, ensure_ascii=False, indent=1)
        if len(text) > GIVEN_MOST:
            text = text[:GIVEN_MOST] + "\n…"
            break
    return text


# ---- reading what is kept ---------------------------------------------------

def _jsonl(path: Path) -> list:
    if not path.exists():
        return []
    rows = []
    for line in path.read_text(errors="replace").splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict) and isinstance(row.get("ts"), (int, float)):
            rows.append(row)
    return rows


def _json(path: Path, default):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return default


def _sql(path: Path, query: str, args=()) -> list:
    if not path.exists():
        return []
    try:
        db = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5)
        try:
            return db.execute(query, args).fetchall()
        finally:
            db.close()
    except sqlite3.Error:
        return []


# ---- the questions, each with what it did and what it had before it ------------

def turns(journal: list) -> list:
    """Each question asked of a character, in order: {ts, who, what, mode, first, said, did, given, took_in}."""
    found, turn = [], None
    for row in journal:
        who, action, args = row.get("character"), row.get("action"), row.get("args") or {}
        if action == "pilot_job":
            turn = {"ts": row["ts"], "who": who, "what": str(args.get("what", "")), "mode": args.get("mode", ""),
                    "first": "", "said": [], "did": [], "given": None, "took_in": [], "looked": False}
            found.append(turn)
            continue
        if turn is None or who != turn["who"]:
            continue
        sent = (args.get("sent_to_cloud") or {}).get("observed") if isinstance(args.get("sent_to_cloud"), dict) else None
        if action == "first_word":
            turn["first"] = _said(args.get("reply")) if args.get("spoke") else ""
            turn["given"] = sent if sent is not None else turn["given"]
        elif action == "pilot_think" and turn["given"] is None and sent is not None:
            turn["given"] = sent
        elif action == "reading_for_a_turn":
            turn["took_in"] = list(args.get("took_in") or [])
        elif action == "turn_step":
            if args.get("say") and args["say"] not in turn["said"]:
                turn["said"].append(str(args["say"]))
            if str(args.get("do") or "") not in SHOWN_BY:
                turn["did"].append("did: " + str(args["do"]).replace("_", " "))
        elif action == "pilot_looks":
            turn["looked"] = True
        elif action == "open_page" and args.get("address"):
            turn["did"].append("opened " + str(args["address"]))
        elif action == "den_go" and args.get("question"):
            turn["did"].append("looked up " + _quote(args["question"], 200))
        elif action == "lead" and args.get("to"):
            turn["did"].append("pointed at " + _quote(args["to"], 160))
        elif action == "pilot_finished":
            if args.get("why") and args["why"] not in turn["said"]:
                turn["said"].append(str(args["why"]))
            turn = None
    return found


def happenings(journal: list) -> list:
    """Other things worth a line in the story, (ts, line), apart from the questions."""
    lines, last_page = [], None
    for row in journal:
        who, action, args, ts = row.get("character"), row.get("action"), row.get("args") or {}, row["ts"]
        name = WHO.get(who, str(who).capitalize())
        if action == "took_in" and args.get("page"):
            page = (args["page"], args.get("made_of_it", ""), args.get("held_them", ""))
            if page != last_page:   # (it takes a page in again every little while: once is enough here)
                last_page = page
                host = f" ({args['host']})" if args.get("host") else ""
                held = f", what held you there: {_quote(args['held_them'], 300)}" if args.get("held_them") else ""
                lines.append((ts, f"On **{args['page']}**{host}{held}; the Fox made of it: {args.get('made_of_it') or 'nothing'}"))
        elif action == "think_result" and args.get("sent") and args.get("reply"):
            lines.append((ts, f"{name}, of its own accord: {_quote(_said(args['reply']))}"))
        elif action == "goal_set" and args.get("what"):
            lines.append((ts, f"You set a goal: {_quote(args['what'])}"))
        elif action == "together_plan" and args.get("part"):
            told = (args.get("sent_to_cloud") or {}).get("they_said", "")
            lines.append((ts, f"You asked to write together ({_quote(told, 200)}); the Fox took the part: {_quote(args['part'], 200)}"))
        elif action == "together_wrote":
            lines.append((ts, f"The Fox wrote {args.get('letters', 0)} letters of its part"))
        elif action == "wrote_line":
            lines.append((ts, f"The Fox wrote a line ({args.get('letters', 0)} letters) in {args.get('window', 'a window')}"))
        elif action == "margin_note" and args.get("page"):
            lines.append((ts, f"You wrote a note in the margin of **{args['page']}**" if args.get("who") == "you" else
                          f"The Fox pencilled a note in the margin of **{args['page']}**" if args.get("who") else
                          f"A note from another day came up in the margin of **{args['page']}**"))
        elif action == "margin_closed":
            lines.append((ts, "You closed the note in the margin"))
        elif action == "launch" and who == "user" and args.get("app"):
            lines.append((ts, f"You opened {APPS.get(args['app'], args['app'])}"))
        elif action in ("shooting_star", "sunrise"):
            lines.append((ts, "A shooting star" + (" (the Fox saw it)" if args.get("seen") else "") if action == "shooting_star"
                          else "The sun came up"))
        elif action == "saw_here" and args.get("saw"):
            lines.append((ts, f"The Fox looked at the pictures in a post that held you ({_quote(args.get('what', ''), 120)}), "
                              f"on this computer, and saw: {_quote(args['saw'], 260)}"))
        elif action in ("gaze_on", "gaze_off"):
            lines.append((ts, "The Mac's camera began following where your eyes were" if action == "gaze_on" else
                              "The Mac's camera stopped following your eyes"))
        elif action == "remind" and args:
            lines.append((ts, f"The Fox reminded you: {_quote(args.get('what', ''), 200)}"))
    return lines


# ---- the page ----------------------------------------------------------------------

def _story(journal: list, notebook: list):
    """(the questions asked, the story in order: [(ts, line)]) from the journal and the notebook."""
    asked = [t for t in turns(journal) if t["what"]]
    story = happenings(journal)
    plain = lambda text: " ".join(str(text).split()).lower()   # noqa: E731
    spoken = [plain(s) for t in asked for s in t["said"] + [t["first"], t["what"]] if len(plain(s)) >= 8]
    for r in notebook:
        if r.get("kind") in ("you", "owl") and any(s in plain(r["text"]) for s in spoken):
            continue   # (already there, as a question and its answer)
        about = f" (about **{r['about']}**)" if r.get("about") else ""
        where = f" <{r['url']}>" if r.get("url") and r.get("kind") == "read" else ""
        if r.get("kind") == "night":
            dreamt = [w for w in r.get("dreamt") or [] if w]
            text = " ".join(x for x in ("" if r["text"] == "\u2026" else r["text"],
                                        "It dreamt of " + ", ".join(dreamt) + "." if dreamt else "") if x)
            if not text:
                continue
            text = _quote(text, 1200)
        else:
            text = f"**{r['text']}**" if r.get("kind") == "read" else _quote(r["text"], 1200)
        story.append((r["ts"], f"{NOTEBOOK.get(r.get('kind'), r.get('kind'))}: {text}{where}{about}"))
    for t in asked:
        lines = [f"You asked {WHO.get(t['who'], t['who']).replace('The ', 'the ')}: {_quote(t['what'])}"]
        if t["first"]:
            lines.append(f"  - at once: {_quote(t['first'])}")
        lines += [f"  - then: {_quote(s)}" for s in t["said"] if s != t["first"]]
        lines += [f"  - it {d}" for d in t["did"]]
        if t["looked"]:
            lines.append("  - it looked at the screen")
        story.append((t["ts"], "\n".join(lines)))
    story.sort(key=lambda x: x[0])
    return asked, story


def export(span: str = "day", state=None, now=None, brief: bool = False, thoughts: bool = True) -> str:
    """The span ("hour", "day", "week", "all") as Markdown. Without `thoughts`, only what happened: not
    the model of them nor what each night made of the day (the night itself reads it so, and is scored on it)."""
    title, seconds = SPANS.get(span, SPANS["day"])
    state = Path(state) if state else state_dir()
    now = time.time() if now is None else now
    since = now - seconds if seconds else 0.0
    within = lambda ts: since <= ts <= now   # noqa: E731

    journal = [r for r in _jsonl(state / "journal.jsonl") if within(r["ts"])]
    notebook = [r for r in _jsonl(state / "notebook.jsonl") if within(r["ts"]) and r.get("text")]
    asked, story = _story(journal, notebook)
    library = _sql(state / "library.db", "SELECT t.kind, t.title, t.source, t.first, t.last, t.times, "
                   "CASE WHEN t.kind IN ('held', 'searched') THEN w.body ELSE '' END FROM texts t LEFT JOIN words w ON w.rowid = t.id "
                   "WHERE t.last >= ? AND t.last <= ? ORDER BY t.last DESC LIMIT 300", (since, now))
    notes = _sql(state / "memory.db", "SELECT ts, character, text FROM notes ORDER BY ts", ())
    interests = (_json(state / "interests.json", {}) or {}).get("days", {})
    days = sorted(d for d in interests if d >= time.strftime("%Y-%m-%d", time.localtime(since or 0)))
    goal = _json(state / "goal.json", None)

    out = [f"# What the Fox took in: {title}", "",
           f"From {_day(since) + ' ' + _clock(since) if seconds else 'the beginning'} to {_day(now)} {_clock(now)}, "
           f"from what CharacterOS keeps on this computer: the journal of what the characters did and what was sent "
           f"to the AI each time, the notebook, the library and what they noticed.", ""]

    sites = {}
    for d in days:
        for name, s in {**interests[d].get("apps", {}), **interests[d].get("sites", {})}.items():
            if name not in OURS:
                sites[name] = sites.get(name, 0) + s
    out += ["## In short", "",
            f"- {len(asked)} question{'s' if len(asked) != 1 else ''} asked; "
            f"{sum(1 for r in notebook if r.get('kind') == 'read')} pages read into the notebook; "
            f"{len(library)} pages and writings in its library from this time."]
    if goal and goal.get("what") and (not seconds or goal.get("since", 0) >= since):
        out.append(f"- Your goal: {_quote(goal['what'])} (since {_clock(goal.get('since', now))})")
    busy = sorted(((n, s) for n, s in sites.items() if s >= 60), key=lambda kv: -kv[1])[:12]
    if busy:
        out.append("- Where the time went" + (" (whole days)" if seconds and seconds < 86400 * 2 else "") + ": "
                   + ", ".join(f"{n} {round(s / 60)} min" for n, s in busy))
    topics = [t for d in days for t in interests[d].get("topics", []) if t not in OURS]
    if topics:
        out.append("- What you have been looking into: " + "; ".join(dict.fromkeys(topics)))
    out.append("")

    known = [(ts, who, text) for ts, who, text in notes if within(ts) or not seconds]
    if known:
        out += ["## What it knows about you", ""]
        out += [f"- {text} ({WHO.get(who, who)}, {_clock(ts)} {time.strftime('%-d %b', time.localtime(ts))})" for ts, who, text in known]
        out.append("")

    model = [ln for ln in (_json(state / "model-of-you.json", {}) or {}).get("lines", []) if isinstance(ln, dict) and ln.get("text")
             and thoughts]
    if model:
        from .digest import ABOUT
        out += ["## Its model of you", "", "Thought over night by night; lines marked (yours) you wrote yourself.", ""]
        for about, heading in ABOUT.items():
            lines = [ln for ln in model if ln.get("about") == about]
            if lines:
                out.append(f"- **{heading}**: " + " / ".join(ln["text"] + (" (yours)" if ln.get("yours") else "") for ln in lines))
        out.append("")
    nights = []
    for path in sorted((state / "digests").glob("*.json")) if (state / "digests").is_dir() and thoughts else []:
        night = _json(path, None)
        if isinstance(night, dict) and within(night.get("at", 0)):
            nights.append(night)
    if nights:
        out += ["## What it made of each night", ""]
        for n in nights:
            out += [f"### {n.get('day', '')}", ""]
            if n.get("morning"):
                out += [n["morning"], ""]
            out += [f"- Worth keeping: {_quote(c.get('claim', ''), 300)} ({c.get('from', '')})" for c in n.get("claims", []) if isinstance(c, dict)]
            out += [f"- {p.get('name', '')}: {p.get('who', '')}; {p.get('why', '')}" for p in n.get("people", []) if isinstance(p, dict)]
            out += [f"- An idea: {i}" for i in n.get("ideas", []) if isinstance(i, str)]
            out += [f"- Against before ({a.get('about', '')}): before, {_quote(a.get('before', ''), 200)}; now, {_quote(a.get('now', ''), 200)}"
                    for a in n.get("against_before", []) if isinstance(a, dict)]
            if n.get("quiz"):
                out += ["", f"Its quiz on the day, answered as it would be the morning after (from its library and its model, no AI): "
                            f"**{round((n.get('score') or 0) * 100)}%**", ""]
                out += [f"- {'✓' if q.get('passed') else '✗'} {_quote(q.get('q', ''), 200)} (needs: {', '.join(q.get('key', []))}"
                        + (f"; found in its {q['found_in']})" if q.get("found_in") else "; not found)") for q in n["quiz"]]
            if n.get("tomorrow"):
                out += ["", "What it guessed of the next day" + (f": {round(n['foresight'] * 100)}% came true" if n.get("foresight") is not None
                                                               else " (not yet known)"), ""]
                out += [f"- {'✓' if t.get('came_true') else '✗' if 'came_true' in t else '·'} {t.get('guess', '')}" for t in n["tomorrow"]]
            out.append("")
        scored = [n["score"] for n in nights if n.get("score") is not None]
        if len(scored) > 1:
            out += [f"Its quiz score night by night: {' → '.join(str(round(x * 100)) + '%' for x in scored)}", ""]

    out += ["## What happened, in order", ""]
    if not story:
        out += ["Nothing was kept from this time.", ""]
    day = None
    for ts, line in story:
        if _day(ts) != day:
            day = _day(ts)
            out += ["", f"### {day}", ""]
        out.append(f"- {_clock(ts)} {line}")
    out.append("")

    if library:
        out += ["## In its library from this time", ""]
        for kind, title_, source, first, last, times, body in library:
            when = f" ({_clock(last)}{', ' + str(times) + ' times' if times and times > 1 else ''})"
            if kind == "held" and body:   # (a post or clip that held them: its own words, and how long)
                out.append(f"- Held you: {_quote(body, 1200)}" + (f" <{source}>" if str(source).startswith("http") else "") + when)
            elif kind == "saw" and body:   # (it looked at the screen to answer: what it found there)
                out.append(f"- {_quote(body, 700)}{when}")
            elif kind == "ahead":   # (an article a post that held them linked to: read by the Fox, not necessarily by them)
                out.append(f"- The Fox read ahead: **{title_}** <{source}>{when}")
            elif kind == "searched":
                out.append(f"- You searched for **{title_}**" + (f" ({body.split(' for: ')[0].replace('they searched ', 'on ')})"
                                                                  if body and " for: " in body else "") + when)
            else:
                what = {"wrote": "You wrote"}.get(kind, "You read")
                link = f" <{source}>" if source and source != title_ and ("://" in source or source.startswith("/")) else ""
                out.append(f"- {what} **{title_ or source}**{link}{when}")
        out.append("")

    if not brief:
        given = [t for t in asked if t["given"] is not None]
        if given:
            out += ["## What it had in front of it each time you asked", "",
                    "Exactly what went to the AI with each question (long passages shortened here).", ""]
            for t in given:
                out += [f"### {_clock(t['ts'])} {_quote(t['what'], 200)}", ""]
                if t["took_in"]:
                    out += ["It took in: " + ", ".join(t["took_in"]), ""]
                out += ["```json", _given(t["given"]), "```", ""]
    return "\n".join(out).replace("\n\n\n", "\n\n").strip() + "\n"


# ---- one moment ----------------------------------------------------------------------

BEFORE, AFTER = 10 * 60, 5 * 60


def moment(at: float, state=None, now=None) -> str:
    """Any moment of the past week rebuilt, as Markdown: what was in front of them in the browser then
    (chard/rewind.py), what happened in the ten minutes before and the five after, and what of it went
    into the library."""
    from .rewind import Rewind
    state = Path(state) if state else state_dir()
    now = time.time() if now is None else now
    at = min(float(at), now)
    rewind = Rewind(state / "rewind.jsonl")
    shot = rewind.at(at)
    out = [f"# What was in front of you at {_clock(at)}, {_day(at)}", "",
           "Rebuilt from what CharacterOS keeps on this computer: what was on the screen in the browser "
           "(kept a week), the journal, the notebook and the library.", "", "## On the screen", ""]
    if shot is None:
        out += ["Nothing was kept from the browser then (it was not in front, or it was a private page, or it was more than a week ago).", ""]
    else:
        down = f", {shot['down']}% of the way down" if shot.get("down") is not None else ""
        link = f" <{shot['url']}>" if shot.get("url") else ""
        out += [f"**{shot.get('title', '')}**{link}{down} (as it was at {_clock(shot['ts'])})", ""]
        if shot.get("eyes"):
            out.append(f"- Your eyes were on: {_quote(shot['eyes'], 400)}")
        if shot.get("pointer"):
            out.append(f"- Under your pointer: {_quote(shot['pointer'], 400)}")
        out += [f"- What had held you there: {_quote(h, 400)}" for h in shot.get("held", [])]
        if shot.get("selected"):
            out.append(f"- You had selected: {_quote(shot['selected'], 400)}")
        if shot.get("seemed"):
            mood, _, why = shot["seemed"].partition(": ")
            out.append(f"- You seemed {mood}" + (f" (you {why})" if why else ""))
        if shot.get("typing"):
            out.append(f"- You were typing: {_quote(shot['typing'], 300)}")
        if shot.get("screen"):
            out += ([""] if out[-1] else []) + ["On the screen:", ""] + [f"> {s}" for s in shot["screen"]]
        out.append("")
    pages = []
    for r in rewind.between(at - BEFORE, at):
        if r.get("title") and (not pages or pages[-1][1] != r["title"]):
            pages.append((r["ts"], r["title"]))
    if len(pages) > 1:
        out += ["## The pages before it", ""] + [f"- {_clock(ts)} {title}" for ts, title in pages] + [""]

    within = lambda ts: at - BEFORE <= ts <= at + AFTER   # noqa: E731
    journal = [r for r in _jsonl(state / "journal.jsonl") if within(r["ts"])]
    notebook = [r for r in _jsonl(state / "notebook.jsonl") if within(r["ts"]) and r.get("text")]
    _, story = _story(journal, notebook)
    for heading, part in (("## In the ten minutes before", [s for s in story if s[0] <= at]),
                          ("## In the five minutes after", [s for s in story if s[0] > at])):
        out += [heading, ""] + ([f"- {_clock(ts)} {line}" for ts, line in part] or ["Nothing kept."]) + [""]
    library = _sql(state / "library.db", "SELECT t.kind, t.title, t.source, w.body FROM texts t LEFT JOIN words w ON w.rowid = t.id "
                   "WHERE t.last >= ? AND t.last <= ? ORDER BY t.last", (at - BEFORE, at + AFTER))
    if library:
        out += ["## Kept in the library then", ""]
        for kind, title, source, body in library:
            link = f" <{source}>" if str(source).startswith("http") else ""
            out.append(f"- Held you: {_quote(body, 600)}{link}" if kind == "held" and body else
                       f"- You searched for **{title}**" if kind == "searched" else f"- {kind.capitalize()}: **{title}**{link}")
        out.append("")
    return "\n".join(out).rstrip() + "\n"


def when(said: str, now=None) -> float | None:
    """A moment from words: "20:15", "8:15pm", "yesterday 20:15", "-30m", "2h ago", or seconds since 1970."""
    now = time.time() if now is None else now
    said = " ".join(str(said or "").lower().split())
    if not said:
        return None
    if re.fullmatch(r"\d{9,11}(\.\d+)?", said):
        return float(said)
    ago = re.fullmatch(r"-?(\d+)\s*(m|min|mins|minutes?|h|hours?)( ago)?", said)
    if ago:
        return now - int(ago.group(1)) * (3600 if ago.group(2).startswith("h") else 60)
    yesterday = said.startswith("yesterday")
    clock = re.search(r"(\d{1,2})(?::(\d\d))?\s*(am|pm)?$", said)
    if not clock:
        return None
    hour, minute, half = int(clock.group(1)), int(clock.group(2) or 0), clock.group(3)
    if half == "pm" and hour < 12:
        hour += 12
    if half == "am" and hour == 12:
        hour = 0
    if hour > 23 or minute > 59:
        return None
    day = time.localtime(now - (86400 if yesterday else 0))
    stamp = time.mktime((day.tm_year, day.tm_mon, day.tm_mday, hour, minute, 0, 0, 0, -1))
    return stamp - 86400 if stamp > now and not yesterday else stamp


def answer(tool: str, args: dict, state=None) -> str:
    """One question from outside (mac/context-mcp.py, for another AI), as text: the same things the
    memory page shows, and nothing more."""
    state = Path(state) if state else state_dir()
    if tool == "fox_context":
        return export(str(args.get("span") or "day"), state, brief=bool(args.get("brief", True)))
    if tool == "fox_moment":
        at = when(str(args.get("at") or ""))
        return moment(at, state) if at is not None else "Not a time I know (try 20:15, 8pm, yesterday 20:15 or 30m ago)."
    if tool == "fox_search":
        from .library import Library
        path = state / "library.db"
        hits = Library(path).search(str(args.get("query") or ""), limit=max(1, min(10, int(args.get("most") or 5)))) if path.exists() else []
        if not hits:
            return "Nothing in the library bears on that."
        kinds = {"read": "read", "wrote": "wrote", "held": "held them", "searched": "searched for", "saw": "the Fox saw",
                 "ahead": "the Fox read ahead"}
        return "\n\n".join(f"- {h['title']} ({kinds.get(h['kind'], h['kind'])}, {h['when']})"
                            + (f" <{h['source']}>" if str(h.get("source", "")).startswith("http") else "")
                            + f"\n  {h['passage']}" for h in hits)
    if tool == "fox_model":
        from .digest import ABOUT
        lines = [ln for ln in (_json(state / "model-of-you.json", {}) or {}).get("lines", []) if isinstance(ln, dict) and ln.get("text")]
        if not lines:
            return "No model of them yet: it is thought over night by night."
        return "\n".join(f"- {ABOUT.get(ln.get('about'), ln.get('about'))}: {ln['text']}" + (" (written by them)" if ln.get("yours") else "")
                         for ln in lines)
    if tool == "fox_now":
        from .rewind import Rewind
        rewind = Rewind(state / "rewind.jsonl")
        shot = rewind.at(time.time())
        if shot is None or time.time() - rewind.seen_at() > 60:   # (it looks every fifteen seconds while the browser is in front)
            return "Nothing from the browser just now."
        return moment(time.time(), state).split("## The pages before it")[0].split("## In the ten minutes before")[0].rstrip()
    return f"No such thing: {tool}"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("span", nargs="?", default="day", choices=list(SPANS))
    ap.add_argument("--brief", action="store_true", help="leave out what was sent to the AI with each question")
    ap.add_argument("--at", help='one moment instead, rebuilt: "20:15", "yesterday 8pm", "30m ago"')
    ap.add_argument("--state", help="the folder it is all kept in (default: ~/.local/state/characteros)")
    ap.add_argument("--tool", help="one question from outside (mac/context-mcp.py): fox_context, fox_moment, fox_search, fox_model, fox_now")
    ap.add_argument("--args", default="{}", help="its arguments, as JSON")
    args = ap.parse_args(argv)
    if args.tool:
        try:
            given = json.loads(args.args)
        except ValueError:
            given = {}
        sys.stdout.write(answer(args.tool, given if isinstance(given, dict) else {}, args.state) + "\n")
        return
    if args.at:
        at = when(args.at)
        if at is None:
            sys.exit(f"not a time I know: {args.at!r} (try 20:15, 8pm, yesterday 20:15 or 30m ago)")
        sys.stdout.write(moment(at, args.state))
        return
    sys.stdout.write(export(args.span, args.state, brief=args.brief))


if __name__ == "__main__":
    main()
