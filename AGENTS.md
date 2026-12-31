# MoonOceans Agent — agent card

A local-first desktop shell for [mini-code](../mini-code-cli). Read this before
changing anything, and read the companion card in `../mini-code-cli/AGENTS.md`
for the engine.

## Shape of the system

- `moonoceans/server.py` — `ThreadingHTTPServer` + SSE, bearer token, static UI.
- `moonoceans/manager.py` — `Manager` (config, hosts, live `Chat`s) and `Chat`
  (one `mini-code --protocol` process, its transcript, its SSE subscribers).
- `moonoceans/hosts.py` — local / SSH spawn specs, ControlMaster options, the
  remote zero-dependency zipapp, session listing.
- `moonoceans/web/{index.html,app.js,styles.css}` — the whole frontend.
- `scripts/` — `build_app.py` (PyInstaller), `package_desktop.py` (sign,
  notarize, DMG/zip), `release.py` (build + package + checksums + publish).

The frontend is **one hand-written ES module with no build step and no npm**.
Edit `app.js` directly; `node --check moonoceans/web/app.js` is the syntax gate.

## Ground rules

- **Every DOM binding lives in `bindEvents()`.** Sidebar, drawer, transcript and
  queue interactions are delegated from there. A binding that goes missing is a
  *silent* feature outage — no error, the click just does nothing.
- **The two version strings must agree**: `pyproject.toml` and
  `moonoceans/__init__.py::__version__`. `tests/test_moonoceans.py::VersionTest`
  fails locally and the release workflow fails in CI when they disagree.
- **mini-code is pinned exactly** (`dependencies = ["mini-code-cli==X"]`).
  Release mini-code first: a pin with no release makes every CI job fail.
- **Lock order.** `Chat._handle_event` runs under `Chat.lock` and calls into the
  manager; `Manager` methods call into chats under `Manager._lock`. So chat-lock
  code must never take `Manager._lock` — that is why the global activity hub has
  its own `Manager._activity_lock` (`broadcast_activity`, `subscribe_activity`).
- **Approvals are never persisted.** `always` is session- and tool-scoped; DENY
  tier commands stay refused even in sudo mode.
- Secrets are masked in the API (`has_api_key`, `api_key_hint`,
  `has_ssh_password`), live in a 0600 config, and SSH passwords go to `ssh`
  through `SSH_ASKPASS` from a 0600 temp file — never back to the browser.
- The server binds `127.0.0.1` and every `/api/*` route (including the SSE
  streams) requires the per-launch token (`secrets.compare_digest`).

## Commands

```bash
python3 -m unittest discover -s tests -v     # 31 unit tests
node --check moonoceans/web/app.js           # frontend syntax gate
scripts/dev.sh                               # isolated dev state (see docs/DEVELOPING.md)
scripts/dev.sh --server-only --port 8799
```

## UI tests (the only browser coverage)

`tests/test_ui.py` drives the real interface in headless Chromium — real server,
real `app.js`, mock OpenAI-compatible model. Playwright is an **optional test
dependency**; the module skips itself when it is missing, so the plain suite
still passes. CI runs it in the `ui` job.

```bash
python3 -m pip install playwright && python3 -m playwright install chromium
python3 -m unittest discover -s tests -p "test_ui.py" -v
```

Harness traps that cost real time — do not relearn them:

- **"Ready" is not a signal that a session was created.** The composer already
  reads `Ready · <model>` for the session that is open, so waiting on it returns
  immediately and the prompt you then "send" goes to the *previous* chat. Wait
  for `localStorage['sa.chat']` to change (set by `applySnapshot`), or for the
  sidebar row count to grow.
- **`wait_for_selector` waits for *visible*.** `#modal-backdrop.hidden` and the
  settings rows (first group is a closed `<details>`) never become visible —
  pass `state="attached"`.
- **`time.sleep` does not pump Playwright's sync event loop**, so `page.on(...)`
  callbacks only fire on the next API call. Instrument inside the page instead
  (`window.fetch` wrapper, `unhandledrejection` listener).
- Keep assertions on `#transcript .entry-message.{user,assistant} .message-body`
  and `.session-item[data-session-id]`; those are stable.

## Release

```bash
# both arches, signed + notarized (profile name predates the rename — it is only
# a notarytool keychain credential)
MOONOCEANS_NOTARY_PROFILE=superagent-notary \
MOONOCEANS_ARCH="arm64 universal" \
MOONOCEANS_UNIVERSAL_PYTHON=~/Library/Frameworks/Python.framework/Versions/3.12/bin/python3.12 \
  python3 scripts/release.py --attach-ci
```

- **Universal needs a universal2 CPython** (the python.org framework, as above).
  Homebrew's Python is single-arch and cannot merge the two slices.
- `package_desktop.py --sign-binary` signs `dist/moonoceans` **in place**; the
  artifact you upload must be copied *after* that step (see Incidents).
- Versions live in `pyproject.toml`, `__version__`, the git tag, and the
  websites. All four move together.
- PyPI upload order is **mini-code first, then moonoceans**.

Full checklist: `docs/RELEASING.md`.

## Websites (both must move with a release)

| Repo | What to bump |
| --- | --- |
| `ai-nikolai.github.io` | `_pages/projects.md` — tag line, download label, all 8 asset URLs |
| `moonoceans-ai.github.io` | `index.html` (`softwareVersion`, hero button, asset cards + `data-asset`, footer badge, JS `PIN`) and `docs/index.html` |

`install.sh` / `install.ps1` are mirrors: `ai-nikolai.github.io` copies are
byte-identical to this repo's; the `moonoceans-ai.github.io` copies differ only
by the `moonoceans.com` host and must not be "fixed".

## Incidents — why this code looks the way it does

- **0.2.5 sidebar regression.** Removing the `super-mode-btn` handler took the
  whole neighbouring `bindEvents()` block with it, including the delegated
  `sessions-list` click handler: clicking a session did nothing. Five helpers
  (`toggleHostGroup`, `openExportSessionModal`, `confirmDeleteSession`,
  `copyText`, `api.queueReorder`, `api.queueCancel`) were left defined but
  unreferenced — unreferenced helpers are the tell. Restored; guarded by
  `test_switching_sessions_swaps_the_transcript`.
  *Rule: deleting a binding means re-reading the whole block, and re-checking
  for orphaned helpers.*
- **Ad-hoc signed artifacts.** `release.py` copied the built executable to its
  upload name *before* packaging, so the binary the curl installer fetches was
  an ad-hoc copy of the unsigned build (`flags=0x2(adhoc)`) while the log
  reported a successful Developer ID signature. The copy now happens after
  packaging. *Rule: verify a release artifact with `codesign -dv`, not the log.*
- **Super Mode is per session, not per sidebar** — chosen at creation, fixed for
  the session's life, exposed as `snapshot.super_mode`, and it is what makes
  `/api/sessions/overview?chat=<id>` return cross-host rows. There is no sidebar
  toggle any more; do not re-add one.

## Current feature worth knowing: notification dots

- `Chat._notify_activity_locked("turn.end")` → `Manager.broadcast_activity` →
  `GET /api/events` (a second SSE stream, chat-independent, token-guarded).
- `turn.end` **only** — a dot means a finished LLM turn, never a streamed delta.
- The frontend keys unread state by `host:session` in `store.unreadSessions`,
  ignores the session currently on screen, and clears the key in
  `applySnapshot`. `.session-dot.unread` is green; the selected session keeps
  the plain dot (the old green `.live` dot for the active session is gone).

## Known debt

- `app.js` is ~4.4k lines in one file; the markdown renderer
  (`escapeHtml` first, then regex) is the main XSS surface.
- ~42 broad `except Exception:` blocks, mostly deliberate best-effort paths —
  but `ProtocolConnection._dispatch` swallows every handler exception silently.
- The bearer token travels in the SSE URL query string (needed for
  `EventSource`); fine on loopback, but it lands in logs.
- `dist/` is ~777 MB of local build output; it is git-ignored — never commit it.
