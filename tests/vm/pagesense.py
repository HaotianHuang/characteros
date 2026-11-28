#!/usr/bin/env python3
"""The page scripts in a real browser: extension/sense.js and tap.js in Chromium, reporting a
feed page to the characters' sense (chard/sense.py) through background.js, with no screenshot.

The page has a feed of posts, words it fetches for itself after it loads (as a feed does) or is
sent down a live stream, data
it brought with it (JSON-LD, __NEXT_DATA__), captions fetched for a video, and a short video
that loops by itself. It scrolls down to one post and stays there. Then: what the sense knows
must be the post on their screen, the one that held them, the video watched round again, and
the fetched words they have not reached yet.

Self-contained, and safe beside live mode: a headless Chromium with a profile of its own, a copy
of the extension pointed at a port of its own, and a little server here standing in for the
daemon. Nothing is left running.
"""
import http.server
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(REPO))
from chard.sense import Sense  # noqa: E402

PORT = 7898          # the page, and the daemon's stand-in (not 7878: live mode may have that)
# `pagesense.py https://...`: a real public page instead, signed in to nothing, and what was taken
# in from it printed (YouTube's own data, a Wikipedia article's text...).
SITE = next((a for a in sys.argv[1:] if a.startswith("https://")), "")
SECONDS = 40 if not SITE else 30   # (the page's last fetch is at ten seconds)

POSTS = "\n".join(f'<article><p>Post {n}: {"the heron waits an hour for one fish" if n == 12 else "an ordinary post about the weather, number " + str(n)}.'
                  f' {"More words to fill it out. " * 6}</p>'
                  + ('<img width="300" height="120" alt="May be an image of a heron standing in shallow water" src="data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7">'
                     '<img width="32" height="32" alt="Profile picture of birdnerd" src="data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7">'
                     '<img width="300" height="160" alt="Image" src="data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7">' if n == 12 else "")
                  + '</article>' for n in range(30))
PAGE = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Birds - a feed</title>
<meta name="description" content="A feed of posts about birds.">
<script type="application/ld+json">{{"@type": "Article", "headline": "A long read about the patience of herons"}}</script>
<script>window.__NEXT_DATA__ = {{"props": {{"pageProps": {{"post": {{"title": "Brought with the page: a note on egrets"}}}}}}}};</script>
<style>article {{ height: 300px; border-bottom: 1px solid #ccc; }} video {{ width: 320px; height: 180px; }}</style></head>
<body><main><h1>Birds</h1>
<video id="clip" src="/clip.webm" muted autoplay loop playsinline><track kind="captions" srclang="en" src="/media/track-en.vtt"></video>
<iframe src="/frame" width="420" height="240"></iframe>
{POSTS}</main>
<script>
setTimeout(() => fetch("/beacon", {{method: "POST", body: JSON.stringify({{tap: !!window.__characterosTap, focus: document.hasFocus(),
                                                                        hidden: document.hidden, h: innerHeight}})}}), 6000);
setTimeout(() => fetch("/api/feed.json").then((r) => r.json()), 1500);
setTimeout(() => fetch("/api/timedtext?v=heron&fmt=json3").then((r) => r.json()), 2500);
setTimeout(() => new EventSource("/api/live"), 3000);
setTimeout(() => fetch("/api/replies").then((r) => r.text()), 5000);
setTimeout(() => fetch("/media/clip-en.vtt").then((r) => r.text()), 7000);
setTimeout(() => fetch("/api/rsc").then((r) => r.text()), 8000);
setTimeout(() => fetch("/api/more").then((r) => r.text()), 10000);
setTimeout(() => {{ for (let n = 1; n <= 10; n++) fetch("/api/burst?n=" + n).then((r) => r.json()); }}, 12000);   // (a dozen at once, as a feed loading)
setTimeout(() => fetch("/api/rsc?ahead", {{headers: {{"Next-Router-Prefetch": "1", "RSC": "1"}}}}).then((r) => r.text()), 11000);
setTimeout(() => {{ const v = document.getElementById("clip"); v.muted = false; v.volume = 0.6; }}, 9000);   // (they turn its sound on)
setTimeout(() => {{ const a = document.createElement("a"); a.href = "/files/heron-notes.pdf"; a.download = "heron-notes.pdf"; document.body.append(a); a.click(); }}, 13000);   // (a download)
navigator.mediaSession.metadata = new MediaMetadata({{title: "Heron at dawn", artist: "River Cam"}});
setTimeout(() => document.querySelectorAll("article")[12].scrollIntoView(), 4000);
setTimeout(() => {{ const a = document.createElement("a"); a.href = "https://www.audubon.org/news/herons?utm_source=feed#top"; a.textContent = " why herons wait";
                   document.querySelectorAll("article p")[12].append(a); a.dispatchEvent(new MouseEvent("mouseover", {{bubbles: true}})); }}, 6000);   // (resting on a link in it)
// (then on the way out of the page, only passing over the next post, as on the way down to the Fox)
setTimeout(() => {{ const p = document.querySelectorAll("article p")[13]; p.dispatchEvent(new MouseEvent("mouseover", {{bubbles: true}}));
                   p.dispatchEvent(new MouseEvent("mouseout", {{bubbles: true, relatedTarget: null}})); }}, 7500);
setTimeout(() => {{ const p = document.querySelectorAll("article p")[12]; const r = document.createRange();
                   r.selectNodeContents(p); getSelection().removeAllRanges(); getSelection().addRange(r); }}, 9000);
</script></body></html>"""
FEED = {"data": {"viewer": {"screen_name": "whoislooking", "description": "My own profile words, about the walks I take by the river."}, "timeline": [{"tweet": {"full_text": "Kingfishers dive at forty kilometres an hour into cold water.",
                                         "user": {"screen_name": "birdnerd"}, "id_str": "18000000000000000000"}},
                                {"status": {"content": "<p>Spoonbills sweep their bills <a href=\"/tags/birds\">side to side</a> &amp; feel for prey.</p>",
                                            "account": {"username": "marshdiary"}}}]}}
FRAME = """<!doctype html><html><body><p>An embedded player.</p>
<script>setTimeout(() => fetch("/api/frame.json").then((r) => r.json()), 1500);</script></body></html>"""
IN_FRAME = {"data": {"comment": {"body": "An embedded comment about egrets standing in the shallows."}}}
REPLIES = """<div><nav><p>Home Explore Notifications Messages Bookmarks Profile and more links</p></nav>
<article data-author="pierwatcher"><p>A reply fetched as a piece of a page: cormorants dry their wings on the pier at noon.</p></article>
<form><p>Write your reply here and press the button to post it now</p></form></div>"""
VTT = "WEBVTT\n\n1\n00:00:00.000 --> 00:00:02.000\nThe grebe dives\n\n2\n00:00:02.000 --> 00:00:04.000\n<i>and comes up far away.</i>\n"
RSC = '0:["$","main",null,{"children":["$","p",null,{"children":"Server rendered words about a kingfisher on a willow branch."}]}]\n1:{"id":"abc"}\n'
MORE = '{"text": "One line of a stream: the bittern booms across the marsh at dusk."}\n{"text": "Another line: a second bird answers it."}\n'
LIVE = {"comment": {"text": "Live from the river: the egret has just taken off over the reeds."}}
TRACK = "WEBVTT\n\n00:00:01.000 --> 00:00:03.000\nThe avocet sweeps its upturned bill\n\n00:00:03.000 --> 00:00:05.000\nthrough the shallow water.\n"
CAPTIONS = {"events": [{"tStartMs": 0, "segs": [{"utf8": "the heron "}, {"utf8": "stands so still "}, {"utf8": "that fish forget it"}]},
                       {"tStartMs": 1200, "segs": [{"utf8": "and then it strikes"}]}]}


def a_pdf(line):
    """A small, real PDF with one line of words on its one page."""
    stream = f"BT /F1 18 Tf 72 720 Td ({line}) Tj ET".encode()
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
               b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>",
               b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for n, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % n + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1) + b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    return bytes(out)


PAPER = a_pdf("A paper on grey herons and the patience of waiting in the shallows.")


def main():
    work = Path(tempfile.mkdtemp(prefix="pagesense-"))
    ext = work / "ext"
    shutil.copytree(REPO / "extension", ext)
    background = (ext / "background.js").read_text()
    (ext / "background.js").write_text(background.replace("http://127.0.0.1:7878/browser", f"http://127.0.0.1:{PORT}/browser"))
    clip = work / "clip.webm"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=size=320x180:rate=15:duration=2",
                    "-c:v", "libvpx", "-b:v", "200k", str(clip)], check=True, timeout=60)
    sense = Sense(private=lambda host: False)
    reports, beacons = [], []
    doc, words, under = None, "", None
    commands, queued = [], threading.Condition()   # (a command for the extension, as the daemon's link keeps them)
    read_in = []                                   # seconds from a page asked for to its words come

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def send(self, body, kind):
            data = body if isinstance(body, bytes) else body.encode()
            self.send_response(200)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            beacons.append("GET " + self.path)
            if self.path == "/":
                self.send(PAGE, "text/html; charset=utf-8")
            elif self.path == "/clip.webm":
                self.send(clip.read_bytes(), "video/webm")
            elif self.path.startswith("/api/feed.json"):
                self.send(json.dumps(FEED), "application/json")
            elif self.path == "/frame":
                self.send(FRAME, "text/html; charset=utf-8")
            elif self.path.startswith("/api/frame.json"):
                self.send(json.dumps(IN_FRAME), "application/json")
            elif self.path.startswith("/search?"):   # (a search page: what they searched for is in its address)
                self.send("<!doctype html><title>Search</title><main><p>Grey heron: a wading bird of rivers and lakes.</p></main>",
                          "text/html; charset=utf-8")
            elif self.path == "/files/heron-notes.pdf":
                self.send(a_pdf("Field notes: herons wait an hour for one fish."), "application/pdf")
            elif self.path == "/papers/heron":   # (a PDF, as arXiv sends them: no .pdf in its address)
                self.send(PAPER, "application/pdf")
            elif self.path == "/api/replies":
                self.send(REPLIES, "text/html; charset=utf-8")
            elif self.path == "/media/clip-en.vtt":
                self.send(VTT, "text/vtt")
            elif self.path == "/media/track-en.vtt":
                self.send(TRACK, "text/vtt")
            elif self.path == "/api/rsc":
                self.send(RSC, "text/x-component")
            elif self.path == "/api/rsc?ahead":   # (fetched ahead for a link they have not followed)
                self.send(RSC.replace("a kingfisher on a willow branch", "a page they never opened"), "text/x-component")
            elif self.path == "/api/more":
                self.send(MORE, "application/x-ndjson")
            elif self.path.startswith("/api/live"):   # (a stream of server-sent events: one, and come back much later)
                self.send(f"retry: 600000\ndata: {json.dumps(LIVE)}\n\n", "text/event-stream")
            elif self.path.startswith("/api/burst?n="):
                n = self.path.rsplit("=", 1)[1]
                self.send(json.dumps({"text": f"Burst sentence number {n} about a wading bird in the reeds."}), "application/json")
            elif self.path.startswith("/api/timedtext"):
                self.send(json.dumps(CAPTIONS), "application/json")
            else:
                self.send_response(404)
                self.end_headers()

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
            if self.path == "/browser/wait":   # (held until a command is waiting: chard/browser.py)
                with queued:
                    ready = queued.wait_for(lambda: commands, 20)
                return self.send(json.dumps({"ready": bool(ready)}), "application/json")
            if self.path == "/beacon":
                beacons.append(body)
                return self.send("{}", "application/json")
            reports.append(body)
            if body.get("sense"):
                sense.ingest(body["sense"], body.get("traffic"))
            with queued:
                sending = commands[:]
                commands.clear()
            self.send(json.dumps({"commands": sending}), "application/json")

    server = http.server.ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    # (downloads go to a folder of its own, never their own Downloads)
    (work / "profile" / "Default").mkdir(parents=True, exist_ok=True)
    (work / "profile" / "Default" / "Preferences").write_text(json.dumps({"download": {"default_directory": str(work / "downloads"),
                                                                                        "prompt_for_download": False}}))
    browser = subprocess.Popen(["chromium-browser", "--headless=new", f"--user-data-dir={work / 'profile'}", "--no-first-run",
                                f"--load-extension={ext}", f"--disable-extensions-except={ext}", "--autoplay-policy=no-user-gesture-required",
                                "--window-size=1200,900", f"--remote-debugging-port={PORT + 2}", "about:blank"],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    try:
        # (headless, a page named on the command line is not opened once there is an extension:
        # it is opened through the browser's own debugging port instead)
        for _ in range(40):
            try:
                urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{PORT + 2}/json/new?{SITE or f'http://127.0.0.1:{PORT}/'}",
                                                              method="PUT"), timeout=2).read()
                break
            except OSError:
                time.sleep(0.5)
        time.sleep(SECONDS)
        if not SITE:   # (a character asks for the page's words: they come at once, not at the next report)
            tab = next(t["id"] for r in reports for t in r.get("tabs") or [] if t.get("url", "").endswith(f"{PORT}/"))
            for _ in range(5):
                had, began = len(reports), time.monotonic()
                with queued:
                    commands.append({"read_tab": tab})
                    queued.notify_all()
                while time.monotonic() - began < 5 and not any(str(tab) in (r.get("pages") or {}) for r in reports[had:]):
                    time.sleep(0.01)
                read_in.append(time.monotonic() - began)
                time.sleep(0.7)
            had = len(reports)   # (and where the post their pointer rests on is, for "this")
            with queued:
                commands.append({"under_in": tab, "ask": "under"})
                queued.notify_all()
            while time.monotonic() - began < 8 and not any("under" in (r.get("answers") or {}) for r in reports[had:]):
                time.sleep(0.02)
            under = next((r["answers"]["under"] for r in reports[had:] if "under" in (r.get("answers") or {})), None)
        if not SITE:   # (then a search, and a paper, each in a tab of its own: the browser's PDF viewer, where no page script runs)
            urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{PORT + 2}/json/new?http://127.0.0.1:{PORT}/search?q=grey+heron+hunting",
                                                          method="PUT"), timeout=5).read()
            time.sleep(3)
        if not SITE:   # (then a paper, in a tab of its own: the browser's PDF viewer, where no page script runs)
            urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{PORT + 2}/json/new?http://127.0.0.1:{PORT}/papers/heron",
                                                          method="PUT"), timeout=5).read()
            time.sleep(8)
            doc = sense.document()
            from chard.documents import Documents
            words = Documents(private=lambda host: False).text(doc["url"], wait=20) if doc else ""
    finally:
        browser.terminate()
        try:
            browser.wait(10)
        except subprocess.TimeoutExpired:
            browser.kill()
        server.shutdown()
    events = [e for r in reports for e in (r.get("sense") or [])]
    kinds = sorted({e.get("kind") for e in events})
    feed = next((e["tab"] for e in events if e.get("kind") == "view"), None)
    known = sense.context(feed) or {}   # (the feed's tab: a paper may be in front by now)
    if SITE:   # (a real site: what it took in, to read, not to pass or fail)
        print("events:", len(events), "| kinds:", ", ".join(map(str, kinds)))
        print(json.dumps(known, indent=1, ensure_ascii=False)[:6000])
        shutil.rmtree(work, ignore_errors=True)
        return 0 if known else 1
    print("reports:", len(reports), "| events:", len(events), "| kinds:", ", ".join(map(str, kinds)))
    if os.environ.get("PAGESENSE_DEBUG"):
        print("last report:", json.dumps(reports[-1])[:1500] if reports else None)
        print("the page says:", beacons)
    print(json.dumps(known, indent=1)[:3500])
    signals = sense.signals()
    print("signals:", [(s["type"], s.get("times") or s.get("seconds")) for s in signals])
    held = " ".join(i["what"] for i in known.get("what_held_them_here", []))
    also = " ".join(known.get("the_page_also_holds", []))
    said = sense.transcript(feed)
    checks = {
        "the extension reports at all": bool(reports),
        "it says what is in view": "view" in kinds,
        "the page's own words": "page" in kinds,
        "the post they stopped on is on their screen": any("heron waits" in t for t in known.get("on_their_screen_now", [])),
        "and is what held them": "heron waits" in held,
        "and what its picture shows (not the avatar beside it)": "[picture: May be an image of a heron standing in shallow water]" in held
            and "Profile picture" not in held,
        "and a picture it doesn't describe (X's bare \"Image\") is still said to be there": "[a picture the page doesn't describe]" in held,
        "the video went round again": any(v["times_round"] >= 2 for v in known.get("videos", [])),
        "what the page says is playing": any(v.get("named") == "Heron at dawn \u2014 River Cam" for v in known.get("videos", [])),
        "a replay is a signal": any(s["type"] == "media.replayed" for s in signals),
        "the sound turned on: it took them": any(v.get("they_turned_the_sound_on") for v in known.get("videos", []))
            and any(s["type"] == "media.taken" for s in signals),
        "words the page fetched": "Kingfishers dive" in also,
        "who wrote them": "screen_name: birdnerd" in also,
        "each post with who wrote it": "cold water. (by birdnerd)" in also,
        "a post sent as markup, as Mastodon sends it: the words alone, and who": "side to side & feel for prey. (by marshdiary)" in also
            and "<p>" not in also,
        "not who is looking (their own account, sent along)": "whoislooking" not in also and "My own profile words" not in also,
        "what was said in the video": "stands so still" in said,
        "and when": "0:00 the heron stands so still that fish forget it and then it strikes" in said,
        "and not again among the page's other words": "said in the video at" not in also,
        "where in the video they are": any(v.get("where_they_are") for v in known.get("videos", [])),
        "words streamed live by the server": "egret has just taken off" in also,
        "and who wrote that reply": "on the pier at noon. (by pierwatcher)" in also,
        "a piece of a page it fetched (the reply, not the menu or the form)": "cormorants dry their wings" in also
            and "Bookmarks" not in also and "Write your reply" not in also,
        "captions from a file of timed lines": "The grebe dives and comes up far away." in said,
        "captions in the video's own track, not turned on and not shown": "The avocet sweeps its upturned bill through the shallow water." in said,
        "a server-rendered stream": "kingfisher on a willow branch" in also,
        "not what was fetched ahead for a link they never followed": "a page they never opened" not in also,
        "a stream of JSON lines": "bittern booms" in also and "second bird answers" in also,
        "data the page brought with it": "patience of herons" in also or "note on egrets" in also,
        "words fetched inside a frame in the page": "egrets standing in the shallows" in also,
        "and the frame is no page of its own": not known.get("earlier_pages") and known.get("page", {}).get("url", "").endswith(f"{PORT}/"),
        "what they selected": "heron waits" in known.get("selected", ""),
        "what their pointer rests on": "heron waits" in known.get("under_their_pointer", ""),
        "and the link in it, where it goes (not what follows the ?)":
            known.get("the_link_under_their_pointer") == {"words": "why herons wait", "goes_to": "www.audubon.org/news/herons"},
        "no ids taken for words": not re.search(r"18000000000000000000", also),
    }
    read_in.sort()
    print("a page's words asked for, and come in:", ", ".join(f"{t:.2f}s" for t in read_in))
    checks["a page's words come as soon as a character asks"] = bool(read_in) and read_in[len(read_in) // 2] < 0.35
    net = " ".join(sense.pages[feed].net) if feed in sense.pages else ""
    checks["a burst of things fetched at once, all of them"] = all(f"Burst sentence number {n} " in net for n in range(1, 11))
    checks["where the post their pointer rests on is, when asked"] = bool(under) and "heron waits" in under.get("text", "") \
        and len(under.get("box") or []) == 4 and under["box"][2] > 100
    checks["a file they downloaded"] = any(d["file"] == "heron-notes.pdf" and d["path"].startswith(str(work)) for d in sense.downloads)
    checks["what they searched for"] = [q["words"] for q in sense.searches] == ["grey heron hunting"]
    checks["a PDF open in the browser is known for one"] = bool(doc) and doc["url"].endswith("/papers/heron")
    checks["and its words are read apart"] = "patience of waiting in the shallows" in words
    for name, ok in checks.items():
        print(f"  {'ok ' if ok else 'NO '} {name}")
    shutil.rmtree(work, ignore_errors=True)
    if all(checks.values()):
        print("PASS: the page's words, what held them and the video watched again, without a screenshot")
        return 0
    print("FAILED")
    return 1


if __name__ == "__main__":
    os.environ.pop("WAYLAND_DISPLAY", None)   # (headless: nothing on anyone's screen)
    sys.exit(main())
