# Developing MoonOceans Agent

## Use the dev environment, not your real state

Run the checkout through `scripts/dev.sh`:

```bash
scripts/dev.sh                       # normal app window
scripts/dev.sh --server-only --port 8799
scripts/dev.sh --version
MOONOCEANS_DEV_DIR=/tmp/mo-dev scripts/dev.sh   # somewhere else than ./.dev
```

It isolates **both** layers, so nothing you do while developing shows up in — or
overwrites — the state you actually work with:

| Layer | Production | With `scripts/dev.sh` |
| --- | --- | --- |
| mini-code sessions | `~/.cache/mini/sessions` | `~/.cache/mini-dev/sessions` |
| per-project agent dir | `<project>/.mini` | `<project>/.mini-dev` |
| MoonOceans Agent config | `~/.config/moonoceans` | `./.dev/home` |
| MoonOceans Agent cache (session index, records) | `~/.cache/moonoceans` | `./.dev/cache` |

How: `MOONOCEANS_HOME` / `MOONOCEANS_CACHE` for MoonOceans Agent, and
`MINI_CODE_SESSION_NAMESPACE=dev` which mini-code inherits and turns into its
`--session-namespace dev` (that is what redirects both the session cache and the
project's `.mini` directory). `PYTHONPATH` is set to the checkpoint so the
checkout wins over an installed `moonoceans`.

`.dev/` is git-ignored. To get the same isolation by hand:

```bash
export MOONOCEANS_HOME=$PWD/.dev/home MOONOCEANS_CACHE=$PWD/.dev/cache
export MINI_CODE_SESSION_NAMESPACE=dev
python3 -m moonoceans
```

## Anything that starts sessions in a test

Screenshots, scripted UI runs and manual demos must pass the same isolation, or
they leak demo sessions into the real session list (they are just files in the
mini-code cache, so they would show up in the installed app's session list).
For a chat created through the API, add the cache override to the chat options:

```json
{ "model": "...", "url": "...", "extra_args": "--cache-dir /tmp/mo-dev/mini" }
```

and give the chat a throwaway workdir (`/tmp/mo-dev/work`) so the `.mini-dev`
pointer lands there too. Clean those directories up afterwards.

## Tests

```bash
python3 -m unittest discover -s tests -v
```

They run against the sibling `mini-code-cli` checkout when it is present.

### UI tests (headless browser)

`tests/test_ui.py` drives the real interface — the local server, the bundled
`app.js` and a mock OpenAI-compatible model — in headless Chromium, and covers
the default behaviour a user meets on a fresh install: boot, start a session,
send a prompt, switch between sessions, the sidebar notification dot, and the
session settings window.

Playwright is an optional *test* dependency, never a runtime one:

```bash
python3 -m pip install playwright
python3 -m playwright install chromium
python3 -m unittest discover -s tests -p "test_ui.py" -v
```

Without Playwright the module is skipped, so the plain suite still passes on a
checkout that has not installed it. CI runs it in its own job.
