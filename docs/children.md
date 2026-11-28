# For children

[← All docs](README.md)

> **Experimental.** Children's mode has been used by simulated families in a VM, never by real ones. It is not a safety or parental-control product: do not rely on it to keep a child safe.

`/etc/characteros/household.json` says who the computer is for. Only root can write it; the
grown-ups' card changes it through `desktop/household-set`, which checks the PIN as root.
On a machine without that file (a developer's) the settings live in the user's own config.

On a child's computer: characters written for grown-ups do not start; nothing is sent to an
AI service and no character reads the screen unless a grown-up turns that on; lines are
asked for in a child's register. At bedtime, or when the day's screen time is used up, the
owl gives a ten-minute warning and then the screen sleeps. A bar under the dock's clock runs
down with the day's allowance, and for the last quarter of an hour the clock shows the minutes
left instead of the time. The owl gives a star for five minutes of learning or writing, and
for a drawing brought to life, and counts the day's stars aloud. The PIN buys thirty minutes,
and five wrong PINs lock it for a minute, then two, then four.

**The web.** With "Web: chosen sites only" a tab on a site that is not on the household's
list is closed, and a character with a `tab.not_allowed` rule says so. The list starts with
a handful of children's sites (`STARTER_SITES` in `chard/household.py`) and a grown-up can
change it: `python3 -m chard household set --web list --allowed-sites a.org,b.org`. The OS
image also ships Chromium policies (`image/etc/chromium/policies/`) and looks names up only
through a family resolver that refuses adult sites (`image/etc/systemd/resolved.conf.d/` and
`image/etc/NetworkManager/conf.d/`). The booted test image checks the resolver itself and that
the browser opens its home page; the other Chromium policies are only checked to be in place.
