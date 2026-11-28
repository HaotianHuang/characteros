#!/usr/bin/env python3
"""Do the websites a family actually uses work in this system's browser? Loads each one
in the installed Chromium (no window) and reports its title and whether the page complains
about the browser, then asks the browser which kinds of video and sound it can play.
Needs the internet. Run it anywhere the OS's browser is installed:

  python3 image/test/websites.py            # in the dev VM, or by the boot beacon on the image
"""
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

SITES = ["https://www.youtube.com/", "https://www.youtube.com/watch?v=aqz-KE-bpKQ", "https://www.khanacademy.org/",
         "https://docs.google.com/document/u/0/", "https://x.com/", "https://www.instagram.com/",
         "https://scratch.mit.edu/", "https://simple.wikipedia.org/wiki/Fox"]
COMPLAINT = re.compile(r"browser (?:is )?(?:not|no longer) supported|unsupported browser|update your browser|outdated browser", re.I)
PATIENCE = float(os.environ.get("CHARACTEROS_CHECK_PATIENCE", "1"))
HERE = Path(__file__).resolve().parent


def page(url, budget=15000, keep=None):
    with tempfile.TemporaryDirectory() as fresh:
        profile = keep or fresh
        machine = os.uname().machine
        agent = f"Mozilla/5.0 (X11; Linux {machine}) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/157.0.0.0 Safari/537.36"
        try:
            return subprocess.run(
                ["chromium-browser", "--headless=new", "--no-sandbox", "--disable-gpu", f"--user-data-dir={profile}",
                 f"--user-agent={agent}", f"--virtual-time-budget={budget}", "--dump-dom", url],
                capture_output=True, text=True, timeout=90 * PATIENCE).stdout
        except (OSError, subprocess.SubprocessError):
            return ""


def windowed(sites, opener):
    """The same question asked of the real browser on the real desktop, as a child would
    meet it (and the only way where a grown-up's policy switches the windowless mode off):
    open each address and read what the browser's window calls itself."""
    import time
    sys.path.insert(0, str(HERE.parent.parent))
    sys.path.insert(0, "/usr/share/characteros")
    from chard.backend import SwayBackend
    sway = SwayBackend()

    def title():
        return next((w.title for w in sway.list_windows() if w.app_id.startswith("chromium")), "")

    def visit(url, wanted, seconds):
        subprocess.Popen([opener, url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        until = time.monotonic() + seconds * PATIENCE
        while time.monotonic() < until:
            time.sleep(1)
            now = title()
            if wanted(now):
                return now
        return title()

    worked = 0
    for url in sites:
        host = url.split("/")[2].replace("www.", "")
        word = {"youtube.com": "youtube", "khanacademy.org": "khan", "docs.google.com": "google", "instagram.com": "instagram",
                "x.com": "x", "scratch.mit.edu": "scratch", "simple.wikipedia.org": "wikipedia", "netflix.com": "netflix"}.get(host, host.split(".")[0])
        arrived = lambda t: (word in t.lower() if len(word) > 1 else " x " in f" {t.lower()} ") and host not in t.lower().split(" - ")[0]
        got = visit(url, arrived, 60)
        if not arrived(got):
            got = visit(url, arrived, 90)  # a slow machine or a slow moment: once more before calling it a problem
        ok = arrived(got) and "not available" not in got.lower() and "error" not in got.lower()
        worked += ok
        print(f"site {host}: {'ok' if ok else 'PROBLEM'} {got[:44]!r}", flush=True)
    profile = os.environ.get("CHARACTEROS_BROWSER_PROFILE", os.path.expanduser("~/.local/share/characteros/browser"))
    log = Path(profile) / "films.log"
    for _ in range(int(90 * PATIENCE)):  # the films module is fetched in the background on first start
        if log.exists() and log.read_text().strip():
            break
        time.sleep(1)
    print(log.read_text().strip() if log.exists() else "films: not tried", flush=True)
    subprocess.run(["pkill", "-f", "[c]hromium"])  # it is found when the browser next starts
    time.sleep(3)
    plays = visit(f"file://{HERE / 'codecs.html'}", lambda t: t.startswith("PLAYS"), 60)
    print(plays.replace(" - Chromium", "") if plays.startswith("PLAYS") else f"PLAYS: the browser did not say ({plays[:40]!r})", flush=True)
    return 0 if worked == len(sites) else 1


def main(sites):
    worked = 0
    for url in sites:
        html = page(url)
        title = re.search(r"<title[^>]*>([^<]*)", html)
        complaint = COMPLAINT.search(html)
        ok = bool(title and title.group(1).strip()) and not complaint
        worked += ok
        host = url.split("/")[2].replace("www.", "")
        print(f"site {host}: {'ok' if ok else 'PROBLEM'} {(title.group(1).strip()[:40] if title else 'no page')!r}"
              + (f" says: {complaint.group(0)}" if complaint else ""), flush=True)
    # What it can play, in a profile that has had the chance to fetch the films module.
    films = "not tried"
    with tempfile.TemporaryDirectory() as profile:
        script = next((p for p in (HERE.parent.parent / "desktop" / "films.sh", Path("/usr/share/characteros/desktop/films.sh"))
                       if p.exists()), None)
        if script:
            films = subprocess.run([str(script), profile], capture_output=True, text=True).stdout.strip() or "said nothing"
        found = re.search(r"RESULT (\{.*?\})", page(f"file://{HERE / 'codecs.html'}", 6000, profile))
    print(films, flush=True)
    can = json.loads(found.group(1)) if found else {}
    plays = [name for name in ("mse_h264", "aac", "vp9", "av1", "opus", "mp3") if can.get(name)]
    print(f"plays: {can.get('ua', 'browser did not answer')}: {' '.join(plays) or 'nothing'}; "
          f"protected films (Widevine): {can.get('widevine', '?')}", flush=True)
    return 0 if worked == len(sites) else 1


if __name__ == "__main__":
    args = sys.argv[1:]
    if args[:1] == ["--windowed"]:  # --windowed <the command that opens an address> [addresses]
        sys.exit(windowed(args[2:] or SITES, args[1]))
    sys.exit(main(args or SITES))
