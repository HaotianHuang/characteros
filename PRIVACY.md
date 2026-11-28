# What leaves your computer

CharacterOS watches the screen so that the Fox can be good company, which makes it one of the
more watchful programs you could run. This page lists everything the software sends anywhere,
and why. It comes from two sources: a reading of every network call in the code, and a
capture of an hour of real use in the VM (see [How this was checked](#how-this-was-checked)).
If you find traffic that isn't listed here, that's a bug: please report it privately (see
[SECURITY.md](SECURITY.md)).

## The short version

- **No AI sees anything without a key.** With no API keys set, no model receives anything. The
  only traffic is what you browse yourself, plus public fetches made with no cookies (read-ahead of
  articles, PDFs), which are listed below.
- **TypeSafe (Jev)**, if you set that key, receives each new page you open (title, address, the
  words on the screen, sometimes a screenshot) so the Fox can react to it within a fifth of a second.
- **The AI you chose for its words** (Claude, OpenAI, Gemini, OpenRouter, another service, or
  Ollama on your own computer) receives what you ask the Fox, plus what it needs to answer. That
  can include the page in front of you, a passage you selected, notes from its notebook and
  library, its model of you, and sometimes a screenshot. With Ollama, none of it leaves your computer.
- **Private pages are never sent or kept.** Mail, banks, messages, sign-ins and pages that look like
  them are excluded by their address (`chard/runtime.is_private`) before anything else happens. If Jev
  judges a page private, it isn't kept either.
- **Everything the Fox remembers stays in the VM**, in files you can read, and wipe, from
  Settings → Memory.

## Every destination

| Where | When | What is sent | Code |
|---|---|---|---|
| `api.typesafe.ai` | Each new page or tab, and some of what you say to the Fox (to route it). Only with a TypeSafe key | The page's title, address and visible words, sometimes a screenshot. Never a private page | `chard/jev.py`, `chard/eyes.py` |
| The AI you chose for words: `api.anthropic.com`, `api.openai.com`, `generativelanguage.googleapis.com`, `openrouter.ai`, the address you gave, or Ollama on your Mac (`host.lima.internal`) | When you ask something; when the Fox decides to say something; once a night (the digestion) | The instruction, what the Fox can see and remember that bears on it, sometimes a screenshot. Every request is written to the journal first | `chard/brain.py`, `chard/openai_compat.py`, `chard/digest.py` |
| Search engines (`search.brave.com`, `bing.com`, `html.duckduckgo.com`) | When you ask the Fox to research something | The search words, from the Fox's own browser, with its own profile and none of your cookies | `chard/den.py` |
| `commons.wikimedia.org` | When you ask for a picture in your document | The search words | `chard/den.py`, `chard/pictures.py` |
| The article's own site | Read-ahead: a post you dwelt on links to an article | A plain fetch of that public page, with no cookies. At most a few an hour, never a private host | `chard/ahead.py` |
| The PDF's own site | A PDF is open in your browser | A plain fetch of the same PDF, with no cookies, never from a private host | `chard/documents.py` |
| Any site you visit | You browse | Whatever your browser sends: CharacterOS doesn't add to it | — |
| Google (`safebrowsing.googleapis.com`, `optimizationguide-pa.googleapis.com`, `update.googleapis.com`, `*.gvt1.com`, `accounts.google.com`, `www.gstatic.com`) | Whenever the browser runs | Chromium's own background services: Safe Browsing checks, its page "optimization guide", component updates, and a sign-in check. This is the browser, not CharacterOS, and it happens with any stock Chromium. See the note below | Chromium |

**About Chromium's own traffic.** The hour-long capture showed Chromium contacting Google on its
own, as a stock Chromium does. v0.1 doesn't turn these services off. Safe Browsing in particular
protects you. You can switch them off in the browser's settings, or with a policy file in
`/etc/chromium/policies/managed/`.

**Once, at setup, if you choose:**

| Where | When | Code |
|---|---|---|
| `huggingface.co` | Downloading the local vision model (SmolVLM-500M, 546 MB) that describes pictures on this computer. The pictures themselves are never sent | `docs/the-fox.md` |
| `storage.googleapis.com` | `mac/setup-gaze.sh`: the face-landmark model for eye tracking, which runs on the Mac | `mac/setup-gaze.sh` |
| `aus5.mozilla.org`, `dl.google.com` | `desktop/films.sh`: the browser module for protected video (Netflix) | `desktop/films.sh` |
| Fedora's mirrors, PyPI | `vm/up.sh` installs packages and the Anthropic SDK | `vm/provision.sh` |

**Not in a v0.1 VM:** the OS image's updater (`/usr/libexec/characteros-update`) contacts a container
registry only if the image was built with `CHARACTEROS_UPDATE_FROM`, and there is no published one yet.
`art/generate.py` calls Google's Gemini only when a developer runs it, to draw sprites.

## What stays on your computer

Inside the VM, under `~/.local/state/characteros/` and `~/.local/share/characteros/` (the vision model, pictures) (live mode keeps its own copy under
`~/.local/state/characteros/live-*` and `/tmp/characteros-live-state`):

| File | What |
|---|---|
| `journal.jsonl` | Everything the characters did and said, and everything sent to a model |
| `rewind.jsonl` | A few lines every 15 seconds, when the screen changed: page, words on screen, what was under your pointer. Kept for a week. Never a private page, never on a child's account |
| `library.db` | Passages from what you read and wrote, so "where did I read that?" has an answer |
| `memory.db`, `notebook.jsonl`, `threads.json` | What the Fox remembers about you, the notebook you share, the threads of thought |
| `model-of-you.json`, `digests/` | The Fox's model of you, made each night. You can read and change it line by line |
| `~/.config/characteros/env` | Your API keys, readable only by you |

On the Mac, `mac/context-mcp.py` (only if you set it up) lets another AI on your Mac ask the VM for
this context. It doesn't listen on the network: it talks over stdio.

## Children

On a child's account there is no browser sense, no rewind and no nightly digestion. See
[docs/children.md](docs/children.md). The mode is experimental.

## Cost

TypeSafe and whichever AI you chose for words bill you directly, and Ollama on your own computer is
free. The figures below are for Claude, the one measured. Other services price differently, and
they cache the Fox's long standing instructions on their own terms (some automatically, some not
at all), whereas with Claude the Fox asks for that caching explicitly. Measured on 28 November 2026 with `vm/try-brain.py`
(Claude Opus 5.5 at $4 per million input tokens, $20 per million output, $0.20 per million cache reads):

| | Tokens | Cost |
|---|---|---|
| A question, while the conversation is warm | ~9,200 read from cache, ~110 new, ~230 out | about **$0.007** |
| The first question after five quiet minutes | plus ~9,000 written to the cache | about **$0.05** |
| The quick first thought (Claude Haiku 5.5) | ~1,100 in, ~40 out | under $0.001 |

So an hour with a couple of dozen questions, in a few bursts, comes to a few tens of cents. On
top of that come the Fox's own occasional remarks and, once a night, the digestion of the day,
which sends the day's shorter export. The digestion's cost grows with how much you read, and it
hasn't been measured yet. TypeSafe bills separately for page judgments: see its pricing.

To see your spending, check your account's usage page with that service. To stop all spending,
remove the keys from `~/.config/characteros/env` in the VM.

## How this was checked

On 28 November 2026:

1. **The code.** Every network call in `chard/`, `shell/`, `desktop/`, `mac/`, `extension/` and
   `image/usr/` was listed (`urlopen`, `HTTPSConnection`, the Anthropic client, `fetch`), with every
   hard-coded host.
2. **An hour of use.** In the development VM, with both keys set, `vm/simulate.py` played a grown-up
   reading and browsing for an hour (Wikipedia, YouTube, Reddit) while `tcpdump` logged every DNS
   lookup and `ss -tnp` logged, once a second, every open connection and the process that held it.
   The CharacterOS processes (`python3`) connected only to `api.anthropic.com` and `api.typesafe.ai`.
   Everything else came from Chromium: the sites visited, plus Chromium's own Google services listed
   above. Other development jobs were running in the same VM at the time. They run the same code, so
   the list of hosts stands, but the hour's connection counts are not one person's.
3. **What was written.** Every file changed during the hour was listed. Apart from browser profiles
   and caches, the characters wrote only inside their own state and data folders.

What the capture didn't exercise: the Fox's research browser (search engines), read-ahead, PDF
fetching, picture search, the night's digestion and the night shift. Their hosts come from the code
alone.
