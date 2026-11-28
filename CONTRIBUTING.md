# Contributing

Thank you for trying CharacterOS. Issues and pull requests are welcome.

## Before you start

- Get the Fox running with the [quickstart](README.md#try-it).
- Read [docs/developing.md](docs/developing.md): it covers the VM, the tests, recording a
  sitting, and exporting what the Fox took in.
- For a new character, start from [characters/README.md](characters/README.md). A character is a
  folder of JSON, Markdown and sprites, with no code.

## Tests

The unit tests need Python 3.10 or later with `numpy` (`python3 -m pip install numpy`).

```bash
python3 -m unittest discover -s tests/unit -t .     # the logic, on the Mac: no VM, no keys (~40 s)
python3 tests/all.py                                # everything, including desktop tests in the VM
```

CI runs the unit tests, a secret scan (gitleaks) and a licence check (REUSE) on every push.

## What a good change looks like

- **The Fox mostly shows, and rarely speaks.** Keep its lines short, and let it act with its cursor.
- **Nothing new leaves the computer without being written down.** If your change sends anything
  anywhere, update [PRIVACY.md](PRIVACY.md) in the same pull request.
- **Private pages stay private.** Anything that reads pages must respect `chard/runtime.is_private`.
- **A failed model call is never an answer.** When a model can't be reached, the character does
  less. It must never do the wrong thing instead.

By contributing you agree that your contribution is licensed under the MIT licence.
