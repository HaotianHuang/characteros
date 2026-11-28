#!/usr/bin/env python3
"""Write: the desktop's word processor, made for two at once.

A page on a desk: styles (title, headings, quote, code), fonts and sizes, bold, italic, underline,
strike-through, ink and highlighter colours, alignment, bulleted and numbered lists that indent,
page size and margins, find and replace, a word count. It opens and saves Word documents (.docx),
and plain text and Markdown too (desktop/wordfile.py). Your work saves itself as you go.

You have your caret, the Fox has its own: an orange bar with its name on a little flag. When it
writes into your text it goes to its place and types there, a letter at a time, in the look of the
words around it, while you carry on typing wherever you are; neither caret moves the other. What
it has just written is washed in its orange for a few seconds, so you can see what is its.

Pencil notes in the margin (Act II, chard/margin.py): pick out some words and press the pencil
(Ctrl+Alt+M) to write a line beside them, kept by the document's path, there again whenever it is
open; the Fox's notes, when you ask it, the same. "rub out" forgets one for good.

The Fox reaches it through a small local socket ($XDG_RUNTIME_DIR/characteros-write-<pid>.sock,
chard/writing.py): it can read the text and where both carets are, and hand it edits to type.
Nothing else can: the socket is in the session's own private folder.

  python3 desktop/write.py [file]
"""
import atexit
import json
import math
import os
import re
import socket
import sys
import threading
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Gsk", "4.0")
gi.require_version("GdkPixbuf", "2.0")
gi.require_version("Graphene", "1.0")
gi.require_version("Pango", "1.0")
from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Graphene, Gsk, Gtk, Pango  # noqa: E402

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
import wordfile as wf  # noqa: E402
from chard.apptext import apply_to  # noqa: E402
from chard.margin import Margin, default_path as margin_path  # noqa: E402
from chard.writing import human_gap, socket_path  # noqa: E402

APP_ID = "org.characteros.Write"
ORANGE = "#e8772a"
PACE_MS = 22            # how quickly the Fox types, a letter at a time
FRESH_SECONDS = 4       # how long what it has just written stays washed in its colour
DPI = 96                # (pixels to an inch, on the page as on paper)
PICTURE_WIDTH = 480     # how wide a picture put into the text shows, at most (5 inches)
DESK = 36               # the desk round the page, in pixels
NOTE_WIDTH = 200        # a pencil note in the margin, at most this wide (narrower if the margin is)
PAGE_INCHES = {"letter": (8.5, 11), "a4": (8.27, 11.69)}
FONTS = ["Times New Roman", "Georgia", "Arial", "Inter", "DejaVu Serif", "DejaVu Sans", "Cantarell", "Courier New"]
SIZES = [8, 9, 10, 10.5, 11, 12, 14, 16, 18, 20, 24, 28, 32, 36, 48, 72]
INKS = [(None, "Ink"), ("#e8772a", "Fox orange"), ("#b03a2e", "Brick"), ("#2e7d4f", "Forest"), ("#2a6fb0", "Lake"),
        ("#7b3fa0", "Plum"), ("#5b6770", "Slate"), ("#3a1e10", "Bark")]
MARKERS = [(None, "No highlight"), ("#fff2a8", "Lemon"), ("#ffd9b8", "Peach"), ("#c8f0d2", "Mint"), ("#cfe6ff", "Sky"),
           ("#e6d6ff", "Lilac"), ("#ffd1dc", "Rose"), ("#e4e4e4", "Pebble")]
MARGIN_PRESETS = [("normal", "Normal", "1″ all round"), ("moderate", "Moderate", "1″ top and bottom, ¾″ sides"),
                  ("narrow", "Narrow", "½″ all round"), ("wide", "Wide", "2″ at the sides")]
NEXT_STYLE = {"title": "normal", "subtitle": "normal", "h1": "normal", "h2": "normal", "h3": "normal"}
PARA_KINDS = ("style", "align", "list", "indent", "pad")
CHAR_KINDS = ("font", "size", "color", "hl")
PLAIN_PARA = {"style": "normal", "align": "left", "list": "", "indent": 0}
CSS = """
window { background: #e9e4dc; }
.pencil-note { border-left: 1.5px solid #9a9ea6; padding: 1px 0 2px 8px; background: rgba(253, 251, 247, 0.92); }
.pencil-note .note { font-family: Georgia, serif; font-style: italic; font-size: 10pt; color: #4f535a; }
.pencil-note .by { font-family: sans-serif; font-size: 7.5pt; font-weight: 600; color: #8a8e96; }
.pencil-note button { font-family: sans-serif; font-size: 7.5pt; color: #a2a6ad; min-height: 0; min-width: 0; padding: 0 4px;
                      background: none; border: none; box-shadow: none; }
.pencil-dot { font-family: Georgia, serif; font-size: 11pt; color: #6d717a; }
.pencil-note.slip { background: #fdfbf7; padding: 3px 8px 4px 8px; box-shadow: 0 1px 3px rgba(60, 50, 40, 0.22); }
.pencil-note.paw { border-left: 0; padding-left: 0; background: none; box-shadow: none; }
textview.page, textview.page text { background: #e9e4dc; color: #24212b; }
textview.page { font-family: "Times New Roman", serif; font-size: 12pt; }
textview.page text selection { background: rgba(232, 119, 42, 0.28); color: inherit; }
.bar { background: #f7f3ec; border-bottom: 1px solid #ddd3c4; padding: 4px 6px; }
.bar button, .bar menubutton > button, .bar dropdown > button { min-height: 26px; min-width: 22px; padding: 2px 4px; }
.bar button:checked { background: #f6dcc6; color: #8a3f12; }
.bar .wordmark { font-weight: 800; color: #c55f1c; letter-spacing: 1px; margin: 0 8px 0 4px; }
.sep { min-width: 1px; background: #ddd3c4; margin: 5px 3px; }
.status { background: #f7f3ec; border-top: 1px solid #ddd3c4; padding: 3px 14px; font-size: 9pt; color: #6b5a50; }
.status .fox { color: #c55f1c; font-weight: bold; }
.findbar { background: #fbf8f3; border-bottom: 1px solid #ddd3c4; padding: 4px 10px; }
.swatch { min-width: 24px; min-height: 24px; border-radius: 12px; padding: 0; border: 1px solid rgba(0,0,0,0.15); }
.swatch-none { background: #ffffff; }
.pagebox { padding: 10px; }
.pagebox .preset { padding: 6px 10px; }
"""


def rgba(spec):
    colour = Gdk.RGBA()
    colour.parse(spec)
    return colour


def rect(x, y, w, h):
    return Graphene.Rect().init(x, y, w, h)


def roman(n):
    out = ""
    for value, letters in ((1000, "m"), (900, "cm"), (500, "d"), (400, "cd"), (100, "c"), (90, "xc"), (50, "l"),
                           (40, "xl"), (10, "x"), (9, "ix"), (5, "v"), (4, "iv"), (1, "i")):
        while n >= value:
            out, n = out + letters, n - value
    return out


def list_label(kind, level, number):
    if kind == "bullet":
        return wf.BULLETS[level % 3]
    form = wf.NUMBERS[level % 3]
    if form == "lowerLetter":
        text = ""
        while number > 0:
            number, rest = divmod(number - 1, 26)
            text = chr(97 + rest) + text
        return text + "."
    return (roman(number) if form == "lowerRoman" else str(number)) + "."


def paw_print(tip):
    """The Fox's paw print, in graphite: a pad and four toes, a little turned, as if it had walked there."""
    area = Gtk.DrawingArea(content_width=22, content_height=22, tooltip_text=tip, halign=Gtk.Align.START)

    def draw(_area, cr, w, h):
        cr.translate(w / 2, h / 2)
        cr.rotate(-0.25)
        cr.translate(-12, -12)
        cr.set_source_rgba(0.43, 0.44, 0.48, 0.85)
        for cx, cy, rx, ry in ((12, 16, 5.2, 4.4), (5.2, 10.4, 2, 2.6), (9.4, 6.6, 2, 2.7), (14.6, 6.6, 2, 2.7), (18.8, 10.4, 2, 2.6)):
            cr.save()
            cr.translate(cx, cy)
            cr.scale(rx, ry)
            cr.arc(0, 0, 1, 0, 6.2832)
            cr.restore()
            cr.fill()
    area.set_draw_func(draw)
    return area


class Page(Gtk.TextView):
    """The page: draws the sheet of paper under the words, the bullets and numbers beside them,
    and the Fox's caret, an orange bar with its name on a flag."""

    def __init__(self, doc):
        super().__init__()
        self.doc = doc
        self._width = 0

    def do_size_allocate(self, width, height, baseline):
        Gtk.TextView.do_size_allocate(self, width, height, baseline)
        if width != self._width:
            self._width = width
            GLib.idle_add(self.doc.relayout)

    def do_snapshot_layer(self, layer, snapshot):
        if layer == Gtk.TextViewLayer.BELOW_TEXT:
            self._paper(snapshot)
        else:
            self._lists(snapshot)
            if self.doc.fox_shown:
                self._fox(snapshot)

    def _paper(self, snapshot):
        d = self.doc
        x, w = d.sheet
        page_h = PAGE_INCHES[d.page_size][1] * DPI * d.shrink
        top_m, _r, bottom_m, _l = (m * DPI * d.shrink for m in d.margins)
        y0 = DESK - self.get_top_margin()   # (the text's own coordinates start below the top margin)
        last_y, last_h = self.get_line_yrange(self.get_buffer().get_end_iter())
        body = max(1.0, page_h - top_m - bottom_m)
        pages = max(1, math.ceil((last_y + last_h - (y0 + top_m)) / body))
        height = max(page_h, top_m + pages * body + bottom_m)
        sheet = rect(x, y0, w, height)
        snapshot.append_outset_shadow(Gsk.RoundedRect().init_from_rect(sheet, 2), rgba("rgba(70,45,25,0.20)"), 0, 3, 1, 14)
        snapshot.append_color(rgba("#fffdf9"), sheet)
        for k in range(1, pages):   # where each next page would begin, on paper
            y = y0 + top_m + k * body
            for dx in range(int(x + 12), int(x + w - 12), 12):
                snapshot.append_color(rgba("rgba(140,110,90,0.35)"), rect(dx, y, 6, 1))
            label = self.create_pango_layout(f"page {k + 1}")
            label.set_font_description(Pango.FontDescription.from_string("Sans 7"))
            lw, lh = label.get_pixel_size()
            snapshot.save()
            snapshot.translate(Graphene.Point().init(x + w - lw - 14, y - lh - 2))
            snapshot.append_layout(label, rgba("rgba(140,110,90,0.7)"))
            snapshot.restore()

    def _lists(self, snapshot):
        d = self.doc
        visible = self.get_visible_rect()
        first, _top = self.get_line_at_y(visible.y)
        last, _top = self.get_line_at_y(visible.y + visible.height)
        for line in range(first.get_line(), last.get_line() + 1):
            look = d.para_look(line)
            if not look["list"]:
                continue
            start = d.line_start(line)
            where = self.get_iter_location(start)
            size = d.char_look(start).get("size") or wf.STYLES.get(look["style"], wf.STYLES["normal"])["size"]
            label = self.create_pango_layout(list_label(look["list"], look["indent"], d.list_number(line)))
            label.set_font_description(Pango.FontDescription.from_string(f"Times New Roman {size}"))
            lw, lh = label.get_pixel_size()
            snapshot.save()
            snapshot.translate(Graphene.Point().init(where.x - lw - 9, where.y + where.height - lh))
            snapshot.append_layout(label, rgba("#9a5b34"))
            snapshot.restore()

    def _fox(self, snapshot):
        where = self.get_iter_location(self.get_buffer().get_iter_at_mark(self.doc.fox))
        snapshot.append_color(rgba(ORANGE), rect(where.x - 1, where.y, 2.5, where.height))
        layout = self.create_pango_layout("Fox" + (" ✎" if self.doc.typing() else ""))
        layout.set_font_description(Pango.FontDescription.from_string("Sans Bold 8"))
        w, h = layout.get_pixel_size()
        top = where.y - h - 5 if where.y >= h + 5 else where.y + where.height + 1
        snapshot.append_color(rgba(ORANGE), rect(where.x - 1, top, w + 10, h + 4))
        snapshot.save()
        snapshot.translate(Graphene.Point().init(where.x + 4, top + 2))
        snapshot.append_layout(layout, rgba("#ffffff"))
        snapshot.restore()


class Document:
    """One window: its text and its look, its file, your caret and the Fox's."""

    def __init__(self, app, path=None, waiting=None):
        self.app = app
        self.path = Path(path).expanduser() if path else None
        self.page_size, self.margins = "letter", list(wf.MARGINS["normal"])
        self.buffer = Gtk.TextBuffer()
        self.buffer.set_enable_undo(True)
        self.table = self.buffer.get_tag_table()
        self.names = {k: set() for k in PARA_KINDS + CHAR_KINDS}
        self.base_left, self.sheet, self.shrink = 0, (DESK, 816), 1.0
        for key in wf.STYLES:   # (made first, so a word's own look wins over its paragraph's)
            self.tag(f"style:{key}")
        self.fresh = self.buffer.create_tag("fox-fresh", background_rgba=rgba(ORANGE + "40"))
        self.hit = self.buffer.create_tag("find-hit", background="#ffe9a8")
        self.fox = self.buffer.create_mark("fox", self.buffer.get_end_iter(), False)   # (it moves on as it types)
        self.fox_shown = False
        self.jobs = []          # [{"edit", "put" (once begun), "at" (how much of it is in)}]
        self.timer = self.save_soon = self.count_soon = None
        self.dirty = False
        self.on_disk = None     # (size, mtime) of the file as it last loaded or saved it: to notice another change
        self.typing_look = {}   # what the next letter they type will look like
        self.pending = None     # (mark, look): an empty paragraph's look, until there is a letter to carry it
        self._loading = self._fox_typing = self._undoing = self._syncing = False
        self._fox_home = None   # (mark, look): where the Fox's edit began, and that paragraph's look
        self.pictures = {}      # each picture in the text (its paintable) -> {"path", "w", "h"}
        # Pencil notes in the margin, kept by the document's path (chard/margin.py), only on a desk where the
        # margin is kept at all (a grown-up's: its file is there).
        self._margin = None      # (the pencil notes kept beside words, chard/margin.py: once the session has begun one)
        self.pencil = self.buffer.create_tag("pencil", underline=Pango.Underline.SINGLE, underline_rgba=rgba("#8a8e96"))
        self.notes = []         # [{"mark", "start", "end" (text marks), "widget", "full" (or only a pencil, if no room)}]
        self.note_boxes = []    # (the notes' boxes in the page, kept and filled again: _note_box)
        self.place_soon = None

        self.window = Gtk.ApplicationWindow(application=app)
        self.window.set_default_size(1120, 780)
        self.window.set_decorated(False)   # (sway draws its title bar; GTK's own would be a second one)
        self.page = Page(self)
        self.page.add_css_class("page")
        self.page.set_buffer(self.buffer)
        self.page.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        scroller = Gtk.ScrolledWindow(vexpand=True)
        scroller.set_child(self.page)
        column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        column.append(self._toolbar())
        column.append(self._findbar())
        column.append(scroller)
        column.append(self._statusbar())
        self.window.set_child(column)
        self._actions()

        self.buffer.connect_after("insert-text", self._inserted)
        self.buffer.connect("changed", self._changed)
        self.buffer.connect("mark-set", self._mark_set)
        for signal in ("undo", "redo"):   # (what comes back comes back in the look around it)
            self.buffer.connect(signal, lambda *_: setattr(self, "_undoing", True))
            self.buffer.connect_after(signal, lambda *_: setattr(self, "_undoing", False))
        keys = Gtk.EventControllerKey()
        keys.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", self._key)
        self.page.add_controller(keys)
        self.window.connect("close-request", self._closing)
        if self.path and self.path.exists():
            self.load(wf.load(self.path))
        self._title()
        self._count()
        self.sync()
        GLib.idle_add(lambda: self.margin_refresh() and False)
        GLib.timeout_add(1000, self._watch_disk)
        self.window.present()
        self.page.grab_focus()
        if waiting:
            GLib.timeout_add(350, lambda: self.wait_here(**waiting) and False)

    def wait_here(self, caret=0, sentence="", within=0):
        """Their caret back where they left it yesterday: in that sentence (found again, if the text has
        moved since), the page scrolled to it, and the sentence lit for a moment, fading."""
        text = self.text()
        at = -1
        if sentence:
            hits, i = [], text.find(sentence)
            while i >= 0 and len(hits) < 50:
                hits.append(i)
                i = text.find(sentence, i + 1)
            if hits:
                at = min(hits, key=lambda i: abs(i - (caret - within))) + max(0, min(within, len(sentence)))
        if at < 0:
            at = max(0, min(int(caret), self.buffer.get_char_count()))
        here = self.buffer.get_iter_at_offset(at)
        self.buffer.place_cursor(here)
        self.page.scroll_to_mark(self.buffer.get_insert(), 0.1, True, 0.0, 0.38)
        self.page.grab_focus()
        start, end = here.copy(), here.copy()
        if sentence and at >= 0:
            start = self.buffer.get_iter_at_offset(max(0, at - max(0, within)))
            end = self.buffer.get_iter_at_offset(min(self.buffer.get_char_count(), start.get_offset() + len(sentence)))
        else:
            if not start.starts_sentence():
                start.backward_sentence_start()
            if not end.ends_sentence():
                end.forward_sentence_end()
        glow = self.table.lookup("yesterday") or self.buffer.create_tag("yesterday")
        self.buffer.apply_tag(glow, start, end)
        steps, ticks = [0], [0]
        full = Gdk.RGBA()
        full.parse("rgba(255, 196, 120, 0.42)")

        def fade():
            ticks[0] += 1
            if not self.window.is_active() and ticks[0] < 6000:
                steps[0] = 0  # (under last night's letter, as it may be: it waits, lit, until they come to it)
                glow.set_property("background-rgba", full)
                return True
            steps[0] += 1
            left = 1.0 - max(0, steps[0] - 18) / 30.0       # (held a moment in front of them, then fading over a few seconds)
            if left <= 0:
                self.buffer.remove_tag(glow, self.buffer.get_start_iter(), self.buffer.get_end_iter())
                return False
            colour = Gdk.RGBA()
            colour.parse(f"rgba(255, 196, 120, {0.42 * left:.3f})")
            glow.set_property("background-rgba", colour)
            return True
        fade()
        GLib.timeout_add(100, fade)
        return {"done": True, "at": at}

    # ---- tags: how the words look -----------------------------------------------------------

    def tag(self, name):
        found = self.table.lookup(name)
        if found is not None:
            return found
        kind, _, value = name.partition(":")
        props = {}
        if name == "b":
            props["weight"] = Pango.Weight.BOLD
        elif name == "i":
            props["style"] = Pango.Style.ITALIC
        elif name == "u":
            props["underline"] = Pango.Underline.SINGLE
        elif name == "s":
            props["strikethrough"] = True
        elif kind == "font":
            props["family"] = value
        elif kind == "size":
            props["size_points"] = float(value)
        elif kind == "color":
            props["foreground"] = value
        elif kind == "hl":
            props["background"] = value
        elif kind == "align":
            props["justification"] = {"center": Gtk.Justification.CENTER, "right": Gtk.Justification.RIGHT,
                                      "justify": Gtk.Justification.FILL}.get(value, Gtk.Justification.LEFT)
        elif kind == "pad":
            props["left_margin"] = self.base_left + int(value)
        elif kind == "style":
            s = wf.STYLES[value]
            props.update(size_points=float(s["size"]), pixels_above_lines=int(s.get("before", 0) * DPI / 72),
                         pixels_below_lines=int(s.get("after", 0) * DPI / 72))
            if s.get("b"):
                props["weight"] = Pango.Weight.BOLD
            if s.get("i"):
                props["style"] = Pango.Style.ITALIC
            if s.get("color"):
                props["foreground"] = s["color"]
            if s.get("font"):
                props["family"] = s["font"]
            if s.get("shade"):
                props["paragraph_background"] = s["shade"]
        made = Gtk.TextTag(name=name, **props)
        self.table.add(made)
        if kind in self.names:
            self.names[kind].add(name)
        return made

    @staticmethod
    def char_names(look):
        names = [k for k in ("b", "i", "u", "s") if look.get(k)]
        names += [f"{k}:{look[k]}" for k in ("font", "color", "hl") if look.get(k)]
        if look.get("size"):
            names.append(f"size:{float(look['size']):g}")
        return names

    def char_look(self, it):
        look = {}
        for t in it.get_tags():
            name = t.props.name or ""
            kind, _, value = name.partition(":")
            if name in ("b", "i", "u", "s"):
                look[name] = True
            elif kind in ("font", "color", "hl"):
                look[kind] = value
            elif kind == "size":
                look["size"] = float(value)
        return look

    @staticmethod
    def _tags_para(it):
        look = dict(PLAIN_PARA)
        for t in it.get_tags():
            kind, _, value = (t.props.name or "").partition(":")
            if kind in ("style", "align", "list"):
                look[kind] = value
            elif kind == "indent":
                look["indent"] = int(value)
        return look

    def line_start(self, line):
        line = max(0, min(line, self.buffer.get_line_count() - 1))
        _ok, it = self.buffer.get_iter_at_line(line)
        return it

    def line_span(self, line):
        """(start, end) offsets of a paragraph's letters (its newline not counted)."""
        start = self.line_start(line)
        end = start.copy()
        if not end.ends_line():
            end.forward_to_line_end()
        return start.get_offset(), end.get_offset()

    def pending_line(self):
        if self.pending is None:
            return -1
        return self.buffer.get_iter_at_mark(self.pending[0]).get_line()

    def para_look(self, line):
        if line == self.pending_line():
            return dict(self.pending[1])
        it = self.line_start(line)
        return dict(PLAIN_PARA) if it.ends_line() else self._tags_para(it)

    @staticmethod
    def _pad(look):
        return (int(look.get("indent") or 0) * 36 + (30 if look.get("list") else 0)
                + int(wf.STYLES.get(look.get("style"), {}).get("indent", 0) * DPI))

    def set_para(self, line, look):
        """A paragraph's look; an empty one keeps it waiting for its first letter."""
        look = {"style": look.get("style") or "normal", "align": look.get("align") or "left",
                "list": look.get("list") or "", "indent": max(0, min(8, int(look.get("indent") or 0)))}
        lo, hi = self.line_span(line)
        if lo == hi:
            if not self._loading:
                self._set_pending(line, look)
            return
        a, b = self.buffer.get_iter_at_offset(lo), self.buffer.get_iter_at_offset(hi)
        for kind in PARA_KINDS:
            for name in self.names[kind]:
                self.buffer.remove_tag_by_name(name, a, b)
        names = [f"style:{look['style']}"]
        if look["align"] != "left":
            names.append(f"align:{look['align']}")
        if look["list"]:
            names.append(f"list:{look['list']}")
        if look["indent"]:
            names.append(f"indent:{look['indent']}")
        if self._pad(look):
            names.append(f"pad:{self._pad(look)}")
        for name in names:
            self.buffer.apply_tag(self.tag(name), a, b)

    def _set_pending(self, line, look):
        self._drop_pending()
        self.pending = (self.buffer.create_mark(None, self.line_start(line), True), look)
        self.page.queue_draw()

    def _drop_pending(self):
        if self.pending is not None:
            self.buffer.delete_mark(self.pending[0])
            self.pending = None

    def set_chars(self, lo, hi, look):
        a, b = self.buffer.get_iter_at_offset(lo), self.buffer.get_iter_at_offset(hi)
        for name in ("b", "i", "u", "s"):
            if self.table.lookup(name) is not None:
                self.buffer.remove_tag_by_name(name, a, b)
        for kind in CHAR_KINDS:
            for name in self.names[kind]:
                self.buffer.remove_tag_by_name(name, a, b)
        for name in self.char_names(look):
            self.buffer.apply_tag(self.tag(name), a, b)

    def list_number(self, line):
        look = self.para_look(line)
        count, k = 1, line - 1
        while k >= 0:
            other = self.para_look(k)
            if not other["list"] or other["indent"] < look["indent"]:
                break
            if other["indent"] == look["indent"]:
                if other["list"] != "number":
                    break
                count += 1
            k -= 1
        return count

    # ---- as they (or the Fox) type --------------------------------------------------------------

    def _inserted(self, _buffer, end, text, _length):
        if self._loading:
            return
        start = end.copy()
        start.backward_chars(len(text))
        s, e = start.get_offset(), end.get_offset()
        if self._fox_typing or self._undoing:   # (in the look of the words it goes among)
            before = start.copy()
            look = self.char_look(before) if before.backward_char() else {}
        else:
            look = self.typing_look
        self.set_chars(s, e, look)
        first, last = start.get_line(), end.get_line()
        waiting = self.pending[1] if self.pending is not None and self.pending_line() == first else None
        carried = None
        for line in range(first, last + 1):
            lo, hi = self.line_span(line)
            if lo == hi:
                continue
            if lo < s:                    # the paragraph was there before: it keeps its look
                carried = self.para_look(line)
            elif lo <= e < hi:            # it begins with the new letters, and goes on with old ones
                carried = self._tags_para(self.buffer.get_iter_at_offset(e))
            elif self._fox_typing and self._fox_home is not None and \
                    self.buffer.get_iter_at_mark(self._fox_home[0]).get_line() == line:
                carried = self._fox_home[1]   # (the paragraph it is rewriting, in the look it had)
            else:                         # all of it new
                carried = waiting or carried or dict(PLAIN_PARA)
            self.set_para(line, carried)
        if waiting is not None:
            self._drop_pending()
        if text.endswith("\n") and not self._fox_typing:   # a new paragraph: in the look that comes next
            lo, hi = self.line_span(last)
            if lo == hi:
                before = self.para_look(last - 1)
                after = dict(before, style=NEXT_STYLE.get(before["style"], before["style"]))
                if after["style"] != before["style"]:
                    after["align"] = "left"
                self._set_pending(last, after)

    def _mark_set(self, _buffer, it, mark):
        if mark is not self.buffer.get_insert():
            return
        if self.pending is not None and it.get_line() != self.pending_line():
            self._drop_pending()
            self.page.queue_draw()
        if not self.buffer.get_has_selection():
            self.typing_look = self._look_for_typing(it)
        self.sync()

    def _look_for_typing(self, it):
        if it.starts_line() and not it.ends_line():
            return self.char_look(it)
        before = it.copy()
        return self.char_look(before) if before.backward_char() else {}

    def _key(self, _controller, keyval, _code, state):
        if state & (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.ALT_MASK):
            return False
        caret = self.buffer.get_iter_at_mark(self.buffer.get_insert())
        line = caret.get_line()
        look = self.para_look(line)
        empty = self.line_span(line)[0] == self.line_span(line)[1]
        if keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter) and look["list"] and empty:
            self.set_para(line, dict(look, list="", indent=0))   # Enter on an empty item: the list ends
            self.sync()
            return True
        if keyval in (Gdk.KEY_Tab, Gdk.KEY_ISO_Left_Tab) and look["list"] and caret.starts_line():
            self.indent(-1 if (state & Gdk.ModifierType.SHIFT_MASK or keyval == Gdk.KEY_ISO_Left_Tab) else 1)
            return True
        if keyval == Gdk.KEY_BackSpace and caret.starts_line() and not self.buffer.get_has_selection() and \
                (look["list"] or look["indent"] or look["style"] in ("quote", "code")):
            if look["list"]:   # (first the bullet goes, then the indent, then the quote)
                self.set_para(line, dict(look, list=""))
            elif look["indent"]:
                self.set_para(line, dict(look, indent=look["indent"] - 1))
            else:
                self.set_para(line, dict(look, style="normal"))
            self.sync()
            self.page.queue_draw()
            return True
        if keyval == Gdk.KEY_Escape and self.finder.get_reveal_child():
            self.close_find()
            return True
        return False

    # ---- formatting, from the toolbar and the keys ----------------------------------------------

    def _selection(self):
        got = self.buffer.get_selection_bounds()
        if got:
            a, b = got
            return a.get_offset(), b.get_offset()
        return None

    def _lines(self):
        got = self.buffer.get_selection_bounds()
        if got:
            a, b = got
            last = b.get_line() - 1 if (b.starts_line() and b.get_line() > a.get_line()) else b.get_line()
            return range(a.get_line(), last + 1)
        line = self.buffer.get_iter_at_mark(self.buffer.get_insert()).get_line()
        return range(line, line + 1)

    def _each_run(self, lo, hi, change):
        """Change the look of each stretch of letters between lo and hi, keeping the rest of it."""
        it = self.buffer.get_iter_at_offset(lo)
        pieces = []
        while it.get_offset() < hi:
            nxt = it.copy()
            nxt.forward_to_tag_toggle(None)
            stop = min(nxt.get_offset(), hi)
            pieces.append((it.get_offset(), stop, self.char_look(it)))
            it = self.buffer.get_iter_at_offset(stop)
        for a, b, look in pieces:
            self.set_chars(a, b, change(dict(look)))

    def toggle_char(self, key, on=None):
        span = self._selection()
        if span is None:
            on = not self.typing_look.get(key) if on is None else on
            self.typing_look = {k: v for k, v in self.typing_look.items() if k != key}
            if on:
                self.typing_look[key] = True
        else:
            if on is None:
                on = not self._all_have(span, key)
            self._each_run(*span, lambda look: {**look, key: True} if on else {k: v for k, v in look.items() if k != key})
        self.sync()

    def _all_have(self, span, key):
        it = self.buffer.get_iter_at_offset(span[0])
        while it.get_offset() < span[1]:
            if not self.char_look(it).get(key):
                return False
            it.forward_char()
        return True

    def set_char(self, key, value):
        span = self._selection()

        def change(look):
            if value in (None, ""):
                look.pop(key, None)
            else:
                look[key] = value
            return look
        if span is None:
            self.typing_look = change(dict(self.typing_look))
        else:
            self._each_run(*span, change)
        self.sync()
        self.page.grab_focus()

    def set_para_look(self, **change):
        for line in self._lines():
            self.set_para(line, dict(self.para_look(line), **change))
        self.sync()
        self.page.queue_draw()
        self.page.grab_focus()

    def toggle_list(self, kind):
        lines = list(self._lines())
        off = all(self.para_look(n)["list"] == kind for n in lines)
        for line in lines:
            self.set_para(line, dict(self.para_look(line), list="" if off else kind))
        self.sync()
        self.page.queue_draw()
        self.page.grab_focus()

    def indent(self, by):
        for line in self._lines():
            look = self.para_look(line)
            self.set_para(line, dict(look, indent=max(0, min(8, look["indent"] + by))))
        self.sync()
        self.page.queue_draw()
        self.page.grab_focus()

    def clear_formatting(self):
        span = self._selection()
        if span is not None:
            self.set_chars(*span, {})
        self.typing_look = {}
        for line in self._lines():
            self.set_para(line, PLAIN_PARA)
        self.sync()
        self.page.queue_draw()

    # ---- the page: size, margins, and laying it out on the desk --------------------------------

    def relayout(self):
        width = self.page.get_width()
        if width <= 0:
            return False
        page_w = PAGE_INCHES[self.page_size][0] * DPI
        sheet_w = min(page_w, max(200, width - 2 * DESK))
        self.shrink = sheet_w / page_w
        x = max(DESK, (width - sheet_w) / 2)
        top, right, bottom, left = (m * DPI * self.shrink for m in self.margins)
        self.sheet = (x, sheet_w)
        self.base_left = int(x + left)
        self.page.set_left_margin(self.base_left)
        self.page.set_right_margin(int(max(0, width - x - sheet_w) + right))
        self.page.set_top_margin(int(DESK + top))
        self.page.set_bottom_margin(int(DESK + bottom))
        for name in self.names["pad"]:
            self.table.lookup(name).props.left_margin = self.base_left + int(name.split(":")[1])
        self.page.queue_draw()
        self._page_label()
        self.place_notes()
        return False

    def set_page(self, size=None, margins=None):
        if size:
            self.page_size = size
        if margins:
            self.margins = [max(0.0, min(3.0, round(float(m), 2))) for m in margins]
        self._changed()
        self.relayout()

    # ---- the file -------------------------------------------------------------------------------

    def model(self):
        """The document as it stands (desktop/wordfile.py's form)."""
        paragraphs = []
        for line in range(self.buffer.get_line_count()):
            lo, hi = self.line_span(line)
            runs, it = [], self.buffer.get_iter_at_offset(lo)
            while it.get_offset() < hi:
                nxt = it.copy()
                nxt.forward_to_tag_toggle(None)
                stop = self.buffer.get_iter_at_offset(min(nxt.get_offset(), hi))
                look, at = self.char_look(it), it.get_offset()
                for n, piece in enumerate(self.buffer.get_slice(it, stop, True).split(wf.PICTURE)):
                    if n:   # (a picture in the text, where the piece before it ends)
                        info = self.pictures.get(self.buffer.get_iter_at_offset(at).get_paintable())
                        if info:
                            runs.append({"text": wf.PICTURE, "picture": dict(info)})
                        at += 1
                    if piece:
                        runs.append({"text": piece, **look})
                        at += len(piece)
                it = stop
            paragraphs.append({**self.para_look(line), "runs": wf.tidy_runs(runs)})
        return {"page": self.page_size, "margins": list(self.margins), "paragraphs": paragraphs}

    def load(self, doc):
        self._loading = True
        self._drop_pending()
        self.buffer.begin_irreversible_action()
        self.buffer.set_text("")
        self.page_size = doc.get("page") if doc.get("page") in PAGE_INCHES else "letter"
        self.margins = list(doc.get("margins") or wf.MARGINS["normal"])
        for n, p in enumerate(doc["paragraphs"]):
            if n:
                self.buffer.insert(self.buffer.get_end_iter(), "\n")
            for r in p.get("runs") or []:
                at = self.buffer.get_char_count()
                if r.get("picture"):
                    self._put_picture(self.buffer.get_end_iter(), r["picture"])
                    continue
                self.buffer.insert(self.buffer.get_end_iter(), r["text"])
                self.set_chars(at, self.buffer.get_char_count(), r)
            self.set_para(n, p)
        self.buffer.end_irreversible_action()
        self.buffer.place_cursor(self.buffer.get_start_iter())
        self._loading = False
        self.dirty = False
        self.on_disk = self._disk()
        self.relayout()

    def _disk(self):
        try:
            st = self.path.stat() if self.path else None
            return (st.st_size, st.st_mtime_ns) if st else None
        except OSError:
            return None

    def _watch_disk(self):
        """Every second: the file changed on disk by something else (the Fox's work put back,
        another program) while there is nothing unsaved here: what is on disk now is shown."""
        if self not in self.app.docs:
            return False   # (closed)
        now = self._disk()
        if now is not None and self.on_disk is not None and now != self.on_disk and not self.dirty \
                and self.save_soon is None and not self.jobs:
            try:
                self.load(wf.load(self.path))
                self._count()
                self.saved_label.set_text("Changed on disk: shown as it is now")
            except (OSError, ValueError) as e:
                self.on_disk = now
                print(f"could not reload {self.path}: {e}", flush=True)
        return True

    def _title(self):
        name = self.path.stem if self.path else "Untitled"
        self.window.set_title(f"{name} - Write")
        kind = self.path.suffix.lower() if self.path else ".docx"
        self.format_label.set_text({".docx": "Word document", ".md": "Markdown (looks kept simply)"}.get(
            kind, "Plain text: looks aren't kept (Save as… .docx keeps them)"))

    def _changed(self, *_):
        if self.notes and self.place_soon is None:   # (the words moved: their notes go with them)
            self.place_soon = GLib.timeout_add(180, self._place_later)
        if self._loading:
            return
        self.dirty = True
        if self.save_soon is not None:
            GLib.source_remove(self.save_soon)
        self.save_soon = GLib.timeout_add(1500, self._save_now)
        if self.count_soon is None:
            self.count_soon = GLib.timeout_add(300, self._count)

    def _save_now(self):
        self.save_soon = None
        self.save()
        return False

    def save(self, to=None):
        if to is not None:
            self.path, self.dirty = Path(to), True
            if not self.path.suffix:
                self.path = self.path.with_suffix(".docx")
            self._title()
        if not self.dirty:
            return
        if self.path is None:   # (the first words: it is given a name in Documents)
            folder = Path.home() / "Documents"
            folder.mkdir(parents=True, exist_ok=True)
            n, self.path = 1, folder / "Untitled.docx"
            while self.path.exists():
                n += 1
                self.path = folder / f"Untitled {n}.docx"
            self._title()
        try:
            wf.save(self.model(), self.path, title=self.path.stem)
            self.dirty = False
            self.on_disk = self._disk()
            self.saved_label.set_text("Saved")
        except OSError as e:
            self.saved_label.set_text(f"Not saved: {e.strerror or e}")

    def _closing(self, *_):
        self.save()
        if self in self.app.docs:
            self.app.docs.remove(self)
        return False

    def open_dialog(self):
        dialog = Gtk.FileDialog(title="Open")
        dialog.set_filters(self._filters())
        dialog.open(self.window, None, self._opened)

    def _opened(self, dialog, result):
        try:
            chosen = dialog.open_finish(result)
        except GLib.Error:
            return
        if chosen is None:
            return
        if self.path is None and not self.buffer.get_char_count():   # (an empty window: it opens here)
            self.path = Path(chosen.get_path())
            self.load(wf.load(self.path))
            self._title()
            self._count()
        else:
            self.app.docs.append(Document(self.app, chosen.get_path()))

    def save_as_dialog(self):
        dialog = Gtk.FileDialog(title="Save as")
        dialog.set_filters(self._filters())
        dialog.set_initial_name((self.path.stem if self.path else "Untitled") + ".docx")
        if self.path is not None:
            dialog.set_initial_folder(Gio.File.new_for_path(str(self.path.parent)))
        dialog.save(self.window, None, self._saved_as)

    def _saved_as(self, dialog, result):
        try:
            chosen = dialog.save_finish(result)
        except GLib.Error:
            return
        if chosen is not None:
            self.save(to=chosen.get_path())

    @staticmethod
    def _filters():
        store = Gio.ListStore.new(Gtk.FileFilter)
        for name, patterns in (("Word documents", ["*.docx"]), ("Plain text", ["*.txt"]), ("Markdown", ["*.md"]),
                               ("Everything", ["*"])):
            f = Gtk.FileFilter(name=name)
            for p in patterns:
                f.add_pattern(p)
            store.append(f)
        return store

    # ---- the toolbar, the find bar, the status line ---------------------------------------------

    def _button(self, icon, tip, do, toggle=False):
        b = Gtk.ToggleButton() if toggle else Gtk.Button()
        b.set_icon_name(icon)
        b.set_tooltip_text(tip)
        b.add_css_class("flat")
        b.set_focus_on_click(False)
        b.connect("toggled" if toggle else "clicked", lambda *_: None if self._syncing else do())
        return b

    @staticmethod
    def _sep():
        s = Gtk.Box()
        s.add_css_class("sep")
        return s

    def _toolbar(self):
        bar = Gtk.Box(spacing=0)
        bar.add_css_class("bar")
        mark = Gtk.Label(label="WRITE")
        mark.add_css_class("wordmark")
        bar.append(mark)
        menu = Gio.Menu()
        for label, action in (("New window", "win.new"), ("Open…", "win.open"), ("Save", "win.save"),
                              ("Save as… (.docx, .txt, .md)", "win.save-as"), ("Find and replace", "win.find")):
            menu.append(label, action)
        files = Gtk.MenuButton(icon_name="open-menu-symbolic", menu_model=menu, tooltip_text="File")
        files.add_css_class("flat")
        bar.append(files)
        pencil = Gtk.Button(label="✎", tooltip_text="A note in the margin, by the words picked out (Ctrl+Alt+M)")
        pencil.add_css_class("flat")
        pencil.connect("clicked", lambda *_: self.margin_note())
        pencil.set_visible(self.margin is not None)
        bar.append(pencil)
        bar.append(self._button("edit-undo-symbolic", "Undo (Ctrl+Z)", self.buffer.undo))
        bar.append(self._button("edit-redo-symbolic", "Redo (Ctrl+Shift+Z)", self.buffer.redo))
        bar.append(self._sep())

        self.style_pick = Gtk.DropDown.new_from_strings([label for _k, label in wf.STYLE_LABELS])
        self.style_pick.set_tooltip_text("Paragraph style (Ctrl+0, Ctrl+1, Ctrl+2, Ctrl+3)")
        self.style_pick.connect("notify::selected", lambda *_: None if self._syncing else
                                self.set_para_look(style=wf.STYLE_LABELS[self.style_pick.get_selected()][0]))
        bar.append(self.style_pick)
        self.font_pick = Gtk.DropDown.new_from_strings(FONTS)
        self.font_pick.set_tooltip_text("Font")
        self.font_pick.connect("notify::selected", lambda *_: None if self._syncing else
                               self.set_char("font", None if self.font_pick.get_selected() == 0 else FONTS[self.font_pick.get_selected()]))
        bar.append(self.font_pick)
        self.size_pick = Gtk.DropDown.new_from_strings([f"{s:g}" for s in SIZES])
        self.size_pick.set_tooltip_text("Size, in points")
        self.size_pick.connect("notify::selected", lambda *_: None if self._syncing else
                               self.set_char("size", SIZES[self.size_pick.get_selected()]))
        bar.append(self.size_pick)
        bar.append(self._sep())

        self.toggles = {}
        for key, icon, tip in (("b", "format-text-bold-symbolic", "Bold (Ctrl+B)"),
                               ("i", "format-text-italic-symbolic", "Italic (Ctrl+I)"),
                               ("u", "format-text-underline-symbolic", "Underline (Ctrl+U)"),
                               ("s", "format-text-strikethrough-symbolic", "Strike through (Ctrl+D)")):
            self.toggles[key] = self._button(icon, tip, lambda key=key: self.toggle_char(key, self.toggles[key].get_active()), toggle=True)
            bar.append(self.toggles[key])
        self.ink_label = Gtk.Label(use_markup=True)
        bar.append(self._palette(self.ink_label, "Ink colour", INKS, "color"))
        self.marker_label = Gtk.Label(use_markup=True)
        bar.append(self._palette(self.marker_label, "Highlighter", MARKERS, "hl"))
        self._paint_palettes({})
        bar.append(self._sep())

        self.aligns = {}
        for key, icon, tip in (("left", "format-justify-left-symbolic", "Align left (Ctrl+L)"),
                               ("center", "format-justify-center-symbolic", "Centre (Ctrl+E)"),
                               ("right", "format-justify-right-symbolic", "Align right (Ctrl+R)"),
                               ("justify", "format-justify-fill-symbolic", "Justify (Ctrl+J)")):
            self.aligns[key] = self._button(icon, tip, lambda key=key: self.set_para_look(align=key), toggle=True)
            bar.append(self.aligns[key])
        bar.append(self._sep())
        self.list_buttons = {
            "bullet": self._button("view-list-bullet-symbolic", "Bulleted list (Ctrl+Shift+8)", lambda: self.toggle_list("bullet"), toggle=True),
            "number": self._button("view-list-ordered-symbolic", "Numbered list (Ctrl+Shift+7)", lambda: self.toggle_list("number"), toggle=True)}
        bar.append(self.list_buttons["bullet"])
        bar.append(self.list_buttons["number"])
        bar.append(self._button("format-indent-less-symbolic", "Indent less (Ctrl+[)", lambda: self.indent(-1)))
        bar.append(self._button("format-indent-more-symbolic", "Indent more (Ctrl+])", lambda: self.indent(1)))
        bar.append(self._sep())
        bar.append(self._button("edit-clear-all-symbolic", "Clear formatting (Ctrl+Space)", self.clear_formatting))
        bar.append(self._page_button())
        bar.append(self._button("edit-find-symbolic", "Find and replace (Ctrl+F)", self.open_find))
        holder = Gtk.ScrolledWindow(vscrollbar_policy=Gtk.PolicyType.NEVER, hscrollbar_policy=Gtk.PolicyType.AUTOMATIC)
        holder.set_propagate_natural_height(True)
        holder.set_child(bar)
        return holder

    def _palette(self, label, tip, colours, key):
        pop = Gtk.Popover()
        grid = Gtk.Grid(column_spacing=6, row_spacing=6, margin_top=8, margin_bottom=8, margin_start=8, margin_end=8)
        rules = []
        for n, (value, name) in enumerate(colours):
            b = Gtk.Button(tooltip_text=name)
            b.add_css_class("swatch")
            if value:
                b.add_css_class(f"sw-{key}-{n}")
                rules.append(f".sw-{key}-{n} {{ background: {value}; }}")
            else:
                b.add_css_class("swatch-none")
                b.set_child(Gtk.Label(label="✕"))
            b.connect("clicked", lambda _b, value=value: (pop.popdown(), self.set_char(key, value)))
            grid.attach(b, n % 4, n // 4, 1, 1)
        provider = Gtk.CssProvider()
        provider.load_from_string("\n".join(rules))
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        pop.set_child(grid)
        button = Gtk.MenuButton(popover=pop, tooltip_text=tip)
        button.set_child(label)
        button.add_css_class("flat")
        return button

    def _paint_palettes(self, look):
        ink = look.get("color") or "#24212b"
        self.ink_label.set_markup(f'<span size="large" weight="bold" underline="single" underline_color="{ink}" foreground="{ink}">A</span>')
        marker = look.get("hl") or "#fff2a8"
        self.marker_label.set_markup(f'<span background="{marker}" weight="bold"> ab </span>')

    def _page_button(self):
        pop = Gtk.Popover()
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        box.add_css_class("pagebox")
        size_row = Gtk.Box(spacing=6)
        size_row.append(Gtk.Label(label="Paper", xalign=0, hexpand=True))
        self.paper_pick = Gtk.DropDown.new_from_strings(["Letter (8½ × 11″)", "A4 (210 × 297 mm)"])
        self.paper_pick.connect("notify::selected", lambda *_: None if self._syncing else
                                self.set_page(size=("letter", "a4")[self.paper_pick.get_selected()]))
        size_row.append(self.paper_pick)
        box.append(size_row)
        box.append(Gtk.Label(label="Margins", xalign=0))
        presets = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=2)
        for key, name, hint in MARGIN_PRESETS:
            b = Gtk.Button(tooltip_text=hint)
            b.add_css_class("preset")
            b.set_child(Gtk.Label(label=f"<b>{name}</b>\n<small>{hint}</small>", use_markup=True, xalign=0))
            b.connect("clicked", lambda _b, key=key: (self.set_page(margins=wf.MARGINS[key]), self._sync_page()))
            presets.append(b)
        box.append(presets)
        grid = Gtk.Grid(column_spacing=8, row_spacing=4)
        self.margin_spins = []
        for n, side in enumerate(("Top", "Right", "Bottom", "Left")):
            spin = Gtk.SpinButton.new_with_range(0, 3, 0.05)
            spin.set_digits(2)
            spin.connect("value-changed", self._margin_spun)
            grid.attach(Gtk.Label(label=f"{side} (inches)", xalign=0), (n % 2) * 2, n // 2, 1, 1)
            grid.attach(spin, (n % 2) * 2 + 1, n // 2, 1, 1)
            self.margin_spins.append(spin)
        box.append(grid)
        pop.set_child(box)
        pop.connect("show", lambda *_: self._sync_page())
        button = Gtk.MenuButton(popover=pop, icon_name="document-page-setup-symbolic", tooltip_text="Page size and margins")
        button.add_css_class("flat")
        return button

    def _sync_page(self):
        self._syncing = True
        try:
            self.paper_pick.set_selected(1 if self.page_size == "a4" else 0)
            for spin, value in zip(self.margin_spins, self.margins):
                spin.set_value(value)
        finally:
            self._syncing = False

    def _margin_spun(self, *_):
        if not self._syncing:
            self.set_page(margins=[s.get_value() for s in self.margin_spins])

    def _findbar(self):
        self.finder = Gtk.Revealer()
        row = Gtk.Box(spacing=6)
        row.add_css_class("findbar")
        self.find_entry = Gtk.SearchEntry(placeholder_text="Find", width_chars=22)
        self.find_entry.connect("search-changed", lambda *_: self.find(again=False))
        self.find_entry.connect("activate", lambda *_: self.find())
        self.replace_entry = Gtk.Entry(placeholder_text="Replace with", width_chars=22)
        self.replace_entry.connect("activate", lambda *_: self.replace())
        self.find_count = Gtk.Label(label="")
        row.append(self.find_entry)
        for icon, tip, back in (("go-up-symbolic", "Previous", True), ("go-down-symbolic", "Next", False)):
            b = Gtk.Button(icon_name=icon, tooltip_text=tip, css_classes=["flat"])
            b.connect("clicked", lambda _b, back=back: self.find(back=back))
            row.append(b)
        row.append(self.replace_entry)
        for label, every in (("Replace", False), ("Replace all", True)):
            b = Gtk.Button(label=label)
            b.connect("clicked", lambda _b, every=every: self.replace(every=every))
            row.append(b)
        row.append(self.find_count)
        row.append(Gtk.Box(hexpand=True))
        close = Gtk.Button(icon_name="window-close-symbolic", css_classes=["flat"], tooltip_text="Close (Esc)")
        close.connect("clicked", lambda *_: self.close_find())
        row.append(close)
        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", lambda _c, k, _code, _s: (self.close_find() or True) if k == Gdk.KEY_Escape else False)
        row.add_controller(keys)
        self.finder.set_child(row)
        return self.finder

    def open_find(self):
        self.finder.set_reveal_child(True)
        got = self.buffer.get_selection_bounds()
        if got and got[0].get_line() == got[1].get_line():
            self.find_entry.set_text(self.buffer.get_text(got[0], got[1], False))
        self.find_entry.grab_focus()

    def close_find(self):
        self.finder.set_reveal_child(False)
        self.buffer.remove_tag(self.hit, self.buffer.get_start_iter(), self.buffer.get_end_iter())
        self.page.grab_focus()

    def _matches(self, needle):
        found, it = [], self.buffer.get_start_iter()
        flags = Gtk.TextSearchFlags.CASE_INSENSITIVE | Gtk.TextSearchFlags.TEXT_ONLY
        while needle:
            got = it.forward_search(needle, flags, None)
            if not got or not got[0]:
                break
            _ok, a, b = got
            found.append((a.get_offset(), b.get_offset()))
            it = b
        return found

    def find(self, again=True, back=False):
        needle = self.find_entry.get_text()
        self.buffer.remove_tag(self.hit, self.buffer.get_start_iter(), self.buffer.get_end_iter())
        found = self._matches(needle)
        for a, b in found:
            self.buffer.apply_tag(self.hit, self.buffer.get_iter_at_offset(a), self.buffer.get_iter_at_offset(b))
        self.find_count.set_text((f"{len(found)} found" if found else "not found") if needle else "")
        if not found:
            return None
        sel = self._selection() or (self.buffer.get_iter_at_mark(self.buffer.get_insert()).get_offset(),) * 2
        if back:
            pick = next((m for m in reversed(found) if m[1] <= sel[0]), found[-1])
        elif again:
            pick = next((m for m in found if m[0] >= sel[1] and m != sel), found[0])
        else:
            pick = next((m for m in found if m[0] >= sel[0]), found[0])
        a, b = (self.buffer.get_iter_at_offset(o) for o in pick)
        self.buffer.select_range(a, b)
        self.page.scroll_to_iter(a, 0.2, False, 0, 0)
        return pick

    def replace(self, every=False):
        needle, put = self.find_entry.get_text(), self.replace_entry.get_text()
        if not needle:
            return
        self.buffer.begin_user_action()
        if every:
            for a, b in reversed(self._matches(needle)):
                self._swap(a, b, put)
        else:
            sel = self._selection()
            if sel is None or sel not in self._matches(needle):
                sel = self.find()
            if sel is not None:
                self._swap(*sel, put)
        self.buffer.end_user_action()
        self.find(again=not every)

    def _swap(self, a, b, put):
        """Words replaced, the new ones in the old ones' look."""
        look = self.char_look(self.buffer.get_iter_at_offset(a))
        self.buffer.delete(self.buffer.get_iter_at_offset(a), self.buffer.get_iter_at_offset(b))
        keep, self.typing_look = self.typing_look, look
        self.buffer.insert(self.buffer.get_iter_at_offset(a), put)
        self.typing_look = keep

    def _statusbar(self):
        bar = Gtk.Box(spacing=14)
        bar.add_css_class("status")
        self.count_label = Gtk.Label(xalign=0)
        self.page_label = Gtk.Label(xalign=0)
        self.format_label = Gtk.Label(xalign=0)
        self.saved_label = Gtk.Label(xalign=0)
        self.fox_label = Gtk.Label(label="", xalign=1, hexpand=True)
        self.fox_label.add_css_class("fox")
        for w in (self.count_label, self.page_label, self.format_label, self.saved_label, self.fox_label):
            bar.append(w)
        return bar

    def _count(self):
        self.count_soon = None
        text = self.text()
        words = len(text.split())
        minutes = max(1, round(words / 230)) if words else 0
        self.count_label.set_text(f"{words:,} words · {len(text):,} characters" + (f" · {minutes} min read" if minutes else ""))
        self.saved_label.set_text("Saved" if not self.dirty else "Editing…")
        self._page_label()
        return False

    def _page_label(self):
        t, r, b, left = self.margins
        margins = f"{t:g}″ margins" if len({t, r, b, left}) == 1 else f"margins {t:g}″ {r:g}″ {b:g}″ {left:g}″"
        self.page_label.set_text(f"{'A4' if self.page_size == 'a4' else 'Letter'} · {margins}")

    def sync(self):
        """The toolbar shows the look where they are."""
        caret = self.buffer.get_iter_at_mark(self.buffer.get_insert())
        got = self.buffer.get_selection_bounds()
        look = self.char_look(got[0]) if got else self.typing_look
        para = self.para_look(caret.get_line())
        self._syncing = True
        try:
            for key, button in self.toggles.items():
                button.set_active(bool(look.get(key)))
            keys = [k for k, _label in wf.STYLE_LABELS]
            self.style_pick.set_selected(keys.index(para["style"]) if para["style"] in keys else 0)
            self.font_pick.set_selected(FONTS.index(look["font"]) if look.get("font") in FONTS else 0)
            size = look.get("size") or wf.STYLES.get(para["style"], wf.STYLES["normal"])["size"]
            self.size_pick.set_selected(min(range(len(SIZES)), key=lambda n: abs(SIZES[n] - size)))
            for key, button in self.aligns.items():
                button.set_active(para["align"] == key)
            for key, button in self.list_buttons.items():
                button.set_active(para["list"] == key)
            self._paint_palettes(look)
        finally:
            self._syncing = False

    def _actions(self):
        def act(name, do, keys=()):
            action = Gio.SimpleAction.new(name, None)
            action.connect("activate", lambda *_: do())
            self.window.add_action(action)
            if keys:
                self.app.set_accels_for_action(f"win.{name}", list(keys))
        act("new", lambda: self.app.docs.append(Document(self.app)), ["<Control>n"])
        act("open", self.open_dialog, ["<Control>o"])
        act("save", lambda: (setattr(self, "dirty", True), self.save()), ["<Control>s"])
        act("save-as", self.save_as_dialog, ["<Control><Shift>s"])
        act("find", self.open_find, ["<Control>f", "<Control>h"])
        act("margin-note", self.margin_note, ["<Control><Alt>m"])
        act("bold", lambda: self.toggle_char("b"), ["<Control>b"])
        act("italic", lambda: self.toggle_char("i"), ["<Control>i"])
        act("underline", lambda: self.toggle_char("u"), ["<Control>u"])
        act("strike", lambda: self.toggle_char("s"), ["<Control>d"])
        act("left", lambda: self.set_para_look(align="left"), ["<Control>l"])
        act("center", lambda: self.set_para_look(align="center"), ["<Control>e"])
        act("right", lambda: self.set_para_look(align="right"), ["<Control>r"])
        act("justify", lambda: self.set_para_look(align="justify"), ["<Control>j"])
        act("normal", lambda: self.set_para_look(style="normal"), ["<Control>0"])
        act("h1", lambda: self.set_para_look(style="h1"), ["<Control>1"])
        act("h2", lambda: self.set_para_look(style="h2"), ["<Control>2"])
        act("h3", lambda: self.set_para_look(style="h3"), ["<Control>3"])
        act("bullets", lambda: self.toggle_list("bullet"), ["<Control><Shift>8", "<Control>asterisk"])
        act("numbers", lambda: self.toggle_list("number"), ["<Control><Shift>7", "<Control>ampersand"])
        act("outdent", lambda: self.indent(-1), ["<Control>bracketleft"])
        act("indent", lambda: self.indent(1), ["<Control>bracketright"])
        act("plain", self.clear_formatting, ["<Control>space"])

    # ---- for the Fox ----------------------------------------------------------------------------

    def text(self):
        # (get_slice, not get_text: a picture stays in it as one character, so offsets in it are the buffer's)
        return self.buffer.get_slice(self.buffer.get_start_iter(), self.buffer.get_end_iter(), True)

    def _put_picture(self, where, info):
        """A picture into the text at `where` (an iter), as big as `info` says (or fitted to PICTURE_WIDTH).
        Its info, or None if its file will not load."""
        try:
            whole = GdkPixbuf.Pixbuf.new_from_file(str(info["path"]))
        except (GLib.Error, KeyError):
            return None
        w = int(info.get("w") or min(PICTURE_WIDTH, whole.get_width()))
        h = int(info.get("h") or round(whole.get_height() * w / whole.get_width()))
        texture = Gdk.Texture.new_for_pixbuf(whole.scale_simple(max(1, w), max(1, h), GdkPixbuf.InterpType.BILINEAR))
        kept = {"path": str(info["path"]), "w": w, "h": h}
        self.pictures[texture] = kept
        self.buffer.insert_paintable(where, texture)
        return kept

    def picture(self, path, after="", caption=""):
        """From the Fox: a picture put in on a line of its own, after the paragraph that ends with (or holds)
        `after`, or after everything; `caption` on a line under it, small, saying whose it is. One step to
        undo. {"done": True, "at"} or {"done": False, "why"}."""
        text = self.text()
        at = len(text)
        if after:
            found = text.find(after)
            if found < 0:
                found = text.lower().find(" ".join(after.split()).lower())
            if found >= 0:
                end = text.find("\n", found + len(after))
                at = len(text) if end < 0 else end
        self.buffer.begin_user_action()
        try:
            self.buffer.insert(self.buffer.get_iter_at_offset(at), "\n")
            line = self.buffer.get_iter_at_offset(at + 1).get_line()
            if self._put_picture(self.buffer.get_iter_at_offset(at + 1), {"path": path}) is None:
                self.buffer.delete(self.buffer.get_iter_at_offset(at), self.buffer.get_iter_at_offset(at + 1))
                return {"done": False, "why": "that picture would not open"}
            if caption:
                self.buffer.insert(self.buffer.get_iter_at_offset(at + 2), "\n" + caption)
                self.set_chars(at + 3, at + 3 + len(caption), {"i": True, "size": 10, "color": "#6b5a50"})
            # (the looks last, once all is in: a newline going in after a line takes its look over again)
            for n in range(2 if caption else 1):
                self.set_para(line + n, {"align": "center"})
        finally:
            self.buffer.end_user_action()
        self.page.queue_draw()
        return {"done": True, "at": at + 1}

    def typing(self):
        return bool(self.jobs)

    # ---- pencil notes in the margin (chard/margin.py) ---------------------------------------------

    @property
    def margin(self):
        """The margin's notes, if the session keeps them (opened when first wanted: Write may be started first)."""
        if self._margin is None and margin_path().exists():
            self._margin = Margin(margin_path())
        return self._margin

    def margin_refresh(self):
        """The notes kept for this document, drawn again beside their words. How many are drawn."""
        for note in self.notes:   # (their widgets stay in the page, to be filled again: see _note_box)
            self.buffer.delete_mark(note["start"])
            self.buffer.delete_mark(note["end"])
        self.notes = []
        self.buffer.remove_tag(self.pencil, self.buffer.get_start_iter(), self.buffer.get_end_iter())
        if self.margin is None or not self.path:
            return 0
        text = self.text()
        for mark in self.margin.on(str(self.path)):
            found = re.search(r"\s+".join(map(re.escape, mark["words"].split())), text, re.I) if mark["words"].split() else None
            if found is None:   # (its words are not in it now: it waits, kept, for them to come back)
                continue
            start, end = self.buffer.get_iter_at_offset(found.start()), self.buffer.get_iter_at_offset(found.end())
            self.buffer.apply_tag(self.pencil, start, end)
            widget = self._fill_note(self._note_box(len(self.notes)), mark)
            self.notes.append({"mark": mark, "start": self.buffer.create_mark(None, start, True),
                               "end": self.buffer.create_mark(None, end, False), "widget": widget, "full": True})
        for spare in self.note_boxes[len(self.notes):]:
            spare.set_visible(False)
        self.place_notes()
        return len(self.notes)

    def _note_box(self, i):
        """The i-th note's place in the page. (Made once and kept: GTK cannot take a widget back out of a
        text view's overlay, so a note rubbed out leaves its box empty and hidden, for the next one.)"""
        while len(self.note_boxes) <= i:
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            box.add_css_class("pencil-note")
            box.rub = box.foot = None
            box.paw = False

            def hovered(b, on):
                if b.rub is not None:
                    b.rub.set_opacity(1 if on else 0)
                if b.paw and b.foot is not None:   # (a paw print alone takes no room: who and when, only on a look)
                    b.foot.set_visible(on)
            hover = Gtk.EventControllerMotion()
            hover.connect("enter", lambda _c, _x, _y, b=box: hovered(b, True))
            hover.connect("leave", lambda _c, b=box: hovered(b, False))
            box.add_controller(hover)
            self.page.add_overlay(box, 0, 0)
            self.note_boxes.append(box)
        return self.note_boxes[i]

    def _fill_note(self, box, mark):
        while box.get_first_child() is not None:
            box.remove(box.get_first_child())
        box.remove_css_class("paw")
        box.set_visible(True)
        full = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        paw = mark.get("kind") == "paw"   # (only its paw print, where it found the crux: the words say it)
        if paw:
            box.add_css_class("paw")
            note = paw_print(mark["note"] or "the Fox found the crux here")
        else:
            note = Gtk.Label(label=mark["note"], xalign=0, wrap=True)
            note.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
            note.add_css_class("note")
        full.append(note)
        foot = Gtk.Box(spacing=2)
        by = Gtk.Label(label=("you" if mark["who"] == "you" else "Fox") + ", " + mark["when"], xalign=0)
        by.add_css_class("by")
        foot.append(by)
        rub = Gtk.Button(label="rub out", tooltip_text="Rub it out, for good")
        rub.set_opacity(0)
        rub.connect("clicked", lambda *_: self.rub_out(mark["id"]))
        foot.append(rub)
        full.append(foot)
        if paw:
            dot = paw_print(mark["note"] or "the Fox found the crux here")
        else:
            dot = Gtk.Label(label="✎", tooltip_text=mark["note"])   # (no room beside the words: a pencil, the note on it)
            dot.add_css_class("pencil-dot")
        box.append(full)
        box.append(dot)
        if paw:
            foot.set_orientation(Gtk.Orientation.VERTICAL)
            foot.set_visible(False)
        box.full, box.dot, box.rub, box.foot, box.paw = full, dot, rub, foot, paw
        return box

    def _place_later(self):
        self.place_soon = None
        self.place_notes()
        return False

    def place_notes(self):
        """Each note beside the line its words begin on, in the margin to the right of the text (one under
        another if they would overlap); only a pencil, if the margin is too narrow for the words."""
        width = self.page.get_width()
        if not self.notes or width <= 0:
            return
        edge = width - self.page.get_right_margin()   # (where the text ends, in the page's own coordinates)
        paper = min(width, self.sheet[0] + self.sheet[1])   # (where the paper itself ends)
        inside, outside = paper - edge - 20, width - paper - 16
        if inside >= 110:      # (the paper's own margin is wide enough: there, like pencil on a page)
            left, room, slip = edge + 12, inside, False
        elif outside >= 110:   # (else on the desk just beside the paper, a slip tucked against its edge)
            left, room, slip = paper + 6, outside, True
        else:                  # (else only a pencil in the margin, the note on it)
            left, room, slip = min(edge + 4, paper - 20), 0, False
        below = paws_below = -1e9
        for note in sorted(self.notes, key=lambda n: self.buffer.get_iter_at_mark(n["start"]).get_offset()):
            where = self.page.get_iter_location(self.buffer.get_iter_at_mark(note["start"]))
            if note["mark"].get("kind") == "paw" and inside >= 30:   # (a paw is small: in the paper's own margin, by its line)
                note["full"] = True
                note["widget"].full.set_visible(True)
                note["widget"].dot.set_visible(False)
                note["widget"].remove_css_class("slip")
                note["widget"].set_size_request(-1, -1)
                _min, tall, _a, _b = note["widget"].measure(Gtk.Orientation.VERTICAL, -1)
                shared = not slip and room > 0   # (the notes are in the paper's margin too: one under another, with them)
                y = max(where.y - 2, (below if shared else paws_below) + 6)
                self.page.move_overlay(note["widget"], int(edge + 14), int(y))
                if shared:
                    below = y + tall
                else:
                    paws_below = y + tall
                continue
            full = room >= 110
            note["full"] = full
            widget = note["widget"]
            widget.full.set_visible(full)
            widget.dot.set_visible(not full)
            (widget.add_css_class if slip and full else widget.remove_css_class)("slip")
            wide = min(NOTE_WIDTH, room) if full else 18
            widget.set_size_request(int(wide), -1)
            _min, tall, _a, _b = widget.measure(Gtk.Orientation.VERTICAL, int(wide))
            y = max(where.y - 2, below + 6)
            self.page.move_overlay(widget, int(left), int(y))
            below = y + tall

    def rub_out(self, mark_id):
        if self.margin is not None:
            self.margin.erase(mark_id)
        self.margin_refresh()

    def margin_note(self):
        """Their own pencil: a line written beside the words they have picked out (Ctrl+Alt+M)."""
        if self.margin is None:
            return
        bounds = self.buffer.get_selection_bounds()
        words = " ".join(self.buffer.get_text(bounds[0], bounds[1], False).split())[:300] if bounds else ""
        if len(words) < 2:
            self.saved_label.set_text("Pick out some words first, then the pencil")
            return
        if not self.path:
            self.dirty = True
            self.save()
        where = self.page.get_iter_location(bounds[1])
        x, y = self.page.buffer_to_window_coords(Gtk.TextWindowType.WIDGET, where.x, where.y)
        spot = Gdk.Rectangle()
        spot.x, spot.y, spot.width, spot.height = x, y, 1, where.height
        pop = Gtk.Popover()
        line = Gtk.Entry(placeholder_text="a note in the margin", width_chars=28)
        pop.set_child(line)
        pop.set_parent(self.page)
        pop.set_pointing_to(spot)
        pop.set_position(Gtk.PositionType.RIGHT)

        def keep(*_):
            note = " ".join(line.get_text().split())[:300]
            if note and self.path:
                self.margin.keep(str(self.path), words, note, who="you", kind="note")
            pop.popdown()
            self.margin_refresh()
        line.connect("activate", keep)
        pop.connect("closed", lambda *_: GLib.idle_add(lambda: pop.unparent() and False))
        pop.popup()
        line.grab_focus()
        self.margin_open = pop

    def read(self):
        caret = self.buffer.get_iter_at_mark(self.buffer.get_insert()).get_offset()
        return {"text": self.text(), "caret": caret, "fox": self.buffer.get_iter_at_mark(self.fox).get_offset(),
                "path": str(self.path or ""), "typing": self.typing(),
                "margin": [{"note": n["mark"]["note"], "who": n["mark"]["who"], "kind": n["mark"].get("kind", "note"), "full": n["full"],
                            "at": self._at_of(n["widget"])}
                           for n in self.notes], "notes_drawn": self._notes_drawn()}

    def _notes_drawn(self):
        """How many pencil notes are in the page as widgets (as many as there are notes, or one was left behind)."""
        def count(widget):
            child, n = widget.get_first_child(), 0
            while child is not None:
                n += (1 if child.get_visible() else 0) if child.has_css_class("pencil-note") else count(child)
                child = child.get_next_sibling()
            return n
        return count(self.page)

    def _at_of(self, widget):
        """Where a note is in the window, [x, y, w, h]."""
        ok, bounds = widget.compute_bounds(self.window)
        return [round(bounds.get_x()), round(bounds.get_y()), round(bounds.get_width()), round(bounds.get_height())] if ok else None

    def write(self, edits, pace=PACE_MS, human=False):
        """The Fox's edits, typed at its own caret while they go on with theirs. {"done", "back"}
        at once (what would take it back); the typing itself follows, a letter at a time. Each
        edit finds its words when its turn comes, in the text as it is by then."""
        made, _after = apply_to(self.text(), edits)
        if not made:
            return {"done": 0, "why": "I couldn't find those words in it"}
        self.jobs.extend({"edit": e, "put": None, "at": 0} for e in edits)
        back = [{"find": put, "put": find, "at": start} for start, _end, put, find in reversed(made)]
        self.fox_label.set_text("● the Fox is writing…")
        self.human = human   # (a person's pace: each letter's own gap, chard/writing.human_gap)
        if pace <= 0:
            while self.jobs:
                self._step(whole=True)
        elif self.timer is None:
            self.timer = GLib.timeout_add(human_gap(" ") if human else pace, self._step)
        return {"done": len(made), "back": back}

    def _begin(self):
        """The next edit's turn: its caret goes there and what is to go, goes. False if its words
        are no longer there (it is let go)."""
        job = self.jobs[0]
        self._leave_home()
        made, _after = apply_to(self.text(), [job["edit"]])
        if not made:
            self.jobs.pop(0)
            return False
        start, end, put, _find = made[0]
        line = self.buffer.get_iter_at_offset(start).get_line()
        self._fox_home = (self.buffer.create_mark(None, self.buffer.get_iter_at_offset(start), True), self.para_look(line))
        if end > start:
            self.buffer.delete(self.buffer.get_iter_at_offset(start), self.buffer.get_iter_at_offset(end))
        self.buffer.move_mark(self.fox, self.buffer.get_iter_at_offset(start))
        job["put"], self.fox_shown = put, True
        return True

    def _type(self, piece):
        """`piece` typed at the Fox's caret, in the look of the words before it. Their caret (and
        selection) stays where it is, even when the two are at the same place: what it writes
        goes after theirs, never between their letters."""
        here = self.buffer.get_iter_at_mark(self.fox).get_offset()
        caret = self.buffer.get_iter_at_mark(self.buffer.get_insert()).get_offset()
        bound = self.buffer.get_iter_at_mark(self.buffer.get_selection_bound()).get_offset()
        keep = self.typing_look
        self._fox_typing = True
        try:
            self.buffer.insert(self.buffer.get_iter_at_mark(self.fox), piece)
        finally:
            self._fox_typing = False
        if here in (caret, bound):   # (their marks would have been carried along with its letters)
            self.buffer.select_range(self.buffer.get_iter_at_offset(caret if caret <= here else caret + len(piece)),
                                     self.buffer.get_iter_at_offset(bound if bound <= here else bound + len(piece)))
        self.typing_look = keep
        end = self.buffer.get_iter_at_mark(self.fox)
        begin = end.copy()
        begin.backward_chars(len(piece))
        self.buffer.apply_tag(self.fresh, begin, end)

    def _step(self, whole=False):
        """One letter of what the Fox is writing (or the whole of the next edit, `whole`)."""
        while self.jobs and self.jobs[0]["put"] is None and not self._begin():
            pass
        if not self.jobs:
            return self._stop_timer()
        job = self.jobs[0]
        n = len(job["put"]) - job["at"] if whole else 1
        piece = job["put"][job["at"]:job["at"] + n]
        if piece:
            self._type(piece)
            job["at"] += len(piece)
        if job["at"] >= len(job["put"]):
            self.jobs.pop(0)
            self._leave_home()
            if not self.jobs:
                GLib.timeout_add_seconds(FRESH_SECONDS, self._settle)
        self.page.queue_draw()
        if self.jobs and getattr(self, "human", False) and not whole:   # (the next letter after a gap of its own)
            self.timer = GLib.timeout_add(human_gap(piece[-1:] or " "), self._step)
            return False
        return bool(self.jobs) or self._stop_timer()

    def _leave_home(self):
        if self._fox_home is not None:
            self.buffer.delete_mark(self._fox_home[0])
            self._fox_home = None

    def _stop_timer(self):
        self.timer = None
        if not self.jobs:
            self.fox_label.set_text("")
        return False

    def _settle(self):
        if not self.jobs:   # what it wrote is simply part of the text now; its caret goes
            self.buffer.remove_tag(self.fresh, self.buffer.get_start_iter(), self.buffer.get_end_iter())
            self.fox_shown = False
            self.page.queue_draw()
        return False

    def as_them(self, text, end=False):
        """For desktop tests only (CHARACTEROS_WRITE_TEST): `text` typed at their caret (put at the very
        end first, with `end`), as their keys would type it (the test's virtual keyboard does not reach the app)."""
        if end:
            self.buffer.place_cursor(self.buffer.get_end_iter())
        self.buffer.insert_interactive_at_cursor(text, -1, True)
        return {"ok": True}

    def stop(self):
        if self.timer is not None:
            GLib.source_remove(self.timer)
        self.jobs = []
        self._leave_home()
        self._stop_timer()
        self.page.queue_draw()
        return {"stopped": True}


class Write(Gtk.Application):
    def __init__(self, path=None, waiting=None):
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.NON_UNIQUE)
        self.path = path
        self.waiting = waiting   # {"caret", "sentence", "within"}: where their caret was yesterday (chard/yesterday.py)
        self.docs = []
        self.connect("activate", self._activate)

    def _activate(self, *_):
        css = Gtk.CssProvider()
        css.load_from_string(CSS)
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self.docs.append(Document(self, self.path, self.waiting))
        threading.Thread(target=self._listen, daemon=True).start()

    def _front(self):
        """The window most recently in front (or the first)."""
        active = self.get_active_window()
        return next((d for d in self.docs if d.window is active), self.docs[0] if self.docs else None)

    def _on_main(self, do):
        """Run `do(document)` in the app's own thread and wait for what it returns."""
        done, box = threading.Event(), {}

        def run():
            doc = self._front()
            box["r"] = do(doc) if doc is not None else {"error": "no window"}
            done.set()
            return False
        GLib.idle_add(run)
        done.wait(5)
        return box.get("r", {"error": "busy"})

    def _listen(self):
        path = socket_path(os.getpid())
        path.unlink(missing_ok=True)
        atexit.register(path.unlink, missing_ok=True)
        server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        server.bind(str(path))
        os.chmod(path, 0o600)
        server.listen(4)
        while True:
            conn, _ = server.accept()
            with conn:
                try:
                    line = conn.makefile("r").readline()
                    ask = json.loads(line or "{}")
                    what = ask.get("cmd")
                    if what == "read":
                        answer = self._on_main(lambda d: d.read())
                    elif what == "write":
                        edits = [e for e in ask.get("edits") or [] if isinstance(e, dict)][:20]
                        answer = self._on_main(lambda d: d.write(edits, int(ask.get("pace", PACE_MS)), bool(ask.get("human"))))
                    elif what == "wait_here":
                        answer = self._on_main(lambda d: d.wait_here(int(ask.get("caret") or 0), str(ask.get("sentence") or "")[:400],
                                                                     int(ask.get("within") or 0)))
                    elif what == "stop":
                        answer = self._on_main(lambda d: d.stop())
                    elif what == "margin":   # (a note kept for it just now: drawn)
                        answer = self._on_main(lambda d: {"marks": d.margin_refresh()})
                    elif what == "picture" and os.path.isfile(str(ask.get("path", ""))):
                        answer = self._on_main(lambda d: d.picture(str(ask["path"]), str(ask.get("after") or "")[:200],
                                                                   str(ask.get("caption") or "")[:300]))
                    elif what == "as_them" and os.environ.get("CHARACTEROS_WRITE_TEST"):
                        answer = self._on_main(lambda d: d.as_them(str(ask.get("text", "")), bool(ask.get("end"))))
                    else:
                        answer = {"error": "what?"}
                    conn.sendall((json.dumps(answer) + "\n").encode())
                except (OSError, ValueError) as e:
                    try:
                        conn.sendall((json.dumps({"error": type(e).__name__}) + "\n").encode())
                    except OSError:
                        pass


def arguments(argv):
    """write.py [FILE] [--caret N] [--sentence TEXT] [--within N]: the file, and where their caret waits in it."""
    path, waiting, rest = None, {}, list(argv)
    while rest:
        arg = rest.pop(0)
        if arg in ("--caret", "--within") and rest:
            waiting[arg[2:]] = int(rest.pop(0))
        elif arg == "--sentence" and rest:
            waiting["sentence"] = rest.pop(0)
        elif path is None:
            path = arg
    return path, (waiting if "caret" in waiting or "sentence" in waiting else None)


if __name__ == "__main__":
    sys.exit(Write(*arguments(sys.argv[1:])).run([sys.argv[0]]))
