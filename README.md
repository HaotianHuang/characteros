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

## Watch the 60s trailer

[![CharacterOS 60-second launch trailer preview](media/previews/trailer_preview.gif)](https://haotianhuang.github.io/characteros/#trailer)

**[▶ Play the full 60s trailer in your browser (1080p @ 60 fps with sound — no download)](https://haotianhuang.github.io/characteros/#trailer)** · [Watch all clips](https://haotianhuang.github.io/characteros/)

## Cool things you can do

Every clip below plays right here—click any clip to stream the full `1080p @ 60 fps` version with sound in your browser (no download):

| | |
|---|---|
| **1. Burn to forget (zero trace)**<br>[![Burn to forget](media/previews/01_burn_to_forget.gif)](https://haotianhuang.github.io/characteros/#clip-1)<br>Click the fireplace → page flies into the fire, wiping library, margins & history. ([▶ Play HD + sound](https://haotianhuang.github.io/characteros/#clip-1)) | **2. Fox pencils margin notes**<br>[![Fox pencils margin notes](media/previews/02_margin_notes.gif)](https://haotianhuang.github.io/characteros/#clip-2)<br>Notes & paw prints live in the margin beside your prose—never overwriting your words. ([▶ Play HD + sound](https://haotianhuang.github.io/characteros/#clip-2)) |
| **3. 1-click Undo (copy-on-write)**<br>[![1-click Undo](media/previews/03_undo_the_world.gif)](https://haotianhuang.github.io/characteros/#clip-3)<br>Every edit pops a diff card backed by btrfs clones for instant Put back & Undo on disk. ([▶ Play HD + sound](https://haotianhuang.github.io/characteros/#clip-3)) | **4. Fox's own research browser**<br>[![Fox's own research browser](media/previews/04_fox_own_browser.gif)](https://haotianhuang.github.io/characteros/#clip-4)<br>Opens a glowing browser beside you, wears goggles, reads & annotates without stealing focus. ([▶ Play HD + sound](https://haotianhuang.github.io/characteros/#clip-4)) |
| **5. Two cursors, two keyboards**<br>[![Two cursors, two keyboards](media/previews/05_two_cursors.gif)](https://haotianhuang.github.io/characteros/#clip-5)<br>Multi-seat Wayland: you and the Fox type into separate windows at the exact same time. ([▶ Play HD + sound](https://haotianhuang.github.io/characteros/#clip-5)) | **6. Physical body (ride & yank)**<br>[![Physical body ride and yank](media/previews/06_window_physics.gif)](https://haotianhuang.github.io/characteros/#clip-6)<br>Drag gently and it rides along; yank the window out from under its paws and it huffs. ([▶ Play HD + sound](https://haotianhuang.github.io/characteros/#clip-6)) |

## Try it

You need a Mac (Apple silicon or Intel, macOS 13 or later) with [Homebrew](https://brew.sh),
about 15 GB of free disk and 6 GB of free memory. For the Fox's mind you'll want a
[TypeSafe](https://console.typesafe.ai) key, plus any AI you like for its words (see [Its mind](#its-mind)).

```bash
brew install lima
```

```bash
git clone https://github.com/HaotianHuang/characteros.git && cd characteros
```

```bash
./vm/up.sh
```

This creates a Fedora VM called `characteros` and installs the desktop. On an M1 Max it took about a minute and a half,
plus downloading Fedora (about 600 MB) the first time.

```bash
./vm/set-key.sh
```

It asks for your TypeSafe key first, then which AI should give the Fox its words: Claude, OpenAI,
Gemini, OpenRouter, Ollama running free on your Mac, or any other OpenAI-compatible service. It
lists that service's models for you to pick from and tries one question. Keys are typed where they
don't show and are stored only inside the VM. Press Enter to skip any step.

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

### Its mind

The Fox thinks in two speeds, and you choose who supplies each.

- **First: [TypeSafe](https://console.typesafe.ai)'s Jev** (`./vm/set-key.sh typesafe`). It gives
  quick, typed judgments of the page in front of the Fox (what you're doing there, whether it's
  private, its tone, whether it's one of your interests) in about a fifth of a second. That lets its body react to what you
  open before you've asked anything.
- **Then any AI you like for its words** (`./vm/set-key.sh`, or name one: `./vm/set-key.sh gemini`).
  It answers you, researches in a browser of its own, and writes alongside you. Choose from:

  | Choice | What you need |
  |---|---|
  | `anthropic`: Claude | A key from console.anthropic.com. Prompt caching makes a question cost from under a cent to about five cents ([measured](PRIVACY.md#cost)) |
  | `openai` | A key from platform.openai.com |
  | `gemini`: Google | A key from aistudio.google.com |
  | `openrouter` | One key for hundreds of models from many labs |
  | `ollama` | Nothing: [Ollama](https://ollama.com) on your Mac. Free, and nothing leaves your computer. The VM reaches it at `host.lima.internal` |
  | `other` | The address of any service that speaks the OpenAI chat API (LM Studio, vLLM, Groq, Together, ...) |

  You pick two models: a capable one for its words, and an optional small, fast one for its first
  word while the other thinks. A model that can see pictures lets it look at the screen.

- **With neither,** the Fox still lives on the screen. It wanders, naps, reacts to your windows,
  follows your pointer and says its few built-in lines ("What's your name?"), but it can't answer
  questions.

## What leaves your computer

Short version: page judgments go to TypeSafe if you set that key. What you ask, and what is needed
to answer it, goes to the AI you chose for its words, or to no one, if that's Ollama on your Mac. Pages that look private (mail, banks, messages, sign-ins) are never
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
- The Fox has been used most with Claude for its words, and its prompts were tuned there. Other
  models work (Gemini was tried end to end), but small local models may answer less well.

## Contributing, security, licence

[CONTRIBUTING.md](CONTRIBUTING.md) · [SECURITY.md](SECURITY.md) (please report vulnerabilities
privately) · [CHANGELOG.md](CHANGELOG.md)

MIT licence: see [LICENSE](LICENSE). The Fox and the Owl are drawn by code (`shell/liveart.py`), and
most other characters' sprites are generated by code (`art/`). The Apple's sprites were made with
Google's Gemini image model.
