# TTY-STARFORCE

Vertical shoot-'em-up for the terminal, inspired by Tehkan's 1984 arcade classic *Star Force*. Zero-dependency Python 3 + curses, with Calderon/Purser docking, the assembling Larios, secret ground targets, 2-Player Co-Op (`--2p`) with co-pilot AI/bridge support, and a `--crt` green phosphor mode.

## Quick start

```bash
curl -fsSLO https://github.com/odgerz/tty-starforce/releases/latest/download/tty-starforce.py && chmod +x tty-starforce.py && ./tty-starforce.py
```

Or run it with Python directly:

```bash
python3 tty-starforce.py
python3 tty-starforce.py --crt
python3 tty-starforce.py --2p --p2-ai
python3 tty-starforce.py --demo
```

Needs Python 3 and a terminal of at least 64x20. 80x24 is fully supported. No pip packages.

## Features

- 25 Greek-letter areas, `ALPHA` through `OMEGA` and `INFINITY`, then an endless loop
- 12 enemy families: `Galli`, `Lope`, `Riva`, `Titta`, `Obsess` (splits into 4 lava fragments), `Splitta`, `Guiler`, `Zoff`, `Drone`, `Meteor`
- Authentic Calderon / Purser docking: shoot the sealed Calderon carrier to release the friendly Purser, then fly into it to upgrade the Final Star with twin lasers and a 1.5x vertical speed boost
- 9-piece assembling Larios mid-area. Destroy its flashing core for the `50,000` point timing bonus (`3,000` otherwise)
- Area Boss at the end of each area. Its opening sweep direction follows the authentic `(score // 100) % 2` odd/even trick
- Destructible ground targets and classic secrets: `Bera`, `Kera`, `Turret`, linked `Gymdas` clusters (`+2,000` when all members are destroyed), `Zmuda` green arrows (`10,000` for a 4x same-column streak, `80,000` for 16x), `Magikka` (1UP), and the rare Area 13 `NU` `Cleopatra` (`1,000,000`)
- **2-Player Co-Op (`--2p` / `--2P` / `--coop`)**: twin ships on the same playfield with P1/P2 lives, life-share revive (`C`), built-in wingman co-pilot AI (`--p2-ai` or toggle with `B`), and an optional zero-dependency JSONL bot bridge (`--2p-bridge`) over local TCP `host:port` or Unix domain socket
- Extra ships at 20,000, 70,000, and every 80,000 after
- First-class `80x24` layout with a right-hand HUD and a full bottom key bar
- `--crt` / `--phosphor` monochrome green mode, `--ascii` glyphs, and `--demo` AI attract mode
- Persistent 1P top score in `~/.local/share/tty-starforce/top_score.json` (`--2p` and `--demo` never overwrite 1P records)
- Zero dependencies: Python 3 standard library + `curses`

## Screenshots

![TTY-STARFORCE title screen at 80x24](tty-starforce-title.png)

![Full-color 80x24 gameplay with Larios and the Purser twin laser](tty-starforce-preview.png)

![Monochrome green phosphor --crt mode](tty-starforce-crt.png)

### High-Score Run

![Area 06 Zeta — 4,272,800](screenshots/highscore-zeta.png)

*Area 06 Zeta — 4,272,800*

## Controls

### 1-Player Mode

| Key | Action |
| --- | --- |
| Arrows or `W` `A` `S` `D` | Move the Final Star (8 directions) |
| `Space` / `Z` | Fire laser |
| `F` | Toggle auto-fire (on by default) |
| `P` | Pause |
| `Esc` | Pause; while paused, return to the title |
| `Q` | Return to the title (while playing or paused) |

### 2-Player Co-Op Mode (`--2p`)

| Key | Action |
| --- | --- |
| `W` `A` `S` `D` + `Space` / `Z` | Move & fire P1 (Final Star) |
| Arrows + `Enter` / `.` | Move & fire P2 (Wingman) |
| `B` | Toggle P2 co-pilot AI on/off |
| `C` | Share 1 life to revive a downed wingman |
| `P` / `Esc` / `Q` | Pause / Return to title |

On the title screen, `Left` / `Right` pick the difficulty, `Enter` / `Space` starts, `D` starts the AI demo, and `Q` / `Esc` quits. After a game over, `R` / `Enter` / `Space` starts again and `Q` / `Esc` returns to the title.

## Co-Pilot Bridge (`--2p-bridge`)

Pass `--2p-bridge 127.0.0.1:8799` (TCP) or `--2p-bridge /tmp/starforce-p2.sock` (Unix socket) to let an external bot pilot P2 over newline-delimited JSON:

- **Game -> Bot:** `{"tick": 42, "area": "ALPHA", "score": 1200, "p1": {...}, "p2": {...}, "enemies": [...], "bullets": [...], "ground": [...], "boss": {...}, "larios": {...}}`
- **Bot -> Game:** `{"dx": -1, "dy": 0, "fire": true}`

If no bot is connected or the connection drops, P2 falls back cleanly to keyboard or `--p2-ai` control.

## CLI flags

| Flag | Effect |
| --- | --- |
| `--crt` / `--phosphor` | Monochrome green phosphor CRT styling |
| `--ascii` | ASCII-only glyphs instead of Unicode |
| `--no-color` | Disable colors (also honors `NO_COLOR`) |
| `--demo` | AI attract mode (score never saved) |
| `--2p` / `--2P` / `--coop` | 2-Player Co-Op mode (does not overwrite 1P top score) |
| `--p2-ai` | Built-in co-pilot wingman AI for P2 in `--2p` mode |
| `--2p-bridge TARGET` | Optional JSONL bot bridge for P2 (`host:port` or Unix socket) |
| `--difficulty {easy,normal,hard}` | Difficulty (default: normal) |
| `--area AREA` | Starting Greek area, 1-25 or `ALPHA`..`OMEGA`/`INFINITY` |
| `--seed SEED` | Random seed |
| `--self-test` | Run built-in tests and exit |

## License

MIT
