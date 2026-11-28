"""Word documents (.docx) for Write, read and written by hand: a .docx is a zip of a few XML
files (ECMA-376), and the part of it a writer uses is small. No GTK here, so it can be tested on
its own.

A document is a dict:
  {"page": "letter" | "a4", "margins": [top, right, bottom, left] (inches),
   "paragraphs": [{"style": one of STYLES, "align": "left" | "center" | "right" | "justify",
                   "list": "" | "bullet" | "number", "indent": 0-8,
                   "runs": [{"text", "b", "i", "u", "s" (bools), "font", "size" (points),
                             "color", "hl" ("#rrggbb"), each left out when it is the default}]}]}
A picture is a run of its own: {"text": PICTURE, "picture": {"path": its file, "w", "h": how big it shows, in pixels}}.
"""
from __future__ import annotations

import hashlib
import os
import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
WP = "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"
A = "http://schemas.openxmlformats.org/drawingml/2006/main"
PIC = "http://schemas.openxmlformats.org/drawingml/2006/picture"
IMAGE_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/image"
ET.register_namespace("w", W)
ET.register_namespace("r", R)
ET.register_namespace("wp", WP)
ET.register_namespace("a", A)
ET.register_namespace("pic", PIC)
PICTURE = "\ufffc"                # (where a picture sits in the text: one character, as in the editor)
EMU = 9525                        # (English Metric Units to a pixel, at 96 to the inch)
IMAGE_TYPES = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "gif": "image/gif"}

BODY_FONT = "Times New Roman"     # (shown as Liberation Serif, which has the same measurements)
BODY_SIZE = 12
INK = "#3a1e10"                   # headings: the Fox's own dark brown
PAGES = {"letter": (12240, 15840), "a4": (11906, 16838)}      # (twentieths of a point)
MARGINS = {"normal": [1, 1, 1, 1], "narrow": [0.5, 0.5, 0.5, 0.5], "wide": [1, 2, 1, 2], "moderate": [1, 0.75, 1, 0.75]}

# The paragraph styles, for the editor and for the file alike. (size in points; before/after in points)
STYLES = {
    "normal":   {"name": "Normal", "id": "Normal", "size": BODY_SIZE, "after": 8},
    "title":    {"name": "Title", "id": "Title", "size": 28, "b": True, "color": INK, "after": 10},
    "subtitle": {"name": "Subtitle", "id": "Subtitle", "size": 15, "i": True, "color": "#8a5a3c", "after": 14},
    "h1":       {"name": "heading 1", "id": "Heading1", "size": 20, "b": True, "color": INK, "before": 18, "after": 6},
    "h2":       {"name": "heading 2", "id": "Heading2", "size": 16, "b": True, "color": INK, "before": 14, "after": 4},
    "h3":       {"name": "heading 3", "id": "Heading3", "size": 13, "b": True, "i": True, "color": "#5a3a28", "before": 10, "after": 4},
    "quote":    {"name": "Quote", "id": "Quote", "size": BODY_SIZE, "i": True, "color": "#6b5a50", "indent": 0.5, "after": 8},
    "code":     {"name": "Code", "id": "Code", "size": 10.5, "font": "Courier New", "shade": "#f3eee7", "after": 0},
}
STYLE_LABELS = [("normal", "Normal"), ("title", "Title"), ("subtitle", "Subtitle"), ("h1", "Heading 1"),
                ("h2", "Heading 2"), ("h3", "Heading 3"), ("quote", "Quote"), ("code", "Code")]
BULLETS = ["•", "◦", "▪"]
NUMBERS = ["decimal", "lowerLetter", "lowerRoman"]
HIGHLIGHTS = {"yellow": "#ffff00", "green": "#00ff00", "cyan": "#00ffff", "magenta": "#ff00ff", "blue": "#0000ff",
              "red": "#ff0000", "darkBlue": "#000080", "darkCyan": "#008080", "darkGreen": "#008000",
              "darkMagenta": "#800080", "darkRed": "#800000", "darkYellow": "#808000", "darkGray": "#808080",
              "lightGray": "#c0c0c0", "black": "#000000", "white": "#ffffff"}
CHAR_KEYS = ("b", "i", "u", "s", "font", "size", "color", "hl")
_BAD_XML = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f￾￿]")


def blank():
    return {"page": "letter", "margins": list(MARGINS["normal"]), "paragraphs": [paragraph()]}


def paragraph(text="", style="normal", **kw):
    p = {"style": style, "align": "left", "list": "", "indent": 0, "runs": [{"text": text}] if text else []}
    p.update(kw)
    return p


def plain(doc) -> str:
    """The text alone, a line to a paragraph (pictures left out)."""
    return "\n".join("".join(r["text"] for r in p["runs"] if not r.get("picture")) for p in doc["paragraphs"])


def from_plain(text: str):
    doc = blank()
    doc["paragraphs"] = [paragraph(line) for line in text.split("\n")]
    return doc


def tidy_runs(runs):
    """Runs next to each other that look the same, made one; empty ones dropped."""
    out = []
    for r in runs:
        if r.get("picture"):   # (a picture stays a run of its own)
            out.append({"text": PICTURE, "picture": dict(r["picture"])})
            continue
        if not r.get("text"):
            continue
        look = {k: r[k] for k in CHAR_KEYS if r.get(k)}
        if out and not out[-1].get("picture") and {k: out[-1][k] for k in CHAR_KEYS if out[-1].get(k)} == look:
            out[-1]["text"] += r["text"]
        else:
            out.append({"text": r["text"], **look})
    return out


# ---- writing ----------------------------------------------------------------------------------

def _w(tag):
    return f"{{{W}}}{tag}"


def _el(parent, tag, **attrs):
    e = ET.SubElement(parent, _w(tag))
    for k, v in attrs.items():
        e.set(_w(k), str(v))
    return e


def _hex(colour):
    return (colour or "").lstrip("#").upper()[:6]


def _run_props(parent, look, style_defaults=None):
    """<w:rPr>, its children in the order the schema wants them."""
    rpr = ET.SubElement(parent, _w("rPr"))
    if look.get("font"):
        _el(rpr, "rFonts", ascii=look["font"], hAnsi=look["font"], cs=look["font"], eastAsia=look["font"])
    if look.get("b"):
        _el(rpr, "b")
    if look.get("i"):
        _el(rpr, "i")
    if look.get("s"):
        _el(rpr, "strike")
    if look.get("color"):
        _el(rpr, "color", val=_hex(look["color"]))
    if look.get("size"):
        _el(rpr, "sz", val=int(round(float(look["size"]) * 2)))
        _el(rpr, "szCs", val=int(round(float(look["size"]) * 2)))
    if look.get("u"):
        _el(rpr, "u", val="single")
    if look.get("hl") or look.get("shade"):
        _el(rpr, "shd", val="clear", color="auto", fill=_hex(look.get("hl") or look.get("shade")))
    if not len(rpr):
        parent.remove(rpr)
    return rpr


def _text_into(run, text):
    """The run's text: tabs as <w:tab/>, and nothing XML cannot hold."""
    for i, piece in enumerate(_BAD_XML.sub("", text).split("\t")):
        if i:
            _el(run, "tab")
        if piece:
            t = _el(run, "t")
            t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
            t.text = piece


def _drawing_into(run, rel, n, picture):
    """A picture in the run, as Word draws one in a line of text: <w:drawing><wp:inline>..."""
    cx, cy = int(picture.get("w") or 480) * EMU, int(picture.get("h") or 320) * EMU
    name = Path(str(picture.get("path") or f"picture{n}")).name
    inline = ET.SubElement(_el(run, "drawing"), f"{{{WP}}}inline", distT="0", distB="0", distL="0", distR="0")
    ET.SubElement(inline, f"{{{WP}}}extent", cx=str(cx), cy=str(cy))
    ET.SubElement(inline, f"{{{WP}}}docPr", id=str(n), name=f"Picture {n}")
    graphic = ET.SubElement(inline, f"{{{A}}}graphic")
    data = ET.SubElement(graphic, f"{{{A}}}graphicData", uri=PIC)
    pic = ET.SubElement(data, f"{{{PIC}}}pic")
    nv = ET.SubElement(pic, f"{{{PIC}}}nvPicPr")
    ET.SubElement(nv, f"{{{PIC}}}cNvPr", id=str(n), name=name)
    ET.SubElement(nv, f"{{{PIC}}}cNvPicPr")
    fill = ET.SubElement(pic, f"{{{PIC}}}blipFill")
    ET.SubElement(fill, f"{{{A}}}blip", {f"{{{R}}}embed": rel})
    ET.SubElement(ET.SubElement(fill, f"{{{A}}}stretch"), f"{{{A}}}fillRect")
    sp = ET.SubElement(pic, f"{{{PIC}}}spPr")
    xfrm = ET.SubElement(sp, f"{{{A}}}xfrm")
    ET.SubElement(xfrm, f"{{{A}}}off", x="0", y="0")
    ET.SubElement(xfrm, f"{{{A}}}ext", cx=str(cx), cy=str(cy))
    ET.SubElement(ET.SubElement(sp, f"{{{A}}}prstGeom", prst="rect"), f"{{{A}}}avLst")


def _media(doc):
    """The pictures to go in the file: [(run's picture, relationship id, name in word/media)], each file once."""
    out, by_path = [], {}
    for p in doc["paragraphs"]:
        for r in p.get("runs") or []:
            path = (r.get("picture") or {}).get("path")
            if not path or not os.path.isfile(path):
                continue
            if path not in by_path:
                kind = Path(path).suffix.lower().lstrip(".")
                kind = kind if kind in IMAGE_TYPES else "png"
                by_path[path] = (f"rIdPic{len(by_path) + 1}", f"image{len(by_path) + 1}.{kind}")
            out.append((r["picture"], *by_path[path]))
    return out, by_path


def _document_xml(doc, list_ids, rels=None):
    root = ET.Element(_w("document"))
    body = _el(root, "body")
    for n, p in enumerate(doc["paragraphs"]):
        para = _el(body, "p")
        ppr = _el(para, "pPr")
        style = STYLES.get(p.get("style"), STYLES["normal"])
        if p.get("style", "normal") != "normal":
            _el(ppr, "pStyle", val=style["id"])
        indent = max(0, min(8, int(p.get("indent") or 0)))
        if p.get("list"):
            num = _el(ppr, "numPr")
            _el(num, "ilvl", val=indent)
            _el(num, "numId", val=list_ids[n])
        elif indent:
            _el(ppr, "ind", left=int(720 * indent + 1440 * style.get("indent", 0)))
        align = {"center": "center", "right": "right", "justify": "both"}.get(p.get("align"))
        if align:
            _el(ppr, "jc", val=align)
        if not len(ppr):
            para.remove(ppr)
        for r in tidy_runs(p.get("runs") or []):
            run = _el(para, "r")
            if r.get("picture"):
                rel = (rels or {}).get(r["picture"].get("path"))
                if rel:
                    _drawing_into(run, rel[0], sum(1 for _ in root.iter(f"{{{WP}}}inline")) + 1, r["picture"])
                else:
                    para.remove(run)   # (its file is gone: nothing to put in)
                continue
            _run_props(run, r)
            _text_into(run, r["text"])
    w, h = PAGES.get(doc.get("page"), PAGES["letter"])
    top, right, bottom, left = (int(round(m * 1440)) for m in doc.get("margins") or MARGINS["normal"])
    sect = _el(body, "sectPr")
    _el(sect, "pgSz", w=w, h=h)
    _el(sect, "pgMar", top=top, right=right, bottom=bottom, left=left, header=720, footer=720, gutter=0)
    return root


def _list_ids(doc):
    """A numId for each paragraph in a list: bullets all share one; each run of numbered ones gets
    its own, so it counts from 1."""
    ids, runs, last = {}, [], None
    for n, p in enumerate(doc["paragraphs"]):
        if p.get("list") == "bullet":
            ids[n] = 1
        elif p.get("list") == "number":
            if last != "number":
                runs.append(len(runs) + 2)
            ids[n] = runs[-1]
        last = p.get("list") or None
    return ids, runs


def _numbering_xml(number_runs):
    root = ET.Element(_w("numbering"))
    for abstract, kind in ((0, "bullet"), (1, "number")):
        a = _el(root, "abstractNum", abstractNumId=abstract)
        _el(a, "multiLevelType", val="hybridMultilevel")
        for lvl in range(9):
            level = _el(a, "lvl", ilvl=lvl)
            _el(level, "start", val=1)
            if kind == "bullet":
                _el(level, "numFmt", val="bullet")
                _el(level, "lvlText", val=BULLETS[lvl % 3])
            else:
                _el(level, "numFmt", val=NUMBERS[lvl % 3])
                _el(level, "lvlText", val=f"%{lvl + 1}.")
            _el(level, "lvlJc", val="left")
            ppr = _el(level, "pPr")
            _el(ppr, "ind", left=720 * (lvl + 1), hanging=360)
    for num_id, abstract in [(1, 0)] + [(n, 1) for n in number_runs]:
        num = _el(root, "num", numId=num_id)
        _el(num, "abstractNumId", val=abstract)
        if abstract == 1:
            over = _el(num, "lvlOverride", ilvl=0)
            _el(over, "startOverride", val=1)
    return root


def _styles_xml():
    root = ET.Element(_w("styles"))
    defaults = _el(root, "docDefaults")
    rpr = _el(_el(defaults, "rPrDefault"), "rPr")
    _el(rpr, "rFonts", ascii=BODY_FONT, hAnsi=BODY_FONT, cs=BODY_FONT, eastAsia=BODY_FONT)
    _el(rpr, "sz", val=BODY_SIZE * 2)
    _el(rpr, "szCs", val=BODY_SIZE * 2)
    _el(_el(defaults, "pPrDefault"), "pPr")
    for key, s in STYLES.items():
        style = _el(root, "style", type="paragraph", styleId=s["id"])
        if key == "normal":
            style.set(_w("default"), "1")
        _el(style, "name", val=s["name"])
        if key != "normal":
            _el(style, "basedOn", val="Normal")
            _el(style, "next", val="Normal")
            _el(style, "qFormat")
        ppr = _el(style, "pPr")
        if key in ("title", "h1", "h2", "h3"):
            _el(ppr, "keepNext")
        _el(ppr, "spacing", before=int(s.get("before", 0) * 20), after=int(s.get("after", 0) * 20))
        if s.get("indent"):
            _el(ppr, "ind", left=int(s["indent"] * 1440))
        if key.startswith("h") and key[1:].isdigit():
            _el(ppr, "outlineLvl", val=int(key[1:]) - 1)
        _run_props(style, {k: s[k] for k in ("font", "b", "i", "color", "size", "shade") if s.get(k)})
    return root


def _xml(root) -> bytes:
    return b'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n' + ET.tostring(root, encoding="utf-8")


CONTENT_TYPES = b"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
<Default Extension="xml" ContentType="application/xml"/>
<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>
<Override PartName="/word/numbering.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.numbering+xml"/>
<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>
</Types>"""
RELS = b"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>
<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/>
</Relationships>"""
DOC_RELS = b"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>
<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/numbering" Target="numbering.xml"/>
</Relationships>"""


def _core_xml(title):
    root = ET.Element("{http://schemas.openxmlformats.org/package/2006/metadata/core-properties}coreProperties")
    t = ET.SubElement(root, "{http://purl.org/dc/elements/1.1/}title")
    t.text = _BAD_XML.sub("", title or "")
    return _xml(root)


def to_docx(doc, path, title=""):
    ids, runs = _list_ids(doc)
    _uses, by_path = _media(doc)
    types, rels = CONTENT_TYPES, DOC_RELS
    if by_path:   # (pictures: each file in word/media, named in the relationships, its kind in the content types)
        kinds = {name.rsplit(".", 1)[1] for _rel, name in by_path.values()}
        types = types.replace(b"</Types>", b"".join(
            f'<Default Extension="{k}" ContentType="{IMAGE_TYPES[k]}"/>\n'.encode() for k in sorted(kinds)) + b"</Types>")
        rels = rels.replace(b"</Relationships>", b"".join(
            f'<Relationship Id="{rel}" Type="{IMAGE_REL}" Target="media/{name}"/>\n'.encode()
            for rel, name in by_path.values()) + b"</Relationships>")
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", types)
        z.writestr("_rels/.rels", RELS)
        z.writestr("docProps/core.xml", _core_xml(title))
        z.writestr("word/_rels/document.xml.rels", rels)
        for source, (_rel, name) in by_path.items():
            z.write(source, f"word/media/{name}")
        z.writestr("word/document.xml", _xml(_document_xml(doc, ids, by_path)))
        z.writestr("word/styles.xml", _xml(_styles_xml()))
        z.writestr("word/numbering.xml", _xml(_numbering_xml(runs)))


def to_markdown(doc) -> str:
    out, counts = [], {}
    for p in doc["paragraphs"]:
        text = ""
        for r in tidy_runs(p.get("runs") or []):
            if r.get("picture"):
                text += f"![]({r['picture'].get('path', '')})"
                continue
            piece = r["text"]
            core = piece.strip()
            if core and (r.get("b") or r.get("i") or r.get("s")):
                mark = ("**" if r.get("b") else "") + ("*" if r.get("i") else "")
                core = (f"~~{core}~~" if r.get("s") else core)
                core = mark + core + mark[::-1]
                piece = piece[:len(piece) - len(piece.lstrip())] + core + piece[len(piece.rstrip()):]
            text += piece
        style, indent = p.get("style"), int(p.get("indent") or 0)
        if p.get("list"):
            counts[indent] = counts.get(indent, 0) + 1 if p["list"] == "number" else 0
            for deeper in [k for k in counts if k > indent]:
                del counts[deeper]
            text = "  " * indent + (f"{counts[indent]}. " if p["list"] == "number" else "- ") + text
        else:
            counts = {}
            text = {"title": "# ", "h1": "## ", "h2": "### ", "h3": "#### ", "quote": "> "}.get(style, "") + text
            if style == "subtitle" and text:
                text = f"*{text}*"
            if style == "code":
                text = f"    {text}"
        out.append((text, bool(p.get("list"))))
    joined = ""
    for n, (text, listed) in enumerate(out):   # (a list's items one under another; paragraphs a line apart)
        joined += ("" if n == 0 else "\n" if listed and out[n - 1][1] else "\n\n") + text
    return joined.rstrip() + "\n"


# ---- reading ----------------------------------------------------------------------------------

def _on(el, tag):
    """A yes/no property (<w:b/>, <w:b w:val="0"/>...)."""
    e = el.find(_w(tag)) if el is not None else None
    return e is not None and e.get(_w("val"), "true").lower() not in ("0", "false", "none", "off")


def _colour(value):
    value = (value or "").lower()
    return "#" + value if re.fullmatch(r"[0-9a-f]{6}", value) else None


def _look_of(rpr):
    look = {}
    if rpr is None:
        return look
    for key, tag in (("b", "b"), ("i", "i"), ("s", "strike"), ("u", "u")):
        if _on(rpr, tag):
            look[key] = True
    fonts = rpr.find(_w("rFonts"))
    if fonts is not None and (fonts.get(_w("ascii")) or fonts.get(_w("hAnsi"))):
        look["font"] = fonts.get(_w("ascii")) or fonts.get(_w("hAnsi"))
    colour = rpr.find(_w("color"))
    if colour is not None and _colour(colour.get(_w("val"))):
        look["color"] = _colour(colour.get(_w("val")))
    size = rpr.find(_w("sz"))
    if size is not None:
        try:
            look["size"] = int(size.get(_w("val"))) / 2
        except (TypeError, ValueError):
            pass
    hl = rpr.find(_w("highlight"))
    if hl is not None and hl.get(_w("val")) in HIGHLIGHTS:
        look["hl"] = HIGHLIGHTS[hl.get(_w("val"))]
    shade = rpr.find(_w("shd"))
    if shade is not None and _colour(shade.get(_w("fill"))):
        look["hl"] = _colour(shade.get(_w("fill")))
    return look


def _style_key(style_id, names):
    name = (names.get(style_id) or style_id or "").lower().replace(" ", "")
    for key, s in STYLES.items():
        if name in (s["id"].lower(), s["name"].lower().replace(" ", "")):
            return key
    if name.startswith("heading") and name[7:].isdigit():
        return "h3"
    if "quote" in name:
        return "quote"
    if name in ("htmlpreformatted", "sourcecode", "codeblock"):
        return "code"
    return "normal"


def _runs_in(el, out, picture_of=None):
    """The runs inside a paragraph, through links, insertions and fields; deletions left out. Pictures
    drawn in a line come as picture runs when `picture_of(drawing)` gives one."""
    for child in el:
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "r":
            for drawing in child.iter(_w("drawing")):
                got = picture_of(drawing) if picture_of is not None else None
                if got:
                    out.append({"text": PICTURE, "picture": got})
            look = _look_of(child.find(_w("rPr")))
            text = ""
            for part in child:
                kind = part.tag.rsplit("}", 1)[-1]
                if kind == "t":
                    text += part.text or ""
                elif kind == "tab":
                    text += "\t"
                elif kind in ("br", "cr") and part.get(_w("type")) not in ("page", "column"):
                    text += "\n"
                elif kind == "noBreakHyphen":
                    text += "-"
            if text:
                out.append({"text": text, **look})
        elif tag in ("hyperlink", "ins", "smartTag", "fldSimple", "sdt", "sdtContent", "customXml", "moveTo"):
            _runs_in(child, out, picture_of)


def _paragraphs_in(el, styles, kinds, out, picture_of=None):
    for child in el:
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            ppr = child.find(_w("pPr"))
            p = paragraph()
            if ppr is not None:
                style = ppr.find(_w("pStyle"))
                if style is not None:
                    p["style"] = _style_key(style.get(_w("val")), styles)
                num = ppr.find(_w("numPr"))
                if num is not None and num.find(_w("numId")) is not None and num.find(_w("numId")).get(_w("val")) not in (None, "0"):
                    level = num.find(_w("ilvl"))
                    p["indent"] = min(8, int(level.get(_w("val"), 0)) if level is not None else 0)
                    p["list"] = kinds.get(num.find(_w("numId")).get(_w("val")), {}).get(p["indent"], "bullet")
                else:
                    ind = ppr.find(_w("ind"))
                    left = (ind.get(_w("left")) or ind.get(_w("start"))) if ind is not None else None
                    if left and left.lstrip("-").isdigit():
                        extra = int(left) - 1440 * STYLES[p["style"]].get("indent", 0)
                        p["indent"] = max(0, min(8, round(extra / 720)))
                jc = ppr.find(_w("jc"))
                if jc is not None:
                    p["align"] = {"center": "center", "right": "right", "end": "right", "both": "justify",
                                  "distribute": "justify"}.get(jc.get(_w("val")), "left")
            runs = []
            _runs_in(child, runs, picture_of)
            pieces = [[]]   # (a line break inside a paragraph: here, the start of another one)
            for r in runs:
                lines = r["text"].split("\n")
                for k, line in enumerate(lines):
                    if k:
                        pieces.append([])
                    if line:
                        pieces[-1].append({**r, "text": line} if not r.get("picture") else r)
            for piece in pieces:
                out.append({**p, "runs": tidy_runs(piece)})
        elif tag == "tbl":   # (a table: its words kept, a paragraph to a cell's paragraph)
            for cell in child.iter(_w("tc")):
                _paragraphs_in(cell, styles, kinds, out, picture_of)
        elif tag in ("sdt", "sdtContent", "customXml"):
            _paragraphs_in(child, styles, kinds, out, picture_of)


def pictures_folder():
    return Path(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache")) / "characteros" / "write-pictures"


def from_docx(path, pictures=None):
    """The document in a .docx, as near as Write can show it (tables' lines aside). Its pictures are
    copied out to files of their own, in `pictures` (a folder), for the editor to show."""
    folder = Path(pictures) if pictures else pictures_folder()
    doc = blank()
    paragraphs = []
    with zipfile.ZipFile(path) as z:
        names = set(z.namelist())
        root = ET.fromstring(z.read("word/document.xml"))
        styles, kinds, targets = {}, {}, {}
        if "word/styles.xml" in names:
            for s in ET.fromstring(z.read("word/styles.xml")).iter(_w("style")):
                name = s.find(_w("name"))
                styles[s.get(_w("styleId"))] = name.get(_w("val")) if name is not None else ""
        if "word/numbering.xml" in names:
            numbering = ET.fromstring(z.read("word/numbering.xml"))
            abstract = {}
            for a in numbering.iter(_w("abstractNum")):
                levels = {}
                for lvl in a.iter(_w("lvl")):
                    fmt = lvl.find(_w("numFmt"))
                    levels[int(lvl.get(_w("ilvl"), 0))] = "bullet" if fmt is None or fmt.get(_w("val")) in ("bullet", "none") else "number"
                abstract[a.get(_w("abstractNumId"))] = levels
            for num in numbering.iter(_w("num")):
                ref = num.find(_w("abstractNumId"))
                if ref is not None:
                    kinds[num.get(_w("numId"))] = abstract.get(ref.get(_w("val")), {})
        if "word/_rels/document.xml.rels" in names:
            for rel in ET.fromstring(z.read("word/_rels/document.xml.rels")):
                if rel.get("Type") == IMAGE_REL and rel.get("TargetMode") != "External":
                    targets[rel.get("Id")] = "word/" + rel.get("Target", "").lstrip("/").removeprefix("word/")

        def picture_of(drawing):
            blip = next(drawing.iter(f"{{{A}}}blip"), None)
            inner = targets.get(blip.get(f"{{{R}}}embed")) if blip is not None else None
            if inner not in names:
                return None
            data = z.read(inner)
            kind = inner.rsplit(".", 1)[-1].lower()
            folder.mkdir(parents=True, exist_ok=True)
            out = folder / f"{hashlib.sha1(data).hexdigest()[:16]}.{kind if kind in IMAGE_TYPES else 'png'}"
            if not out.exists():
                out.write_bytes(data)
            extent = next(drawing.iter(f"{{{WP}}}extent"), None)
            try:
                w, h = round(int(extent.get("cx")) / EMU), round(int(extent.get("cy")) / EMU)
            except (AttributeError, TypeError, ValueError):
                w, h = 480, 320
            return {"path": str(out), "w": w, "h": h}

        body = root.find(_w("body"))
        if body is not None:
            _paragraphs_in(body, styles, kinds, paragraphs, picture_of)
    if body is not None:
        sect = body.find(_w("sectPr"))
        if sect is not None:
            size, margins = sect.find(_w("pgSz")), sect.find(_w("pgMar"))
            if size is not None and size.get(_w("w"), "").isdigit():
                doc["page"] = "a4" if abs(int(size.get(_w("w"))) - PAGES["a4"][0]) < 200 else "letter"
            if margins is not None:
                try:
                    doc["margins"] = [round(abs(int(margins.get(_w(side), 1440))) / 1440, 2)
                                      for side in ("top", "right", "bottom", "left")]
                except ValueError:
                    pass
    doc["paragraphs"] = paragraphs or [paragraph()]
    return doc


def load(path):
    """Any file Write opens: .docx as a document, anything else as plain text."""
    if str(path).lower().endswith(".docx"):
        return from_docx(path)
    with open(path, encoding="utf-8", errors="replace") as f:
        return from_plain(f.read())


def save(doc, path, title=""):
    """By the file's ending: .docx, .md, or plain text."""
    low = str(path).lower()
    if low.endswith(".docx"):
        to_docx(doc, path, title)
        return
    with open(path, "w", encoding="utf-8") as f:
        f.write(to_markdown(doc) if low.endswith(".md") else plain(doc))
