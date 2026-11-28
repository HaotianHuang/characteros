# CharacterOS

**A desktop with someone in it.**

![The Fox walks in, sits, tilts its head, points, and dozes off](image/fox.gif)

A small pixel Fox lives on your screen. It wanders, naps, climbs onto your windows and keeps you
company. It is also quick, well read and honest, and it has a cursor of its own. Ask it anything
in your own words, and mostly it answers by showing you: its cursor goes to the thing and circles
it, a line appears under the sentence that matters, or it opens the page or takes the steps while
you watch. When it does speak, it says a line at most.

It is built for grown-ups who want a mind beside them rather than an assistant to give orders to.
There are no commands to learn. Because the whole desktop is its home, it sees across the browser,
the editor and the terminal, and what it learns stays in files on your own disk. It perceives only
what its body could, and it acts on the computer only as far as you allow.

> **v0.1 is a research preview.** It runs as a Linux desktop inside a virtual machine on your Mac.
> Your Mac itself is not touched. Expect rough edges.

## Try it

You need a Mac (Apple silicon or Intel, macOS 13 or later) with [Homebrew](https://brew.sh),
about 15 GB of free disk and 6 GB of free memory. You also need an
[Anthropic API key](https://console.anthropic.com/settings/keys) if you want the Fox to talk.

```bash
brew install lima
```

```bash
git clone https://github.com/HaotianHuang/characteros.git && cd characteros
```

```bash
./vm/up.sh
```

This creates a Fedora VM called `characteros` and installs the desktop. On an M1 Max it took about a minute and a half, plus downloading Fedora (about 600 MB) the
first time.

```bash
./vm/set-key.sh
```

Paste your Anthropic key at the hidden prompt. It is stored only inside the VM.

```bash
limactl shell characteros python3 vm/live.py
```

Then open <http://localhost:6080/vnc.html?autoconnect=1&resize=scale&port=5901>. The Fox is there.

Things to try:

- **Click the Fox** to pet it, or drag it onto a window.
- Press **Command+K** (or Ctrl+Space) to open the Fox's box and ask it anything. With a paragraph
  selected, it reads that paragraph first. (On the VM's own keyboard this is Super+Space. From a
  Mac, Command+Space goes to Spotlight, so Command+K stands in for it.)
- Open **Web** from the dock, read for a while, then ask "where was the bit about maps and
  territories?"
- Leave it alone for a minute and watch what it does.

Live mode is a demo: everything happens in seconds instead of minutes. Add `--everyday` to the last
command for the characters' real pace. Press Ctrl+C in the terminal to stop. `limactl stop characteros`
shuts the VM down, and `limactl delete characteros` removes it entirely.

### Without a key, or with two

- **No key:** the Fox still lives on the screen. It wanders, naps, reacts to your windows and
  follows your pointer, and says its few built-in lines ("What's your name?"). It can't answer
  questions.
- **Anthropic key:** it talks, answers, researches in a browser of its own, and writes alongside you.
  A question costs from under a cent to about five cents. An hour of steady asking comes to a few tens of cents (see [PRIVACY.md](PRIVACY.md#cost)).
- **Optional [TypeSafe](https://console.typesafe.ai) key** (`./vm/set-key.sh typesafe`): fast
  judgments of each page (about a fifth of a second), so the Fox reacts to what you open before you
  ask it anything.

## What leaves your computer

Short version: what you ask, and what is needed to answer it, goes to Anthropic. Page judgments go to
TypeSafe if you set that key. Pages that look private (mail, banks, messages, sign-ins) are never
sent or kept. Everything the Fox remembers is in files inside the VM, and you can read and wipe it
from Settings → Memory. [PRIVACY.md](PRIVACY.md) lists every host the software contacts and why,
checked against a capture of an hour of use. That includes the browser's own calls to Google.

## Read more

| | |
|---|---|
| [The Fox](docs/the-fox.md) | What it notices, how it answers, its own browser and cursor |
| [Their hands, your screen](docs/hands.md) | What the Fox may do on the computer, and how you grant it |
| [A desk that forgives, and remembers](docs/desk.md) | Undo, the library, "where did I read that?" |
| [After dark](docs/after-dark.md) | Night, dreams, the real sun, the night's digestion |
| [The Owl](docs/the-owl.md) | An optional, talkative reading companion |
| [Characters](docs/characters.md) | Make your own: a character is a folder, with no code |
| [Using it](docs/using-it.md) · [What a grown-up gets](docs/grown-up.md) | Day-to-day use |
| [For children](docs/children.md) | **Experimental:** a family computer mode |
| [Developing](docs/developing.md) · [How it is tested](docs/testing.md) | The VM, recordings, the tests |
| [Pixel art, drawn in code](docs/pixel-art.md) | How the Fox is drawn afresh every frame |
| [The OS image](docs/os-image.md) | A bootable image. **Untested on real hardware** |

All the docs: [docs/](docs/README.md).

## Status and limits

- Runs only in the Lima VM on macOS. A Linux host may work with Lima but is untested.
- The bootable OS image has only been booted in virtual machines, and there is no published update
  channel yet.
- Children's mode has been tried by simulated families, never by real ones. It is not a
  parental-control or safety product.
- The Fox's models are Claude (Anthropic) and, optionally, Jev (TypeSafe). Other providers are not
  supported yet.

## Contributing, security, licence

[CONTRIBUTING.md](CONTRIBUTING.md) · [SECURITY.md](SECURITY.md) (please report vulnerabilities
privately) · [CHANGELOG.md](CHANGELOG.md)

MIT licence: see [LICENSE](LICENSE). The Fox and the Owl are drawn by code (`shell/liveart.py`), and
most other characters' sprites are generated by code (`art/`). The Apple's sprites were made with
Google's Gemini image model.
