"""Pictures the Fox finds for someone: a contact sheet of the candidates, numbered, so its mind
chooses by what each one shows rather than by its title (a file called "pipetting in the
laboratory" can be one man's portrait); and the one it chose, fetched to a file, for Write to
put into their document.

The sheet is drawn with GdkPixbuf and cairo, there on the desktop; where they are not (the tests
on a Mac), there is no sheet and it chooses by the words alone.
"""
from __future__ import annotations

import hashlib
import os
import re
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

AGENT = "CharacterOS/1.0 (a desktop companion; research for its person)"
CELL = (240, 180)        # one picture on the sheet, at most
COLUMNS = 4
MOST_ON_SHEET = 16
SHEET_WIDTH = 250        # (Commons makes thumbnails only at its own widths: 250, 330, 500, 960, 1280...)


def fetch_bytes(url, timeout=8.0, most=6_000_000):
    """The file at `url` (a picture), or None."""
    if not str(url).startswith(("https://", "http://")):
        return None
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": AGENT}), timeout=timeout) as answer:
            data = answer.read(most + 1)
            return data if len(data) <= most else None
    except (OSError, ValueError):
        return None


def sized(thumb, width):
    """A Commons thumbnail's address for another width (".../480px-Name.jpg" -> ".../960px-Name.jpg")."""
    return re.sub(r"/(\d+)px-", f"/{int(width)}px-", str(thumb or ""), count=1)


def _pixbuf(data, w, h):
    import gi
    gi.require_version("GdkPixbuf", "2.0")
    from gi.repository import GdkPixbuf, GLib
    loader = GdkPixbuf.PixbufLoader()
    try:
        loader.write(data)
        loader.close()
    except GLib.Error:
        return None
    pixbuf = loader.get_pixbuf()
    if pixbuf is None:
        return None
    scale = min(w / pixbuf.get_width(), h / pixbuf.get_height(), 1.0)
    return pixbuf.scale_simple(max(1, round(pixbuf.get_width() * scale)), max(1, round(pixbuf.get_height() * scale)),
                               GdkPixbuf.InterpType.BILINEAR)


def sheet(pictures, fetch=fetch_bytes):
    """The candidates' thumbnails on one PNG, each numbered as in `pictures` (its index), or None
    (nothing to draw them with, or none of them came)."""
    try:
        import cairo
        import gi
        gi.require_version("Gdk", "4.0")
        from gi.repository import Gdk
    except (ImportError, ValueError):
        return None
    pictures = list(pictures)[:MOST_ON_SHEET]
    with ThreadPoolExecutor(max_workers=8) as pool:
        datas = list(pool.map(lambda p: fetch(sized(p.get("thumb"), SHEET_WIDTH)) if p.get("thumb") else None, pictures))
    if not any(datas):
        return None
    w, h = CELL
    rows = (len(pictures) + COLUMNS - 1) // COLUMNS
    surface = cairo.ImageSurface(cairo.FORMAT_RGB24, COLUMNS * (w + 8) + 8, rows * (h + 8) + 8)
    cr = cairo.Context(surface)
    cr.set_source_rgb(0.15, 0.15, 0.17)
    cr.paint()
    for n, data in enumerate(datas):
        x, y = 8 + (n % COLUMNS) * (w + 8), 8 + (n // COLUMNS) * (h + 8)
        pixbuf = _pixbuf(data, w, h) if data else None
        if pixbuf is not None:
            cr.save()
            Gdk.cairo_set_source_pixbuf(cr, pixbuf, x + (w - pixbuf.get_width()) / 2, y + (h - pixbuf.get_height()) / 2)
            cr.paint()
            cr.restore()
        cr.set_source_rgb(0.91, 0.47, 0.16)   # its number, on an orange tab in the corner
        cr.rectangle(x, y, 34, 26)
        cr.fill()
        cr.set_source_rgb(1, 1, 1)
        cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
        cr.set_font_size(17)
        cr.move_to(x + 6, y + 19)
        cr.show_text(str(n))
    out = []
    surface.write_to_png(_Sink(out))
    return b"".join(out)


class _Sink:
    def __init__(self, out):
        self.out = out

    def write(self, data):
        self.out.append(bytes(data))
        return len(data)


def keep(picture, folder=None, width=960, fetch=fetch_bytes):
    """The chosen picture fetched to a file of its own (a Commons copy `width` wide, or the thumbnail if
    there is none that wide): its path, or None."""
    folder = Path(folder or os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"),
                                         "characteros", "pictures"))
    for url in (sized(picture.get("thumb"), width), picture.get("thumb")):
        data = fetch(url) if url else None
        if not data:
            continue
        kind = "png" if data[:8] == b"\x89PNG\r\n\x1a\n" else "gif" if data[:4] == b"GIF8" else "jpg"
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{hashlib.sha1(data).hexdigest()[:16]}.{kind}"
        path.write_bytes(data)
        return path
    return None


def credit(picture) -> str:
    """The line under it: what it is, by whom, its licence and where from."""
    title = re.sub(r"\.(jpe?g|png|gif|svg|tiff?|webp)$", "", str(picture.get("title") or ""), flags=re.I).replace("_", " ")
    by = re.sub(r"\s+", " ", str(picture.get("by") or "")).strip(" .")
    bits = [title.strip()] + ([f"by {by}"] if by else []) + [str(picture.get("licence") or "free to use"), "Wikimedia Commons"]
    return ", ".join(b for b in bits if b)
