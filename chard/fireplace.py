"""The fireplace (Act III): to make the Fox forget a page, toss it into its little fireplace and watch it burn.

A small hearth sits on the floor of the desk, embers glowing. Pressed with a page in front (or the Fox
asked to forget it), a sheet of paper lifts off the page, flies into the fire and flares. The page is
then taken out of everything that kept it:

  - the library: its words, so it is never recalled, never part of a thread, never brought as a gift
  - the pencil marks in its margin, theirs and the Fox's
  - the notebook's line about reading it, and the Fox's dreams of it in the notebook's nights
  - the threads on the desk, and the gifts it was given as
  - the browser's own history of it, and the tab itself closes

What stays is that something was burnt, and when: the journal records the burning with no address
and no title, so it does not keep what it was told to forget. A document of theirs in Write is
forgotten the same way, but the file itself is never touched: only the Fox's memory of it burns.
"""
from __future__ import annotations

from .margin import page_key


def same_page(a: str, b: str) -> bool:
    return bool(a) and bool(b) and page_key(a) == page_key(b)


def burn(address: str, library=None, margin=None, notebook=None, threads=None, gifts=None, link=None) -> dict:
    """Forget the page at `address` (a web address, or a file's path) wherever it was kept.
    How much went from each: {"library", "marks", "notebook", "threads", "gifts", "history"}."""
    gone = {"library": 0, "marks": 0, "notebook": 0, "dreams": 0, "threads": 0, "gifts": 0, "history": 0}
    if not address:
        return gone
    key = page_key(address)
    if library is not None:
        rows = library.db.execute("SELECT id, source FROM texts").fetchall()
        doomed = [i for i, source in rows if source == address or page_key(source) == key]
        with library.db:
            for i in doomed:
                library.db.execute("DELETE FROM texts WHERE id = ?", (i,))
                library.db.execute("DELETE FROM words WHERE rowid = ?", (i,))
        gone["library"] = len(doomed)
    if margin is not None:
        with margin._lock, margin.db:
            gone["marks"] = margin.db.execute("DELETE FROM marks WHERE page = ?", (key,)).rowcount
    if notebook is not None:
        keep = [r for r in notebook.rows if not same_page(r.get("url", ""), address)]
        gone["notebook"] = len(notebook.rows) - len(keep)
        if gone["notebook"]:
            notebook.rows[:] = keep
            notebook._rewrite()
            gone["dreams"] = notebook.scrub_dreams()   # (nor does the Fox's night keep having dreamt of it)
    if threads is not None:
        for thread in threads.threads:
            before = len(thread["entries"])
            thread["entries"] = [e for e in thread["entries"] if not same_page(e.get("source", ""), address)]
            gone["threads"] += before - len(thread["entries"])
        if gone["threads"]:
            threads.threads = [t for t in threads.threads if len(t["entries"]) >= 2]
            threads.save()
    if gifts is not None:
        before = len(gifts.given)
        gifts.given = [g for g in gifts.given if not same_page(g.get("source", ""), address)]
        gone["gifts"] = before - len(gifts.given)
        if gone["gifts"]:
            gifts.save()
    if link is not None and address.startswith(("http://", "https://")):
        try:
            gone["history"] = int(link.request(timeout=4, forget_url=address) or 0)
        except Exception:   # (the browser gone: its history is its own to clear)
            gone["history"] = 0
    return gone


def told(gone: dict) -> str:
    """What burnt, in a few words, for the journal: counts only, never what it was."""
    return ", ".join(f"{n} {what}" for what, n in gone.items() if n) or "nothing kept"
