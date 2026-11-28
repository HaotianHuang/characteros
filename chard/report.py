"""A day at the computer, in a few plain lines, for the grown-up who was not watching."""
from __future__ import annotations

import time
from collections import Counter


def _span(minutes: float) -> str:
    hours, rest = divmod(int(round(minutes)), 60)
    if hours and rest:
        return f"{hours}h {rest}m"
    return f"{hours}h" if hours else f"{rest}m"


def _times(n: int) -> str:
    return "once" if n == 1 else "twice" if n == 2 else f"{n} times"


def day_report(rows, minutes_used, home, day=None) -> str:
    """`rows` are journal entries; only those from `day` (YYYY-MM-DD, default today) count."""
    day = day or time.strftime("%Y-%m-%d")
    today = [r for r in rows if time.strftime("%Y-%m-%d", time.localtime(r["ts"])) == day]
    did = lambda action: [r for r in today if r["action"] == action and r["allowed"]]
    lines = [time.strftime("%A %d %B", time.strptime(day, "%Y-%m-%d"))]

    limit = f" of {_span(home.daily_minutes)} allowed" if home.daily_minutes else ""
    lines.append(f"Screen time: {_span(minutes_used)}{limit}.")
    if did("bedtime"):
        lines.append("The screen went to sleep at bedtime.")
    if did("limit"):
        lines.append("The day's screen time ran out and the screen went to sleep.")
    if did("extra_time"):
        lines.append(f"A grown-up's PIN gave extra time {_times(len(did('extra_time')))}.")
    if did("wrong_pin"):
        lines.append(f"A wrong PIN was tried {_times(len(did('wrong_pin')))}.")

    opened = Counter(r["args"].get("app") for r in did("launch"))
    if opened:
        lines.append("Opened: " + ", ".join(f"{app} ({_times(n)})" for app, n in opened.most_common()) + ".")

    worrying = Counter((r["args"].get("host"), r["args"].get("kind")) for r in did("unkind_message"))
    if worrying:
        what = {"cruel": "unkind words", "secret": "a message asking for secrets, photos or where they live"}
        lines.append("Worth a talk: " + "; ".join(
            f"{what.get(kind, 'a worrying message')} on {host} ({_times(n)})" for (host, kind), n in worrying.most_common()) +
            ". The words are in the journal.")
    confided = Counter(r["args"].get("about") for r in did("confided"))
    if confided:
        lines.append("Worth a talk: they told a character about " + ", ".join(sorted(confided)) + ".")
    homework = did("homework_done")
    if homework:
        strays = sum(r["args"].get("strays", 0) for r in homework)
        earned = sum(r["args"].get("earned", 0) for r in homework)
        lines.append(f"Homework time: {_span(sum(r['args'].get('minutes', 0) for r in homework))}" +
                     (f", reaching for something else {_times(strays)}." if strays else ", without reaching for anything else.") +
                     (f" It earned {earned} more minutes of the rationed sites." if earned else ""))
    hops = Counter(r["args"].get("host") for r in did("hopping"))
    if hops:
        lines.append("Flicking quickly from page to page: " + ", ".join(f"{h} ({_times(n)})" for h, n in hops.most_common()) + ".")
    limited = Counter(r["args"].get("host") for r in did("site_limit"))
    if limited:
        lines.append("Reached the day's limit on " + ", ".join(sorted(limited)) + ".")
    if did("doodle"):
        lines.append("A drawing was brought to life" +
                     ("." if len(did("doodle")) == 1 else f" {_times(len(did('doodle')))}."))

    closed = Counter(r["args"].get("host") for r in did("close_tab"))
    if closed:
        lines.append("Tabs closed by a character: " +
                     ", ".join(f"{host} ({_times(n)})" for host, n in closed.most_common()) + ".")
    blocked = Counter()
    for r in did("block_site"):
        blocked[r["args"].get("site")] += r["args"].get("minutes", 0)
    if blocked:
        lines.append("Sites blocked for a while: " +
                     ", ".join(f"{site} ({_span(m)} in all)" for site, m in blocked.most_common()) + ".")
    sneaks = did("enforce_block")
    if sneaks:
        lines.append(f"Tried to get back onto a blocked site {_times(len(sneaks))}.")

    off_list = Counter(r["args"].get("host") for r in did("enforce_allowlist"))
    if off_list:
        lines.append("Closed for not being on the list of chosen websites: " +
                     ", ".join(f"{host} ({_times(n)})" for host, n in off_list.most_common()) + ".")

    sent = [r for r in did("think_result") if r["args"].get("sent")]
    if sent:
        looked = sum(1 for r in did("think") if r["args"].get("screenshot"))
        extra = f", {_times(looked)} with a picture of part of the screen" if looked else ""
        lines.append(f"Characters asked the AI service for a line {_times(len(sent))}{extra}. "
                     f"What was sent is in the journal.")
    else:
        lines.append("Nothing was sent to an AI service.")
    refused = [r for r in today if not r["allowed"] and r.get("character") not in ("user", "household")]
    if refused:
        lines.append(f"Refused {_times(len(refused))}: a character tried something it is not allowed to do.")
    if len(lines) == 3 and not today:
        lines.append("A quiet day: the characters did nothing worth writing down.")
    return "\n".join(lines)
