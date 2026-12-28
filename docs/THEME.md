# MoonOceans themes

MoonOceans Agent has three themes, all defined as CSS custom properties in
[`moonoceans/web/styles.css`](../moonoceans/web/styles.css):

- **Solar Light** (`:root`) — warm paper surfaces, deep teal accent.
- **Solar Night** (`@media (prefers-color-scheme: dark)` and
  `[data-theme="dark"]`) — dark red-brown surfaces, ember accent.
- **MoonOceans** (`[data-theme="moonoceans"]`) — night-ocean blues with the
  red crescent moon as accent and the moon river as the info/link colour.

`System` (the default, `data-theme` unset) follows the operating system.

## The logo

The mark is a **waxing red crescent moon over the night ocean with a moon river**
below it — the lit limb is on the right, the horns face left:
`moonoceans/web/icon.png` is the single source: the favicon, the sidebar brand mark,
the macOS app icon (`icon.icns`) and the Windows icon (`icon.ico`) are all that
same picture, with `scripts/generate_icons.py` deriving the other sizes from the
one renderer.

## Core colours

| Token | Solar Light | Solar Night | MoonOceans | Used for |
| --- | --- | --- | --- | --- |
| `--bg` | `#f7f6f2` | `#140c0b` | `#071726` | window + top bar background |
| `--bg-elevated` | `#ffffff` | `#1c1210` | `#0d2334` | modals, cards |
| `--sidebar-bg` | `#efede7` | `#0e0807` | `#05121e` | session rail |
| `--panel` | `#ffffff` | `#1c1210` | `#0d2334` | drawers, prompt cards |
| `--code-bg` | `#f1efe9` | `#100908` | `#06131f` | code blocks |
| `--border` | `#e3e0d7` | `#2d1b17` | `#14304a` | hairline borders |
| `--border-strong` | `#cfc9bc` | `#472a23` | `#24506e` | hover / focus borders |
| `--text` | `#1c1e21` | `#f4e8e2` | `#e8f2f8` | body copy |
| `--text-soft` | `#40444a` | `#dcc6bd` | `#bcd4e4` | secondary copy |
| `--muted` | `#6c7077` | `#aa9187` | `#88a6bc` | labels, meta |
| `--faint` | `#969aa1` | `#7c6258` | `#5d7d94` | disabled, hints |
| `--accent` | `#0f766e` | `#e8704f` | `#e8704f` | primary actions, the crescent mark |
| `--accent-hover` | `#0b5f59` | `#f58c6b` | `#f58c6b` | accent hover |
| `--accent-soft` | `rgba(15,118,110,.10)` | `rgba(232,112,79,.15)` | `rgba(232,112,79,.15)` | accent washes |
| `--user-bg` | `#e9ebe6` | `#271815` | `#0f2c42` | user message bubbles |
| `--danger` | `#b42318` | `#ff6f61` | `#ff6f61` | errors, DENY |
| `--warn` | `#a15c07` | `#f2b45f` | `#f2b45f` | warnings, ASK |
| `--ok` | `#067647` | `#9ccf87` | `#7fd2b0` | success |
| `--info` | `#175cd3` | `#e6b37a` | `#7fc9e8` | informational notes |

The accent carries the theme's name: **teal** by day, **ember** by night,
**red crescent moon** over the **night ocean** in MoonOceans. The
crescent mark (favicon, sidebar brand, About panel, app icon) carries the accent
colour itself, painted by `scripts/generate_icons.py`.

## The native window chrome

The macOS `WKWebView` shell (`moonoceans/shell.py`) paints its title bar with
`--bg` so the window chrome matches the page instead of showing the system grey:

- the window is created with `titlebarAppearsTransparent = true` and a Solar
  light background, and
- on every `applyTheme()` the web UI posts
  `{theme: "light" | "dark", background: "<--bg>"}` to the `theme` script
  message handler, which sets `window.backgroundColor` and
  `NSAppearance(named: .aqua / .darkAqua)` (so the traffic lights and title text
  keep contrast).

Anything that changes `--bg` therefore moves the title bar with it — there is no
second place to edit. `window.matchMedia("(prefers-color-scheme: dark)")` is
watched so *System* repaints the chrome when the OS appearance changes.

## Adding or changing a colour

1. Edit the token in **both** blocks of `styles.css` (`:root` and the dark
   media query); a token present in only one theme silently falls back to the
   light value in the other.
2. Never hard-code a hex in a component rule — use the token, or the theme stops
   matching.
3. If the new colour is part of the app's core surface, add it to the table
   above.
