"""Homework time: for a while, the computer is only for homework.

This is the part an app on somebody else's desktop cannot do. Here the desktop itself is
ours, so while homework time runs the other pictures on the dock are switched off, a window
from anything else is taken off the desktop by the compositor as soon as it appears (and
comes back afterwards, with nothing lost), and the web is only the homework sites. The child cannot quit it, and has no other launcher to go round it.

A grown-up starts it from their card, or sets a time for it to start by itself each day.
"""
from __future__ import annotations

import time

DEFAULT_APPS = ("write", "learn", "files", "web")
# Where homework happens on the web, until a grown-up writes their own list: the school's
# documents and classroom (and the sign-in they need), and places to look things up and practise.
HOMEWORK_SITES = ("docs.google.com", "classroom.google.com", "drive.google.com", "accounts.google.com", "sites.google.com",
                  "office.com", "microsoft365.com", "login.microsoftonline.com", "teams.microsoft.com",
                  "khanacademy.org", "wikipedia.org", "kiddle.co", "britannica.com", "bbc.co.uk", "abc.net.au",
                  "scratch.mit.edu", "code.org", "duolingo.com", "desmos.com", "nasa.gov", "nationalgeographic.com",
                  "mathsisfun.com", "education.vic.gov.au", "edu.au", "edu")


def _minutes(hhmm: str) -> int:
    hours, _, minutes = hhmm.partition(":")
    return int(hours) * 60 + int(minutes or 0)


class Homework:
    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.until = 0.0        # a session a grown-up started by hand runs until then
        self.length = 0         # ...and was this many minutes long
        self.stopped_day = None  # the daily session was ended early today (by a grown-up)
        self.strays = 0         # times something else was tried this session
        self.stopped_early = False  # a grown-up ended this session before its time
        self.away = []          # windows put away for the duration, to bring back afterwards

    def start(self, minutes: int):
        self.until, self.length, self.strays = self.clock() + minutes * 60, minutes, 0

    def stop(self, today=None):
        self.until = 0.0
        self.stopped_day = today

    def left(self, home, now_minutes: int, today=None):
        """(minutes left, out of how many) if it is homework time now, else None."""
        if self.clock() < self.until:
            return max(1, round((self.until - self.clock()) / 60)), self.length
        if home.homework_start and home.homework_minutes and today != self.stopped_day:
            since = (now_minutes - _minutes(home.homework_start)) % (24 * 60)
            if since < home.homework_minutes:
                return home.homework_minutes - since, home.homework_minutes
        return None

    @staticmethod
    def apps(home) -> tuple:
        return tuple(home.homework_apps) or DEFAULT_APPS

    @staticmethod
    def strayed(windows, dock, allowed) -> list:
        """The windows that have no business being open: anything that is not one of the
        homework apps. `dock` maps a dock id to its entry (with what its windows are called)."""
        fine = {dock[app].get("window") for app in allowed if app in dock}
        return [w for w in windows if w.app_id not in fine]
