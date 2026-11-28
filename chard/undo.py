"""Undo the world (Act II): whatever the Fox does to your files, you can put back.

Before the Fox sets its paws on anything, every file in your folders is kept as it was: on this
computer's filesystem (btrfs) a kept copy is a clone that costs nothing until one of them
changes, so keeping everything takes a moment and no room. When the job is done, it looks again:
what changed, what is new, what is gone. Those go on the stack, newest first, and one press puts
them all back; or, page by page, the ones they do not want (each file's changes shown as marks:
marks()). Putting back is itself kept: what it replaced goes into the same place, so
"put back" can be put back.

    python3 -m chard.undo list            what the Fox changed, job by job
    python3 -m chard.undo back [n]        put the n-th newest (default: the last) back

Kept for a week, twenty jobs at most. A file too big to clone cheaply (on a filesystem that
cannot clone) is noted, not kept: the stack says so rather than promising what it cannot do.
"""
from __future__ import annotations

import difflib
import fcntl
import json
import re
import os
import shutil
import sys
import time
from pathlib import Path

FICLONE = 0x40049409                  # Linux: make dst a copy-on-write clone of src
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".cache", ".venv", "venv", ".tox", "target", "build", "dist",
             ".Trash", "Trash", ".local", ".mozilla", ".config"}
MAX_FILES = 20000                     # files looked at in one keeping
COPY_LIMIT = 8 * 1024 * 1024          # where a clone is impossible, files this small are copied instead
BUDGET = 3.0                          # seconds for the keeping; newest first, so what was just worked on is kept
KEEP_JOBS, KEEP_DAYS = 20, 7
TEXT_LIMIT = 400 * 1024               # a file bigger than this is not read for its marks


def default_root() -> Path:
    state = os.environ.get("XDG_STATE_HOME", os.path.expanduser("~/.local/state"))
    return Path(state) / "characteros" / "before"


def your_folders() -> list:
    """The folders that are yours to keep: CHARACTEROS_WORLD_FOLDERS (":"-separated), else the
    usual ones in your home that exist."""
    named = os.environ.get("CHARACTEROS_WORLD_FOLDERS")
    if named:
        return [Path(p) for p in named.split(":") if p]
    home = Path.home()
    return [p for p in (home / name for name in ("Documents", "Desktop", "Pictures", "Music", "Videos", "Downloads", "Writing"))
            if p.is_dir()]


def clone(src: Path, dst: Path, size: int) -> bool:
    """dst as a copy of src: a clone where the filesystem can, a plain copy if it is small. True
    if kept."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    try:
        with open(src, "rb") as a, open(dst, "wb") as b:
            fcntl.ioctl(b.fileno(), FICLONE, a.fileno())
        shutil.copystat(src, dst)
        return True
    except OSError:
        pass   # (no clones here: another filesystem, or another system)
    if size <= COPY_LIMIT:
        try:
            shutil.copy2(src, dst)
            return True
        except OSError:
            pass
    dst.unlink(missing_ok=True)
    return False


def walk(folders, limit=MAX_FILES):
    """{path: (size, mtime_ns)} of the files in those folders (not hidden tool folders, not links)."""
    found = {}
    for folder in folders:
        folder = Path(folder)
        if not folder.is_dir():
            continue
        for top, dirs, files in os.walk(folder):
            dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
            for name in files:
                path = Path(top) / name
                try:
                    st = path.lstat()
                except OSError:
                    continue
                if not path.is_symlink() and path.is_file():
                    found[str(path)] = (st.st_size, st.st_mtime_ns)
                if len(found) >= limit:
                    return found
    return found


class Before:
    """The world as it was before each of the Fox's jobs, and what each job changed."""

    def __init__(self, root=None, folders=None, clock=time.time):
        self.root = Path(root) if root else default_root()
        self.folders = folders
        self.clock = clock

    def _folders(self):
        return [Path(f) for f in (self.folders if self.folders is not None else your_folders())]

    # ---- before ---------------------------------------------------------------------------
    def keep(self, what: str, who: str = "fox", budget: float = BUDGET) -> str | None:
        """Everything in your folders kept as it is now, before a job called `what`. The
        keeping's name, or None if there is nothing to keep."""
        folders = self._folders()
        if not folders:
            return None
        began = time.monotonic()
        at = self.clock()
        name = time.strftime("%Y%m%d-%H%M%S", time.localtime(at)) + f"-{int(at % 1 * 1e6):06d}-{time.time_ns() % 1000:03d}"
        place = self.root / name
        files = walk(folders)
        manifest, kept = {}, 0
        for path, (size, mtime) in sorted(files.items(), key=lambda kv: -kv[1][1]):   # (newest first)
            entry = {"size": size, "mtime": mtime, "kept": False}
            if time.monotonic() - began < budget:
                entry["kept"] = clone(Path(path), place / "was" / path.lstrip("/"), size)
                kept += entry["kept"]
            manifest[path] = entry
        place.mkdir(parents=True, exist_ok=True)
        (place / "manifest.json").write_text(json.dumps({"what": str(what)[:200], "who": who, "at": self.clock(),
                                                         "folders": [str(f) for f in folders], "files": manifest,
                                                         "complete": len(files) < MAX_FILES}))
        self.tidy()
        return name

    # ---- after ----------------------------------------------------------------------------
    def _manifest(self, name):
        try:
            return json.loads((self.root / name / "manifest.json").read_text())
        except (OSError, ValueError):
            return None

    def changes(self, name: str) -> list:
        """What is different now from before that job: [{"path", "how": "changed" | "new" | "gone",
        "can_put_back": bool}], and the same list is kept with the job, for the stack."""
        kept = self._manifest(name)
        if kept is None:
            return []
        now = walk(kept["folders"], limit=MAX_FILES * 3)
        out = []
        for path, entry in kept["files"].items():
            if path not in now:
                out.append({"path": path, "how": "gone", "can_put_back": entry["kept"]})
            elif tuple(now[path]) != (entry["size"], entry["mtime"]):
                out.append({"path": path, "how": "changed", "can_put_back": entry["kept"]})
        for path, (_size, mtime) in now.items():
            if path not in kept["files"] and (kept.get("complete") or mtime >= kept["at"] * 1e9 - 2e9):
                out.append({"path": path, "how": "new", "can_put_back": True})
        out.sort(key=lambda c: c["path"])
        kept["changes"], kept["looked_at"] = out, self.clock()
        (self.root / name / "manifest.json").write_text(json.dumps(kept))
        return out

    def put_back(self, name: str, paths=None) -> dict:
        """Everything that job changed (or only the files in `paths`), as it was before: changed and
        gone files back, new ones taken away. What it replaces is kept (in the job's "after"), so this
        too can be undone (put_forward). {"back": n, "removed": n, "could_not": [paths]}."""
        kept = self._manifest(name)
        if kept is None:
            return {"back": 0, "removed": 0, "could_not": []}
        place = self.root / name
        back = removed = 0
        could_not = []
        if not kept.get("changes"):
            kept["changes"] = self.changes(name)
        only = None if paths is None else {str(p) for p in paths}
        for change in kept["changes"]:
            if (only is not None and change["path"] not in only) or change.get("back"):
                continue
            change["back"] = True
            path = Path(change["path"])
            was = place / "was" / change["path"].lstrip("/")
            after = place / "after" / change["path"].lstrip("/")
            try:
                if path.exists():   # (what is there now goes into "after" first: nothing is lost)
                    after.parent.mkdir(parents=True, exist_ok=True)
                    if not clone(path, after, path.stat().st_size):
                        raise OSError("could not keep what is there now")
                if change["how"] == "new":
                    path.unlink(missing_ok=True)
                    removed += 1
                    continue
                if not was.exists():
                    could_not.append(str(path))
                    change["back"] = False
                    continue
                path.parent.mkdir(parents=True, exist_ok=True)
                tmp = path.with_name(path.name + ".characteros-back")
                if not clone(was, tmp, was.stat().st_size):
                    raise OSError("could not copy it back")
                os.replace(tmp, path)
                back += 1
            except OSError:
                could_not.append(str(path))
                change["back"] = False
        kept["put_back_at"] = self.clock()
        (place / "manifest.json").write_text(json.dumps(kept))
        return {"back": back, "removed": removed, "could_not": could_not}

    def put_forward(self, name: str, paths=None) -> int:
        """Undo a put_back (of everything, or of the files in `paths`): the files as the job left them
        again. How many."""
        kept = self._manifest(name)
        if kept is None or not kept.get("put_back_at"):
            return 0
        place, n = self.root / name, 0
        only = None if paths is None else {str(p) for p in paths}
        flagged = any("back" in c for c in kept.get("changes") or [])   # (a job kept before pages could go back one by one: all of it)
        for change in kept.get("changes") or []:
            if (only is not None and change["path"] not in only) or (flagged and not change.get("back")):
                continue
            change.pop("back", None)
            path, after = Path(change["path"]), place / "after" / change["path"].lstrip("/")
            if change["how"] == "gone":
                path.unlink(missing_ok=True)
                n += 1
            elif after.exists():
                path.parent.mkdir(parents=True, exist_ok=True)
                if clone(after, path.with_name(path.name + ".characteros-fwd"), after.stat().st_size):
                    os.replace(path.with_name(path.name + ".characteros-fwd"), path)
                    n += 1
        if not any(c.get("back") for c in kept.get("changes") or []):
            kept.pop("put_back_at", None)
        (place / "manifest.json").write_text(json.dumps(kept))
        return n

    def marks(self, name: str, path: str, most: int = 4, room: int = 240) -> list:
        """What that job did to one file, as a few marked passages: [[[how, text], ...], ...], `how` being
        "same" (a few words round it), "new" (what it wrote) or "gone" (what it took out). [] if it is not
        text or cannot be read. What it is now is compared with what was kept before the job."""
        kept = self._manifest(name)
        if kept is None:
            return []
        place = self.root / name / "was" / str(path).lstrip("/")
        was, now = _text(place), _text(Path(path))
        if was is None and now is None:
            return []
        if was is None or now is None:   # (new, or gone: the start of it)
            body = " ".join((now if was is None else was).split())
            return [[["new" if was is None else "gone", body[:room] + ("…" if len(body) > room else "")]]]
        a, b = re.findall(r"\S+|\s+", was), re.findall(r"\S+|\s+", now)
        hunks = []
        for group in difflib.SequenceMatcher(None, a, b, autojunk=False).get_grouped_opcodes(6):
            hunk, used = [], 0
            for op, i1, i2, j1, j2 in group:
                for how, words in ((("same", a[i1:i2]),) if op == "equal" else
                                   ((("gone", a[i1:i2]),) if op != "insert" else ()) + ((("new", b[j1:j2]),) if op != "delete" else ())):
                    text = " ".join("".join(words).split())
                    if not text:
                        continue
                    if how == "same" and len(words) > 12:   # (only the words either side of a change)
                        text = " ".join(text.split()[-6:]) if not hunk else " ".join(text.split()[:6])
                    text = text[:max(0, room - used)]
                    if text:
                        hunk.append([how, text])
                        used += len(text)
            if hunk and any(h != "same" for h, _ in hunk):
                hunks.append(hunk)
            if len(hunks) >= most:
                break
        return hunks

    # ---- the stack --------------------------------------------------------------------------
    def stack(self) -> list:
        """The jobs that changed something, newest first: [{"name", "what", "who", "when",
        "changes", "put_back"}]."""
        out = []
        if not self.root.is_dir():
            return out
        for place in sorted(self.root.iterdir(), reverse=True):
            kept = self._manifest(place.name)
            if kept and kept.get("changes"):
                out.append({"name": place.name, "what": kept["what"], "who": kept["who"],
                            "when": time.strftime("%a %d %b %H:%M", time.localtime(kept["at"])),
                            "changes": kept["changes"], "put_back": bool(kept.get("put_back_at"))})
        return out

    def tidy(self):
        """A week of jobs, twenty at most; the ones that changed nothing go at once."""
        if not self.root.is_dir():
            return
        places = sorted((p for p in self.root.iterdir() if p.is_dir()), reverse=True)
        now = self.clock()
        for i, place in enumerate(places):
            kept = self._manifest(place.name)
            old = kept is None or now - kept.get("at", 0) > KEEP_DAYS * 86400 or i >= KEEP_JOBS
            empty = kept is not None and "looked_at" in kept and not kept.get("changes") and i > 0
            if old or empty:
                shutil.rmtree(place, ignore_errors=True)


def _text(path: Path):
    """A file's words, if it is text and not too big; else None."""
    try:
        if not path.is_file() or path.stat().st_size > TEXT_LIMIT:
            return None
        data = path.read_bytes()
    except OSError:
        return None
    if b"\0" in data[:4096]:
        return None
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return None


def summary(changes: list, most: int = 3) -> str:
    """'essay.md', 'essay.md and notes.txt', 'essay.md, notes.txt and 3 more'."""
    names = [Path(c["path"]).name for c in changes]
    if len(names) > most:
        return ", ".join(names[:most]) + f" and {len(names) - most} more"
    return " and ".join([", ".join(names[:-1]), names[-1]]) if len(names) > 1 else "".join(names)


if __name__ == "__main__":
    before = Before()
    jobs = before.stack()
    if len(sys.argv) > 1 and sys.argv[1] == "back":
        n = int(sys.argv[2]) if len(sys.argv) > 2 else 1
        if not 1 <= n <= len(jobs):
            sys.exit("nothing there to put back")
        print(before.put_back(jobs[n - 1]["name"]))
    elif len(sys.argv) > 1 and sys.argv[1] != "list":
        sys.exit("usage: python3 -m chard.undo list | back [n]")
    else:
        for i, job in enumerate(jobs, 1):
            print(f"{i}. {job['when']}  {job['who']}: {job['what']}" + ("  (put back)" if job["put_back"] else ""))
            for change in job["changes"]:
                print(f"     {change['how']:<8} {change['path']}" + ("" if change["can_put_back"] else "  (not kept)"))
