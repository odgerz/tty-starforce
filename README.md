# TTY-STARFORCE

Vertical shoot-'em-up for the terminal, inspired by Tehkan's 1984 arcade classic *Star Force*. Zero-dependency Python 3 + curses, with Purser docking, the assembling Larios, secret ground targets, and a `--crt` green phosphor mode.

## Quick start

```bash
curl -fsSLO https://github.com/odgerz/tty-starforce/releases/latest/download/tty-starforce.py && chmod +x tty-starforce.py && ./tty-starforce.py
```

Or run it with Python directly:

```bash
python3 tty-starforce.py
python3 tty-starforce.py --crt
python3 tty-starforce.py --demo
```

Needs Python 3 and a terminal of at least 64x20. 80x24 is fully supported. No pip packages.

## Features

- 25 Greek-letter areas, `ALPHA` through `OMEGA` and `INFINITY`, then an endless loop
- 12 enemy families: `Galli`, `Lope`, `Riva`, `Titta`, `Obsess` (splits into 4 lava fragments), `Splitta`, `Guiler`, `Zoff`, `Drone`, `Meteor`
- Purser docking: fly into the Purser, or shoot it to call it down, to upgrade the Final Star with twin lasers and a speed boost
- 9-piece assembling Larios mid-area. Destroy its core while it flashes for the `50,000` point timing bonus (`3,000` otherwise)
- Area Boss at the end of each area. Its opening sweep direction follows the authentic `(score // 100) % 2` odd/even trick
- Destructible ground targets and classic secrets: `Bera`, `Kera`, `Turret`, linked `Gymdas` clusters (`+2,000` for clearing a cluster), `Zmuda` green arrows (`10,000` for a 4x same-column streak, `80,000` for 16x), `Magikka` (1UP), and the hidden `Cleopatra` (`1,000,000`)
- Extra ships at 20,000, 70,000, and every 80,000 after
- First-class `80x24` layout with a right-hand HUD and a full bottom key bar
- `--crt` / `--phosphor` monochrome green mode, `--ascii` glyphs, and `--demo` AI attract mode
- Persistent top score in `~/.local/share/tty-starforce/top_score.json`
- Zero dependencies: Python 3 standard library + `curses`

## Screenshots

![TTY-STARFORCE title screen at 80x24](tty-starforce-title.png)

![Full-color 80x24 gameplay with Larios and the Purser twin laser](tty-starforce-preview.png)

![Monochrome green phosphor --crt mode](tty-starforce-crt.png)

## Controls

| Key | Action |
| --- | --- |
| Arrows or `W` `A` `S` `D` | Move the Final Star (8 directions) |
| `Space` / `Z` | Fire laser |
| `F` | Toggle auto-fire (on by default) |
| `P` | Pause |
| `Esc` | Pause; while paused, return to the title |
| `Q` | Return to the title (while playing or paused) |

On the title screen, `Left` / `Right` pick the difficulty, `Enter` / `Space` starts, `D` starts the AI demo, and `Q` / `Esc` quits. After a game over, `R` / `Enter` / `Space` starts again and `Q` / `Esc` returns to the title. In `--demo`, `Q` / `Esc` returns to the title.

Terminals report key presses and auto-repeat, not releases, so holding a direction relies on your terminal's key repeat.

## CLI flags

| Flag | Effect |
| --- | --- |
| `--crt` / `--phosphor` | Monochrome green phosphor CRT styling |
| `--ascii` | ASCII-only glyphs instead of Unicode |
| `--no-color` | Disable colors (also honors `NO_COLOR`) |
| `--demo` | AI attract mode (score never saved) |
| `--difficulty {easy,normal,hard}` | Difficulty (default: normal) |
| `--area AREA` | Starting Greek area, 1-25 or `ALPHA`..`OMEGA`/`INFINITY` |
| `--seed SEED` | Random seed |
| `--self-test` | Run built-in tests and exit |

## License

MIT
