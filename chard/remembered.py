"""What the characters remember, on one page, with a way to take any of it back.

Everything they know about you is kept on this computer, in a handful of places: what each
character has noticed you like, the moments it remembers, the notebook the Owl keeps, the
library of pages you have read, reminders, what you have been looking into, your goal, and
the looks at the screen that were sent off to be thought about. This gathers them, says in
plain words what each is, and removes one thing, one kind of thing, or all of it.

The page is served to this computer only (http://memory.localhost:7879/<a key made afresh
each time the system starts>/), opened from Settings, which for a child is behind the
grown-ups' PIN. The characters do not read it: it is one of the pages they leave alone.
"""
from __future__ import annotations

import html
import json
import os
import secrets
import sqlite3
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PORT = int(os.environ.get("CHARACTEROS_PORT") or 7878) + 1
HOST = "memory.localhost"   # (a browser takes any name under .localhost to mean this computer)
KINDS = {"met": "It met you", "seen": "It saw you come back", "line": "It said one of its lines", "asked_ai": "It asked the AI service for a line",
         "warning": "It warned you off", "offence": "It shut a tab on you", "sneak": "It caught you going back"}
NOTEBOOK = {"read": "You read", "you": "You said", "owl": "It said", "letter": "It wrote you a letter", "found": "It looked something up for you",
            "night": "In the night"}


def _when(ts) -> str:
    try:
        return time.strftime("%a %-d %b, %H:%M", time.localtime(float(ts)))
    except (TypeError, ValueError, OverflowError):
        return ""


def _note(text: str) -> str:
    """A note as it was kept ("likes: big dinosaurs") in plain words."""
    for mark, says in (("likes: ", "You told it you like "), ("saw: ", "It saw you look at ")):
        if text.startswith(mark):
            return says + text[len(mark):]
    return text


class Remembered:
    """`characters`: [(id, name)]. The rest are the daemon's own stores, any of which may be
    missing (a child has no notebook); `memory` and `library` are the files, opened afresh
    for each thing done, since the characters have connections of their own to them."""

    def __init__(self, characters=(), memory=None, notebook=None, library=None, reminders=None, interests=None,
                 attention=None, looks=None, changed=lambda key: None):
        self.characters = list(characters)
        self.memory, self.library = memory, library
        self.notebook, self.reminders, self.interests, self.attention = notebook, reminders, interests, attention
        self.looks = Path(looks) if looks else None
        self.postbook = None            # what the carrier has learned about who writes (chard/post.py), if there is one
        self.changed = changed          # told what was taken away, so the daemon can let go of its own copy
        self.following = None           # () -> what the Fox is following in the browser now (chard/sense.py), if anything
        self.frames = None              # its small pictures of what held them (chard/sense.Frames), kept in memory only
        self.state = None               # the folder it is all kept in, for what the Fox took in as Markdown (chard/context.py)
        self.digestion = None           # the nights it thought over the day, and its model of them (chard/digest.py)
        self.lock = threading.Lock()

    def now(self) -> dict:
        """What the Fox is following just now, for the page that shows it (nothing of it is kept)."""
        try:
            following = self.following() if self.following is not None else None
        except Exception:
            following = None
        best = self.frames.best() if self.frames is not None else None
        frame = ({"why": best["why"], "about": best.get("about", ""), "at": round(best["at"], 1),
                  "ago": round(time.time() - best["at"])} if best else None)
        return {"following": following, "frame": frame, "frames": len(self.frames) if self.frames is not None else 0}

    def context(self, span: str = "day", brief: bool = False) -> str:
        """What the Fox took in over the past hour, day, week or all time, as Markdown to copy."""
        from .context import export
        return export(span, self.state, brief=brief)

    def moment(self, at: float) -> str:
        """One moment rebuilt, as Markdown to copy."""
        from .context import moment
        return moment(at, self.state)

    def _rewind(self):
        from .rewind import Rewind
        return Rewind(Path(self.state) / "rewind.jsonl") if self.state is not None else None

    # ---- the two databases -----------------------------------------------

    def _db(self, path):
        if not path or not Path(path).exists():
            return None
        db = sqlite3.connect(str(path), timeout=5)
        return db

    def _notes(self, who):
        db = self._db(self.memory)
        if db is None:
            return []
        try:
            rows = db.execute("SELECT rowid, ts, text FROM notes WHERE character = ? ORDER BY ts DESC", (who,)).fetchall()
        except sqlite3.Error:
            rows = []
        db.close()
        return [{"id": str(rowid), "text": _note(text), "meta": _when(ts)} for rowid, ts, text in rows]

    def _moments(self, who):
        db = self._db(self.memory)
        if db is None:
            return []
        try:
            rows = db.execute("SELECT kind, coalesce(site, ''), count(*), max(ts) FROM moments WHERE character = ? "
                              "GROUP BY kind, coalesce(site, '') ORDER BY max(ts) DESC", (who,)).fetchall()
        except sqlite3.Error:
            rows = []
        db.close()
        found = []
        for kind, site, count, last in rows:
            says = KINDS.get(kind, kind.replace("_", " ").replace(".", " ").capitalize())
            found.append({"id": f"{kind}|{site}", "text": says + (f" on {site}" if site else ""),
                          "meta": (f"{count} times, last " if count > 1 else "") + _when(last)})
        return found

    def _library(self):
        db = self._db(self.library)
        if db is None:
            return []
        try:
            rows = db.execute("SELECT id, kind, title, source, last, times FROM texts ORDER BY last DESC LIMIT 400").fetchall()
        except sqlite3.Error:
            rows = []
        db.close()
        return [{"id": str(i), "text": {"wrote": "You wrote: ", "saw": "The Fox looked, on: ", "ahead": "The Fox read ahead: "}.get(kind, "") + (title or source),
                 "meta": " · ".join(x for x in (source if source != title else "", _when(last), f"{times} visits" if times > 1 else "") if x)}
                for i, kind, title, source, last, times in rows]

    # ---- what there is -----------------------------------------------------

    def sections(self) -> list:
        """Everything kept, as [{"key", "title", "about", "items": [{"id", "text", "meta"}]}]."""
        found = []
        for who, name in self.characters:
            short = name.replace("The ", "")
            found.append({"key": f"notes:{who}", "title": f"What the {short} knows about you",
                          "about": "Things it picked up from what you said and did. It brings them up when it talks to you.",
                          "items": self._notes(who)})
            found.append({"key": f"moments:{who}", "title": f"What the {short} remembers happening",
                          "about": "Its history with you: when you met, how often it has spoken, any time it stepped in.",
                          "items": self._moments(who)})
        if self.notebook is not None:
            rows = [{"id": self.notebook.key(r), "text": f"{NOTEBOOK.get(r['kind'], r['kind'])}: "
                     f"{self.notebook.night_said(r) if r['kind'] == 'night' else r['text']}",
                     "meta": " · ".join(x for x in (_when(r["ts"]), r.get("about", "")) if x)} for r in reversed(self.notebook.rows)]
            found.append({"key": "notebook", "title": "The notebook",
                          "about": "What you read, what you said to it and what it said back. This is what lets it pick up a "
                                   "conversation days later, and what it has in mind when it answers you.", "items": rows})
        if self.library:
            found.append({"key": "library", "title": "The library",
                          "about": "The words of pages you stayed on, and of your own saved writing, so that it can find "
                                   "“where did I read that?”. Removing one here removes its text from this computer's index.",
                          "items": self._library()})
        if self.digestion is not None:
            from .digest import ABOUT
            model = self.digestion.model
            found.append({"key": "model", "title": "The Fox's model of you", "editable": True,
                          "about": "What it has made of you, a line at a time, thought over each night from your day. Change a line "
                                   "and it is yours: the night never changes or drops it. Add your own; the Fox has all of it in mind "
                                   "when you ask it something.",
                          "items": [{"id": ln["id"], "text": ln["text"],
                                     "meta": " · ".join(x for x in (ABOUT.get(ln.get("about"), ""), "yours" if ln.get("yours") else
                                                                    "the Fox's, from " + _when(ln.get("since", 0))) if x)}
                                    for about in ABOUT for ln in model.lines if ln.get("about") == about]})
            found.append({"key": "nights", "title": "The nights it thought over your day",
                          "about": "Once a night your day, as it was kept here (the shorter copy above), went to the AI to be thought "
                                   "over: what you read that is worth keeping, the people in it, ideas, where it went against something before.",
                          "items": [{"id": n["day"], "text": n.get("morning") or "(nothing to say)",
                                     "meta": " · ".join(x for x in (n["day"], f"{len(n.get('claims', []))} claims",
                                                                    f"{len(n.get('people', []))} people",
                                                                    f"{len(n.get('changed', []))} changes to its model",
                                                                    f"knew {round(n['score'] * 100)}% of its quiz the morning after"
                                                                    if n.get("score") is not None else "",
                                                                    f"foresaw {sum(1 for t in n.get('tomorrow', []) if t.get('came_true'))} "
                                                                    f"of {len(n.get('tomorrow', []))} of the next day"
                                                                    if n.get("foresight") is not None else "") if x)}
                                    for n in self.digestion.nights()]})
        rewind = self._rewind()
        if rewind is not None:
            found.append({"key": "rewind", "title": "What was on your screen in the browser",
                          "about": "A few lines every little while, when it changed: the page, the words on the screen, what was "
                                   "under your eyes and pointer, what held you. Kept a week, so any moment can be rebuilt (above); "
                                   "never a private page.",
                          "items": [{"id": f"{a!r}|{b!r}", "text": title or "(a page with no title)",
                                     "meta": f"{_when(a)}" + (f" to {time.strftime('%H:%M', time.localtime(b))}" if b - a >= 60 else "")
                                             + f" · {n} look{'s' if n != 1 else ''}"} for a, b, title, n in rewind.visits()]})
        if self.reminders is not None:
            found.append({"key": "reminders", "title": "Reminders", "about": "Things you asked it to bring back later.",
                          "items": [{"id": f"{r.get('asked', 0)!r}|{r['due']!r}", "text": r["what"], "meta": "due " + _when(r["due"])}
                                    for r in self.reminders.rows]})
        if self.attention is not None:
            goal = self.attention.goal
            found.append({"key": "goal", "title": "What you said you are meant to be doing", "about": "Today's goal, if you set one.",
                          "items": [{"id": "goal", "text": goal["what"], "meta": "since " + _when(goal["since"])}] if goal else []})
        if self.interests is not None:
            topics = []
            for day in sorted(self.interests.days, reverse=True):
                topics += [{"id": f"{day}|{t}", "text": t, "meta": day} for t in self.interests.days[day].get("topics", [])]
            found.append({"key": "topics", "title": "What you have been looking into",
                          "about": "Subjects it noticed you searching for or reading about.", "items": topics})
            days = [{"id": day, "text": ", ".join(f"{name} {round(s / 60)} min" for name, s in sorted(
                        {**data.get("apps", {}), **data.get("sites", {})}.items(), key=lambda kv: -kv[1])[:8] if s >= 60) or "a few minutes",
                     "meta": day} for day, data in sorted(self.interests.days.items(), reverse=True) if data.get("apps") or data.get("sites")]
            found.append({"key": "time", "title": "Where the time went",
                          "about": "How long each program and site was in front, a day at a time: what the week's page is made from.",
                          "items": days})
        if self.postbook is not None:
            found.append({"key": "post", "title": "What the post has learned",
                          "about": "Who sends you notifications, how often you open them, and whose it keeps in its bag "
                                   "without bringing them over. Removing one makes it start afresh with that sender.",
                          "items": [{"id": sender, "text": sender + (": kept in the bag" if row.get("kept_back") else ""),
                                     "meta": f"opened {row.get('opened', 0)}, waved off {row.get('waved', 0)}"}
                                    for sender, row in sorted(self.postbook.senders.items())]})
        if self.looks is not None:
            shots = sorted(self.looks.glob("*.jpg"), reverse=True) if self.looks.exists() else []
            found.append({"key": "looks", "title": "Looks at your screen",
                          "about": "Each picture of the screen that was sent to the AI service to be thought about, kept so you "
                                   "can see exactly what it was. Removing one removes this computer's copy.",
                          "items": [{"id": p.name, "text": "", "meta": _when(p.stat().st_mtime), "picture": p.name} for p in shots[:200]]})
        return found

    # ---- taking it back ----------------------------------------------------

    def remove(self, key: str, item: str) -> bool:
        """Take one thing back. True if it was there."""
        with self.lock:
            gone = self._remove(str(key), str(item))
        if gone:
            self.changed(key)
        return gone

    def _remove(self, key, item):
        kind, _, who = key.partition(":")
        if kind in ("notes", "moments") and who in dict(self.characters):
            db = self._db(self.memory)
            if db is None:
                return False
            with db:
                if kind == "notes":
                    gone = db.execute("DELETE FROM notes WHERE character = ? AND rowid = ?", (who, int(item) if item.isdigit() else -1)).rowcount
                else:
                    what, _, site = item.partition("|")
                    gone = db.execute("DELETE FROM moments WHERE character = ? AND kind = ? AND coalesce(site, '') = ?", (who, what, site)).rowcount
            db.close()
            return gone > 0
        if key == "notebook" and self.notebook is not None:
            return self.notebook.remove(item)
        if key == "library":
            db = self._db(self.library)
            if db is None or not item.isdigit():
                return False
            with db:
                gone = db.execute("DELETE FROM texts WHERE id = ?", (int(item),)).rowcount
                db.execute("DELETE FROM words WHERE rowid = ?", (int(item),))
            db.close()
            return gone > 0
        if key == "reminders" and self.reminders is not None:
            keep = [r for r in self.reminders.rows if f"{r.get('asked', 0)!r}|{r['due']!r}" != item]
            gone = len(keep) != len(self.reminders.rows)
            if gone:
                self.reminders.rows = keep
                self.reminders._save()
            return gone
        if key == "goal" and self.attention is not None and self.attention.goal:
            self.attention.set_goal("")
            return True
        if key == "topics" and self.interests is not None:
            day, _, topic = item.partition("|")
            topics = self.interests.days.get(day, {}).get("topics", [])
            if topic in topics:
                topics.remove(topic)
                self.interests.save()
                return True
            return False
        if key == "time" and self.interests is not None and item in self.interests.days:
            self.interests.days[item].update(apps={}, sites={})
            self.interests.save()
            return True
        if key == "post" and self.postbook is not None and item in self.postbook.senders:
            self.postbook.forget(item)
            return True
        if key == "model" and self.digestion is not None:
            return self.digestion.model.remove(item)
        if key == "nights" and self.digestion is not None:
            return self.digestion.forget(item)
        if key == "rewind" and self._rewind() is not None:
            try:
                first, last = (float(x) for x in item.split("|"))
            except ValueError:
                return False
            return self._rewind().remove(first, last) > 0
        if key == "looks" and self.looks is not None:
            target = self.looks / Path(item).name          # (a name, never a path out of the folder)
            if target.suffix == ".jpg" and target.is_file():
                target.unlink()
                return True
        return False

    def clear(self, key: str) -> int:
        """Take back everything of one kind ("notebook", "notes:fox", ...). How many things went."""
        items = next((s["items"] for s in self.sections() if s["key"] == key), [])
        if key == "library" and self.library:      # (the page shows the newest few hundred: this takes all of it)
            db = self._db(self.library)
            if db is not None:
                with db:
                    count = db.execute("DELETE FROM texts").rowcount
                    db.execute("DELETE FROM words")
                db.close()
                self.changed(key)
                return count
        if key == "model" and self.digestion is not None:
            return self.digestion.model.clear()
        if key == "rewind" and self._rewind() is not None:
            self._rewind().wipe()
            self.changed(key)
            return len(items)
        if key == "notebook" and self.notebook is not None:
            count = self.notebook.clear()
            self.changed(key)
            return count
        return sum(1 for it in items if self.remove(key, it["id"]))

    def edit(self, key: str, item: str, text: str, about: str = "") -> bool:
        """A line of the model of them written or changed by them (it becomes theirs)."""
        if key != "model" or self.digestion is None:
            return False
        return self.digestion.model.write(item, text, about) is not None

    def clear_everything(self) -> int:
        return sum(self.clear(s["key"]) for s in self.sections())

    # ---- the page ------------------------------------------------------------

    def page(self, token: str = "") -> str:
        parts, total = [], 0
        for s in self.sections():
            total += len(s["items"])
            rows = []
            for it in s["items"]:
                picture = f'<img src="look/{html.escape(it["picture"], quote=True)}" loading="lazy" alt="">' if it.get("picture") else ""
                edit = (f'<button class="edit" data-key="{html.escape(s["key"], quote=True)}" data-id="{html.escape(it["id"], quote=True)}">'
                        f'Change</button>' if s.get("editable") else "")
                rows.append(f'<li>{picture}<div class="what"><span class="text">{html.escape(it["text"])}</span>'
                            f'<span class="meta">{html.escape(it["meta"])}</span></div>{edit}'
                            f'<button class="x" data-key="{html.escape(s["key"], quote=True)}" data-id="{html.escape(it["id"], quote=True)}" '
                            f'title="Remove this">Remove</button></li>')
            count = len(s["items"])
            wipe = (f'<button class="all" data-key="{html.escape(s["key"], quote=True)}" data-n="{count}">Remove all {count}</button>'
                    if count else "")
            body = f'<ul>{"".join(rows)}</ul>' if rows else '<p class="none">Nothing kept.</p>'
            if s.get("editable"):
                body += f'<button class="add" data-key="{html.escape(s["key"], quote=True)}">Add a line of your own</button>'
            parts.append(f'<details{" open" if 0 < count <= 12 else ""}><summary><h2>{html.escape(s["title"])}</h2>'
                         f'<span class="n">{count if count else "nothing"}</span></summary>'
                         f'<p class="about">{html.escape(s["about"])}</p>{wipe}{body}</details>')
        return f"""<!doctype html><html><head><meta charset="utf-8"><title>What they remember</title><style>
:root {{ color-scheme: light; }}
body {{ background: #f4f5f7; color: #15171c; font: 15px/1.5 Inter, 'DejaVu Sans', system-ui, sans-serif; max-width: 820px; margin: 44px auto 80px; padding: 0 24px; }}
h1 {{ font-size: 30px; font-weight: 650; letter-spacing: -.02em; margin: 0 0 6px; }}
.lede {{ color: #5a6070; margin: 0 0 28px; max-width: 640px; }}
details {{ background: #fff; border-radius: 16px; margin: 12px 0; padding: 4px 22px 6px; box-shadow: 0 1px 2px rgba(20,24,40,.06), 0 6px 20px rgba(20,24,40,.04); }}
summary {{ display: flex; align-items: center; gap: 12px; cursor: pointer; list-style: none; padding: 14px 0; }}
summary::-webkit-details-marker {{ display: none; }}
h2 {{ font-size: 17px; font-weight: 600; margin: 0; flex: 1; }}
.n {{ color: #5a6070; font-size: 13px; background: #eef0f4; border-radius: 999px; padding: 2px 10px; }}
.about {{ color: #5a6070; margin: 0 0 12px; font-size: 14px; }}
ul {{ list-style: none; margin: 0 0 12px; padding: 0; }}
li {{ display: flex; align-items: center; gap: 14px; padding: 9px 0; border-top: 1px solid #eef0f4; }}
.what {{ flex: 1; min-width: 0; }} .text {{ display: block; overflow-wrap: anywhere; }}
.meta {{ display: block; color: #8a90a0; font-size: 12.5px; overflow-wrap: anywhere; }}
img {{ width: 150px; border-radius: 8px; border: 1px solid #e3e6ec; }}
button {{ font: inherit; font-size: 13px; border: 1px solid #d5d9e2; background: #fff; color: #15171c; border-radius: 999px; padding: 5px 14px; cursor: pointer; }}
button:hover {{ border-color: #c0392b; color: #c0392b; }}
.all {{ margin: 0 0 10px; }} .none {{ color: #8a90a0; margin: 0 0 14px; }}
.edit:hover, .add:hover {{ border-color: #2b6cb0; color: #2b6cb0; }} .add {{ margin: 0 0 14px; }}
.everything {{ margin-top: 28px; background: #15171c; color: #fff; border-color: #15171c; padding: 9px 20px; }}
.everything:hover {{ background: #c0392b; border-color: #c0392b; color: #fff; }}
.gone {{ opacity: .35; pointer-events: none; }}
.copy {{ background: #fff; border-radius: 16px; margin: 0 0 18px; padding: 16px 22px; box-shadow: 0 1px 2px rgba(20,24,40,.06), 0 6px 20px rgba(20,24,40,.04); }}
.copy h2 {{ margin: 0 0 4px; }} .copy .spans {{ display: flex; flex-wrap: wrap; gap: 8px; margin: 10px 0 8px; }}
.copy .span:hover {{ border-color: #2b6cb0; color: #2b6cb0; }} .copy .span.done {{ border-color: #2f855a; color: #2f855a; }}
.copy label {{ color: #5a6070; font-size: 13.5px; }} .copy a {{ font-size: 13.5px; margin-left: 10px; }}
.copy .spans label {{ display: flex; align-items: center; gap: 8px; }} .copy input[type=datetime-local] {{ font: inherit; padding: 4px 8px; border: 1px solid #d5d9e2; border-radius: 8px; }}
#momentshow {{ max-height: 420px; overflow: auto; background: #f7f8fa; border-radius: 10px; padding: 12px 14px; margin: 8px 0 0; white-space: pre-wrap; font: 12.5px/1.45 'DejaVu Sans Mono', ui-monospace, monospace; }}
</style></head><body>
<h1>What they remember</h1>
<p class="lede">Everything the characters know about you is kept on this computer, and all of it is here. Remove one thing, one kind of thing, or all of it; what you remove is gone for good, and they carry on without it.
{'<a href="now">What the Fox is following right now</a>.' if self.following is not None else ''}</p>
{COPY if self.state is not None else ""}
{"".join(parts)}
<button class="everything" data-n="{total}">Forget everything</button>
<script>
const send = (what, body) => fetch(what, {{method: "POST", headers: {{"Content-Type": "application/json", "X-CharacterOS": "1"}}, body: JSON.stringify(body)}});
document.addEventListener("click", async (e) => {{
  const b = e.target.closest("button");
  if (!b) return;
  if (b.classList.contains("span")) {{
    const brief = document.getElementById("brief").checked ? "&brief=1" : "";
    const text = await (await fetch("context.md?span=" + b.dataset.span + brief, {{cache: "no-store"}})).text();
    let copied = false;
    try {{ await navigator.clipboard.writeText(text); copied = true; }} catch (err) {{
      const area = Object.assign(document.createElement("textarea"), {{value: text}});
      document.body.append(area); area.select(); copied = document.execCommand("copy"); area.remove();
    }}
    const was = b.dataset.label || (b.dataset.label = b.textContent);
    b.textContent = copied ? "Copied " + Math.round(text.length / 1000) + "k letters" : "Could not copy";
    b.classList.toggle("done", copied);
    setTimeout(() => {{ b.textContent = was; b.classList.remove("done"); }}, 2500);
    document.getElementById("saveit").href = "context.md?span=" + b.dataset.span + brief + "&save=1";
    return;
  }}
  if (b.classList.contains("moment")) {{
    const v = document.getElementById("moment").value;
    if (!v) return;
    const text = await (await fetch("context.md?at=" + (new Date(v).getTime() / 1000), {{cache: "no-store"}})).text();
    const show = document.getElementById("momentshow");
    show.textContent = text; show.hidden = false;
    try {{ await navigator.clipboard.writeText(text); b.textContent = "Copied"; }} catch (err) {{ b.textContent = "Shown below"; }}
    setTimeout(() => {{ b.textContent = "Rebuild and copy"; }}, 2500);
    return;
  }}
  if (b.classList.contains("edit") || b.classList.contains("add")) {{
    const was = b.classList.contains("edit") ? b.closest("li").querySelector(".text").textContent : "";
    const text = prompt(was ? "Change this line (empty: remove it). It will be yours." : "A line about you, for the Fox to keep in mind:", was);
    if (text === null) return;
    await send("edit", {{key: b.dataset.key, id: b.dataset.id || "", text}});
    location.reload();
    return;
  }}
  if (b.classList.contains("x")) {{
    b.closest("li").classList.add("gone");
    await send("remove", {{key: b.dataset.key, id: b.dataset.id}});
    b.closest("li").remove();
  }} else if (b.classList.contains("all")) {{
    if (!confirm("Remove all " + b.dataset.n + " of these? This cannot be undone.")) return;
    await send("clear", {{key: b.dataset.key}});
    location.reload();
  }} else if (b.classList.contains("everything")) {{
    if (!confirm("Forget everything on this page (" + b.dataset.n + " things)? This cannot be undone.")) return;
    await send("clear", {{key: "*"}});
    location.reload();
  }}
}});
</script></body></html>"""


COPY = """<section class="copy"><h2>Copy what the Fox took in</h2>
<p class="about">Everything above, and what happened, in order, as one page of Markdown: what you read and asked, what it
answered and did, what it made of each page, and exactly what it was given each time you asked. To paste into another AI,
or to judge how much it picked up. It goes onto this computer's clipboard and nowhere else.</p>
<div class="spans"><button class="span" data-span="hour">The past hour</button><button class="span" data-span="day">The past 24 hours</button>
<button class="span" data-span="week">The past week</button><button class="span" data-span="all">All time</button></div>
<label><input type="checkbox" id="brief"> Shorter: leave out what it was given each time</label><a id="saveit" href="context.md?span=day&save=1">Save as a file</a>
<div class="spans"><label>Or one moment, rebuilt: <input type="datetime-local" id="moment"></label><button class="moment">Rebuild and copy</button></div>
<pre id="momentshow" hidden></pre>
</section>"""


NOW = """<!doctype html><html><head><meta charset="utf-8"><title>What the Fox is following</title><style>
:root { color-scheme: light; }
body { background: #f4f5f7; color: #15171c; font: 15px/1.5 Inter, 'DejaVu Sans', system-ui, sans-serif; max-width: 980px; margin: 36px auto 60px; padding: 0 24px; }
h1 { font-size: 26px; font-weight: 650; letter-spacing: -.02em; margin: 0 0 6px; }
.lede { color: #5a6070; margin: 0 0 20px; max-width: 700px; }
.box { background: #fff; border-radius: 16px; padding: 16px 20px; margin: 12px 0; box-shadow: 0 1px 2px rgba(20,24,40,.06), 0 6px 20px rgba(20,24,40,.04); }
pre { margin: 0; white-space: pre-wrap; overflow-wrap: anywhere; font: 12.5px/1.45 'DejaVu Sans Mono', ui-monospace, monospace; }
img { max-width: 100%; border-radius: 8px; border: 1px solid #e3e6ec; }
.meta { color: #8a90a0; font-size: 13px; }
</style></head><body>
<h1>What the Fox is following</h1>
<p class="lede">What the Fox knows of your browser right now, from the words of the pages (not pictures): what is on your
screen, what held you, what the page fetched. This is what goes with a question you ask it. Nothing here is written down;
it is forgotten in twenty minutes, and private pages (mail, banks, messages, sign-ins) are never in it.</p>
<div class="box"><p class="meta" id="when">Waiting\u2026</p><pre id="now"></pre></div>
<div class="box"><p class="meta" id="framewhy">No picture of a moment yet.</p><img id="frame" alt="" hidden></div>
<script>
async function tick() {
  try {
    const r = await (await fetch("now.json", {cache: "no-store"})).json();
    document.getElementById("now").textContent = r.following ? JSON.stringify(r.following, null, 1) : "Nothing from the browser just now.";
    document.getElementById("when").textContent = "As of " + new Date().toLocaleTimeString() + (r.frames ? " \u00b7 " + r.frames + " pictures kept" : "");
    const img = document.getElementById("frame");
    if (r.frame) {
      document.getElementById("framewhy").textContent = "Its picture of the moment that held you most lately (" + r.frame.why + ", " + r.frame.ago + "s ago): " + r.frame.about;
      img.src = "now/frame.jpg?" + r.frame.at; img.hidden = false;
    }
  } catch (e) {}
}
tick(); setInterval(tick, 2000);
</script></body></html>"""


class _Handler(BaseHTTPRequestHandler):
    def _ours(self):
        """Only this computer's own browser, on the page it was given the key to."""
        host = self.headers.get("Host", "")
        parts = self.path.split("?")[0].strip("/").split("/")
        if host not in (f"{HOST}:{self.server.server_port}", f"127.0.0.1:{self.server.server_port}") or parts[0] != self.server.token:
            self.send_error(404)
            return None
        return parts[1:]

    def _send(self, body: bytes, kind="text/html; charset=utf-8"):
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        rest = self._ours()
        if rest is None:
            return
        kept = self.server.kept
        if rest in ([], [""]):
            if not self.path.split("?")[0].endswith("/"):   # (so that the page's own addresses hang off it)
                self.send_response(302)
                self.send_header("Location", self.path + "/")
                self.end_headers()
                return
            self._send(kept.page(self.server.token).encode())
        elif rest == ["context.md"] and kept.state is not None:
            from urllib.parse import parse_qs, urlsplit
            query = parse_qs(urlsplit(self.path).query)
            span = (query.get("span") or ["day"])[0]
            try:
                at = float((query.get("at") or [""])[0])
            except ValueError:
                at = None
            body = (kept.moment(at) if at is not None else kept.context(span, brief=(query.get("brief") or [""])[0] == "1")).encode()
            span = "moment" if at is not None else span
            self.send_response(200)
            self.send_header("Content-Type", "text/markdown; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            if (query.get("save") or [""])[0] == "1":
                self.send_header("Content-Disposition", f'attachment; filename="fox-{time.strftime("%Y%m%d-%H%M")}-{span}.md"')
            self.end_headers()
            self.wfile.write(body)
        elif rest == ["now"]:
            self._send(NOW.encode())
        elif rest == ["now.json"]:
            self._send(json.dumps(kept.now(), ensure_ascii=False).encode(), "application/json")
        elif rest == ["now", "frame.jpg"]:
            best = kept.frames.best() if kept.frames is not None else None
            if best:
                self._send(best["jpeg"], "image/jpeg")
            else:
                self.send_error(404)
        elif len(rest) == 2 and rest[0] == "look" and kept.looks is not None:
            target = kept.looks / Path(rest[1]).name
            if target.suffix == ".jpg" and target.is_file():
                self._send(target.read_bytes(), "image/jpeg")
            else:
                self.send_error(404)
        else:
            self.send_error(404)

    def do_POST(self):
        rest = self._ours()
        if rest is None:
            return
        if self.headers.get("X-CharacterOS") != "1":   # (a form on some other site cannot send this)
            self.send_error(403)
            return
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
            key = str(body["key"])
            if rest == ["remove"]:
                done = int(self.server.kept.remove(key, str(body["id"])))
            elif rest == ["clear"]:
                done = self.server.kept.clear_everything() if key == "*" else self.server.kept.clear(key)
            elif rest == ["edit"]:
                done = int(self.server.kept.edit(key, str(body.get("id") or ""), str(body.get("text") or ""), str(body.get("about") or "")))
            else:
                self.send_error(404)
                return
        except (ValueError, KeyError, TypeError):
            self.send_error(400)
            return
        self._send(json.dumps({"removed": done}).encode(), "application/json")

    def log_message(self, *args):
        pass


def serve(kept: Remembered, port: int = PORT):
    """Start serving the page to this computer. Returns (server, the address to open)."""
    server = ThreadingHTTPServer(("127.0.0.1", port), _Handler)
    server.kept, server.token = kept, secrets.token_urlsafe(18)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://{HOST}:{server.server_port}/{server.token}/"
