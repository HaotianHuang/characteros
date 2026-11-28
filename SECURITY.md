# Security

CharacterOS watches what is on the screen, reads browser tabs, keeps a week of what was in front
of you, and can move the pointer and type when you allow it. A bug here can expose more than most
programs could, so reports are very welcome.

## Reporting

Please **do not open a public issue** for a vulnerability. Use GitHub's private reporting instead:
the repository's **Security** tab → **Report a vulnerability**. You should hear back within a week.

Things we especially want to hear about:

- anything that sends data off the computer that [PRIVACY.md](PRIVACY.md) does not list;
- a web page that can make a character act (prompt injection through page text, a screenshot or a
  PDF) beyond what you granted it;
- a private page (mail, bank, sign-in) that is kept, sent to a model, or shown in the rewind;
- the local servers (`memory.localhost`, the extension's link to the daemon, `mac/context-mcp.py`)
  answering anyone but you;
- children's mode limits that can be got round (it is experimental: see
  [docs/children.md](docs/children.md)).

## Known exposure in v0.1

- Live mode (`vm/live.py`) serves the desktop through a VNC viewer with **no password**, on ports
  5901 and 6080 inside the VM. Lima forwards those ports to `127.0.0.1` on your Mac only, so other
  machines can't reach them. Anyone with an account on your Mac can.
- API keys are stored in plain text, readable only by your user, at `~/.config/characteros/env`
  inside the VM.

## What is in scope

v0.1 runs inside a development VM on a Mac. The bootable OS image (`image/`) is untested on real
hardware and its auto-updater has no published update source; reports about it are still welcome.
