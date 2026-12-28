#!/usr/bin/env python3
"""
tty-starforce.py — Vertical terminal shoot-'em-up inspired by Tehkan's 1984
arcade classic Star Force. Zero external dependencies (Python 3 stdlib + curses).

MIT License. Original clean-room implementation.

Controls:
  Arrows / WASD   Move Final Star (8-directional)
  Space / Z       Fire laser
  F               Toggle auto-fire (default ON)
  P / Esc         Pause / Return to title
  Q               Quit (from pause or title)
"""

from __future__ import annotations

import argparse
import curses
import json
import locale
import math
import os
import random
import re
import signal
import socket
import sys
import time
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

# --------------------------------------------------------------------------
# Constants & Configuration
# --------------------------------------------------------------------------

VERSION = "1.1.0"

PF_W = 54          # Playfield inner width at standard 80x24
PF_H = 21          # Playfield inner height at standard 80x24
HUD_W = 23         # Right-hand HUD box outer width (56 + 1 + 23 = 80)
MIN_COLS = 64
MIN_ROWS = 20

FPS = 30.0
DT = 1.0 / FPS
ESC_SEQ_WAIT_S = 0.05
MAX_TOP_SCORE = 99_999_999

GREEK_AREAS: Tuple[Tuple[str, str, str], ...] = (
    ("ALPHA",    "Α", "A"),
    ("BETA",     "Β", "B"),
    ("GAMMA",    "Γ", "G"),
    ("DELTA",    "Δ", "D"),
    ("EPSILON",  "Ε", "E"),
    ("ZETA",     "Ζ", "Z"),
    ("ETA",      "Η", "H"),
    ("THETA",    "Θ", "O"),
    ("IOTA",     "Ι", "I"),
    ("KAPPA",    "Κ", "K"),
    ("LAMBDA",   "Λ", "L"),
    ("MU",       "Μ", "M"),
    ("NU",       "Ν", "N"),
    ("XI",       "Ξ", "X"),
    ("OMICRON",  "Ο", "O"),
    ("PI",       "Π", "P"),
    ("RHO",      "Ρ", "R"),
    ("SIGMA",    "Σ", "S"),
    ("TAU",      "Τ", "T"),
    ("UPSILON",  "Υ", "Y"),
    ("PHI",      "Φ", "F"),
    ("CHI",      "Χ", "C"),
    ("PSI",      "Ψ", "W"),
    ("OMEGA",    "Ω", "Q"),
    ("INFINITY", "∞", "8"),
)

DIFFICULTY_PARAMS: Dict[str, Dict[str, float]] = {
    "easy":   {"enemy_speed": 0.85, "bullet_speed": 0.80, "fire_rate": 0.72, "spawn_rate": 0.85, "lives": 4},
    "normal": {"enemy_speed": 1.00, "bullet_speed": 1.00, "fire_rate": 1.00, "spawn_rate": 1.00, "lives": 3},
    "hard":   {"enemy_speed": 1.18, "bullet_speed": 1.22, "fire_rate": 1.32, "spawn_rate": 1.18, "lives": 3},
}

CHEAT_NAMES: Tuple[str, ...] = ("dev", "nyaa", "lyna", "bonk", "miku", "slime", "hazel")

LOGO_UNI: Tuple[str, ...] = (
    "▀█▀ ▀█▀ █ █     █▀▀ ▀█▀ ▄▀█ █▀█ █▀▀ █▀█ █▀█ █▀▀ █▀▀",
    " █   █  ▀█▀ ▀▀▀ ▀▀█  █  █▀█ █▀▄ █▀▀ █ █ █▀▄ █   █▀▀",
    " ▀   ▀   ▀      ▀▀▀  ▀  ▀ ▀ ▀ ▀ ▀   ▀▀▀ ▀ ▀ ▀▀▀ ▀▀▀",
)

LOGO_ASCII: Tuple[str, ...] = (
    "=== === = =     === ===  =  === === === === === ===",
    r" |   |  \=/ --- \=\  |  |=| |=\ |=  | | |=\ |   |= ",
    " |   |   |      ===  |  | | | | |   === | | === ===",
)

# Color pair indices
C_DEFAULT = 0
C_SHIP = 1       # Cyan bold (Final Star)
C_PURSER = 2     # Yellow bold (Purser / Twin laser / Gold bonus)
C_LASER = 3      # Bright white/cyan laser
C_ENEMY_A = 4    # Red bold (Galli, Obsess, Boss)
C_ENEMY_B = 5    # Magenta bold (Lope, Guiler, Splitta)
C_ENEMY_C = 6    # Green bold (Riva, Zmuda, Magikka)
C_GROUND = 7     # Blue/dim terrain
C_EXPLODE = 8    # Yellow/red explosion
C_HUD = 9        # Cyan/white HUD
C_DIM = 10       # Dim stars / borders
C_CRT = 11       # Green phosphor CRT
C_CRT_DIM = 12   # Dim green phosphor CRT


# --------------------------------------------------------------------------
# High-Score Persistence
# --------------------------------------------------------------------------

def get_top_score_path() -> str:
    xdg = os.environ.get("XDG_DATA_HOME")
    if xdg and os.path.isabs(xdg):
        base = xdg
    else:
        base = os.path.join(os.path.expanduser("~"), ".local", "share")
    return os.path.join(base, "tty-starforce", "top_score.json")


def clamp_top(val: object) -> int:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        return 0
    if isinstance(val, float) and not math.isfinite(val):
        return 0
    return max(0, min(MAX_TOP_SCORE, int(val)))


def load_top_score(path: Optional[str] = None) -> int:
    pth = path or get_top_score_path()
    try:
        with open(pth, "r", encoding="utf-8") as f:
            data = json.load(f)
        raw = data.get("top_score", 0) if isinstance(data, dict) else data
        return clamp_top(raw)
    except Exception:
        return 0


def save_top_score(score: int, path: Optional[str] = None) -> bool:
    pth = path or get_top_score_path()
    tmp = f"{pth}.tmp.{os.getpid()}"
    try:
        if os.path.isdir(pth) and not os.path.islink(pth):
            return False
        parent = os.path.dirname(pth)
        if parent:
            os.makedirs(parent, exist_ok=True)
        payload = {"top_score": clamp_top(score)}
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(payload, f)
            f.flush()
            try:
                os.fsync(f.fileno())
            except OSError:
                pass
        os.replace(tmp, pth)
        return True
    except Exception:
        try:
            if os.path.lexists(tmp):
                os.unlink(tmp)
        except Exception:
            pass
        return False


def active_cheats(args: argparse.Namespace) -> List[str]:
    return [name for name in CHEAT_NAMES if getattr(args, name, False)]


def can_persist_score(args: argparse.Namespace) -> bool:
    if getattr(args, "demo", False) or getattr(args, "self_test", False):
        return False
    if getattr(args, "coop", False) or getattr(args, "p2_ai", False) or getattr(args, "bridge", None):
        return False
    if active_cheats(args):
        return False
    return True


def _codeset_is_utf8() -> bool:
    try:
        enc = locale.getpreferredencoding(False) or ""
        return "UTF" in enc.upper()
    except Exception:
        return False


# --------------------------------------------------------------------------
# Entities & Data Structures
# --------------------------------------------------------------------------

@dataclass
class Bullet:
    x: float
    y: float
    vx: float
    vy: float
    friendly: bool
    twin: bool = False
    alive: bool = True


@dataclass
class Enemy:
    kind: str
    x: float
    y: float
    vx: float
    vy: float
    hp: int = 1
    max_hp: int = 1
    age: float = 0.0
    phase: float = 0.0
    fire_cd: float = 1.0
    score: int = 200
    radius_x: float = 1.2
    radius_y: float = 0.8
    tag: str = ""
    primed: bool = False
    split_done: bool = False
    alive: bool = True


@dataclass
class GroundTarget:
    kind: str          # bera, kera, gymdas, bonus_b, zmuda, magikka, hidden_h, cleopatra, turret
    x: float
    y: float
    hp: int = 1
    max_hp: int = 1
    revealed: bool = True
    reveal_hits: int = 0
    cluster_id: int = 0
    col_bucket: int = 0
    fire_cd: float = 1.8
    destroyed: bool = False
    crater_age: float = 0.0


@dataclass
class LariosPart:
    dx: float          # target offset from core
    dy: float
    x: float           # current world x
    y: float           # current world y
    stage: int         # 1 = axial (cross), 2 = diagonal
    docked: bool = False


@dataclass
class LariosState:
    active: bool = False
    phase: str = "idle"     # idle, approach, cross, diag, flash, attack, retreat
    x: float = PF_W * 0.5
    y: float = -2.0
    hp: int = 8
    max_hp: int = 8
    timer: float = 0.0
    flash_timer: float = 0.0
    fire_cd: float = 0.8
    parts: List[LariosPart] = field(default_factory=list)
    bonus_awarded: bool = False


@dataclass
class AreaBoss:
    active: bool = False
    phase: str = "idle"     # idle, approach, battle
    area_idx: int = 0
    x: float = PF_W * 0.5
    y: float = 3.0
    vx: float = 12.0
    vy: float = 0.0
    hp: int = 8
    max_hp: int = 8
    timer: float = 0.0
    fire_cd: float = 0.9
    guard_l_hp: int = 4
    guard_r_hp: int = 4
    guard_l_cd: float = 1.2
    guard_r_cd: float = 0.7
    initial_dir: int = 1    # +1 or -1 from classic (score // 100) % 2 trick


@dataclass
class Particle:
    x: float
    y: float
    vx: float
    vy: float
    ch: str
    color: int
    ttl: float


@dataclass
class Popup:
    x: float
    y: float
    text: str
    color: int
    ttl: float = 1.35


@dataclass
class Star:
    x: float
    y: float
    speed: float
    layer: int  # 0 = far, 1 = mid


# --------------------------------------------------------------------------
# Enemy Family Specifications (12 authentic 1984-inspired families)
# --------------------------------------------------------------------------

ENEMY_SPECS: Dict[str, Dict[str, object]] = {
    "galli":   {"hp": 1, "score": 200,  "uni": "▼",   "asc": "v",   "color": C_ENEMY_A, "rx": 1.1, "ry": 0.8},
    "lope":    {"hp": 1, "score": 300,  "uni": "◆",   "asc": "V",   "color": C_ENEMY_B, "rx": 1.1, "ry": 0.8},
    "riva":    {"hp": 1, "score": 300,  "uni": "▾",   "asc": "Y",   "color": C_ENEMY_C, "rx": 1.1, "ry": 0.8},
    "titta":   {"hp": 1, "score": 400,  "uni": "❖",   "asc": "X",   "color": C_ENEMY_B, "rx": 1.2, "ry": 0.8},
    "obsess":  {"hp": 2, "score": 800,  "uni": "◉",   "asc": "O",   "color": C_ENEMY_A, "rx": 1.3, "ry": 0.9},
    "lava":    {"hp": 1, "score": 150,  "uni": "•",   "asc": "o",   "color": C_EXPLODE, "rx": 0.8, "ry": 0.7},
    "splitta": {"hp": 1, "score": 500,  "uni": "◇",   "asc": "M",   "color": C_ENEMY_B, "rx": 1.2, "ry": 0.8},
    "guiler":  {"hp": 3, "score": 1000, "uni": "❂",   "asc": "@",   "color": C_ENEMY_B, "rx": 1.4, "ry": 0.9},
    "zoff":    {"hp": 1, "score": 350,  "uni": "◄",   "asc": "<",   "color": C_ENEMY_C, "rx": 1.1, "ry": 0.8},
    "drone":   {"hp": 1, "score": 250,  "uni": "▽",   "asc": "u",   "color": C_ENEMY_A, "rx": 1.0, "ry": 0.8},
    "meteor":  {"hp": 2, "score": 600,  "uni": "✦",   "asc": "#",   "color": C_EXPLODE, "rx": 1.2, "ry": 0.8},
    "purser":  {"hp": 1, "score": 1000, "uni": "◄P►", "asc": "<P>", "color": C_PURSER,  "rx": 1.8, "ry": 1.0},
}


# --------------------------------------------------------------------------
# Zero-Dependency Co-Pilot Bridge (--2p-bridge: TCP host:port or Unix socket)
# --------------------------------------------------------------------------

class CoOpBridge:
    """Non-blocking JSONL bridge for an external P2 co-pilot bot.

    Accepts a single client over TCP (host:port / tcp://host:port) or a Unix
    domain socket path. Sends frame-state JSON lines and reads {dx, dy, fire}
    JSON lines without ever blocking or crashing the game loop.
    """

    def __init__(self, target: str) -> None:
        self.target = target.strip()
        self.server: Optional[socket.socket] = None
        self.client: Optional[socket.socket] = None
        self.unix_path: Optional[str] = None
        self._rx_buf = b""
        self.connected = False
        self.last_cmd: Dict[str, object] = {}
        self._start()

    def _start(self) -> None:
        tgt = self.target
        if tgt.startswith("tcp://"):
            tgt = tgt[6:]
        try:
            if ":" in tgt and not tgt.startswith("/"):
                host, port_s = tgt.rsplit(":", 1)
                port = int(port_s)
                srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                srv.bind((host or "127.0.0.1", port))
                srv.listen(1)
                srv.setblocking(False)
                self.server = srv
            else:
                if os.path.exists(tgt):
                    try:
                        os.unlink(tgt)
                    except OSError:
                        pass
                srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                srv.bind(tgt)
                srv.listen(1)
                srv.setblocking(False)
                self.server = srv
                self.unix_path = tgt
        except OSError:
            self.server = None

    def bound_address(self) -> Optional[object]:
        if self.server is None:
            return None
        try:
            return self.server.getsockname()
        except OSError:
            return None

    def _drop_client(self) -> None:
        if self.client is not None:
            try:
                self.client.close()
            except OSError:
                pass
            self.client = None
        self.connected = False
        self._rx_buf = b""

    def _accept_if_ready(self) -> None:
        if self.server is None or self.client is not None:
            return
        try:
            conn, _ = self.server.accept()
            conn.setblocking(False)
            self.client = conn
            self.connected = True
            self._rx_buf = b""
        except BlockingIOError:
            pass
        except OSError:
            pass

    def poll_command(self) -> Optional[Dict[str, object]]:
        self._accept_if_ready()
        if self.client is None:
            return None
        try:
            chunk = self.client.recv(4096)
            if chunk == b"":
                self._drop_client()
                return None
            self._rx_buf += chunk
            if len(self._rx_buf) > 32768:
                self._rx_buf = self._rx_buf[-8192:]
        except BlockingIOError:
            pass
        except OSError:
            self._drop_client()
            return None

        cmd: Optional[Dict[str, object]] = None
        while b"\n" in self._rx_buf:
            line, self._rx_buf = self._rx_buf.split(b"\n", 1)
            line = line.strip()
            if not line:
                continue
            try:
                parsed = json.loads(line.decode("utf-8", "replace"))
                if isinstance(parsed, dict):
                    cmd = parsed
                    self.last_cmd = parsed
            except Exception:
                pass
        return cmd

    def send_state(self, state: Dict[str, object]) -> None:
        self._accept_if_ready()
        if self.client is None:
            return
        try:
            payload = (json.dumps(state, separators=(",", ":")) + "\n").encode("utf-8")
            self.client.sendall(payload)
        except BlockingIOError:
            pass
        except OSError:
            self._drop_client()

    def close(self) -> None:
        self._drop_client()
        if self.server is not None:
            try:
                self.server.close()
            except OSError:
                pass
            self.server = None
        if self.unix_path and os.path.exists(self.unix_path):
            try:
                os.unlink(self.unix_path)
            except OSError:
                pass
            self.unix_path = None


# --------------------------------------------------------------------------
# Core Game Engine
# --------------------------------------------------------------------------

class StarForceGame:
    def __init__(
        self,
        difficulty: str = "normal",
        start_area: int = 1,
        seed: Optional[int] = None,
        demo: bool = False,
        cheats: Sequence[str] = (),
        pf_w: int = PF_W,
        pf_h: int = PF_H,
        coop: bool = False,
        p2_ai: bool = False,
        bridge: Optional[CoOpBridge] = None,
    ) -> None:
        self.difficulty = difficulty if difficulty in DIFFICULTY_PARAMS else "normal"
        self.diff_cfg = DIFFICULTY_PARAMS[self.difficulty]
        self.seed = seed if seed is not None else random.randint(1, 999_999)
        self.rng = random.Random(self.seed)
        self.demo = demo
        self.coop = bool(coop or p2_ai or bridge is not None)
        self.p2_ai = bool(p2_ai)
        self.bridge = bridge
        self.tick = 0
        self.cheats = set(cheats)
        self.pf_w = pf_w
        self.pf_h = pf_h

        self.start_area_idx = max(0, (start_area - 1) % len(GREEK_AREAS))
        self.area_idx = self.start_area_idx
        self.area_loop = 0

        self.score = 0
        self.top_score = 0
        self.next_extend = 20_000
        self.extend_step = 50_000  # 20k, 70k, then every 80k

        base_lives = int(self.diff_cfg["lives"])
        if "nyaa" in self.cheats:
            base_lives = max(base_lives, 6)
        elif any(c in self.cheats for c in ("bonk", "miku", "slime", "hazel")):
            base_lives = max(base_lives, 5)
        self.lives = base_lives

        self.state = "playing"   # playing, paused, gameover
        self.game_over = False
        self.paused = False

        # Player 1 state (Final Star)
        self.px = self.pf_w * (0.35 if self.coop else 0.5)
        self.py = self.pf_h - 3.0
        self.pvx = 0.0
        self.pvy = 0.0
        self.purser = any(c in self.cheats for c in ("dev", "nyaa", "lyna"))
        self.invuln_timer = 2.0
        self.respawn_timer = 0.0
        self.fire_cd = 0.0
        self.auto_fire = True
        self.shield_charge = 1 if "lyna" in self.cheats else 0
        self.shield_regen_timer = 0.0

        # Smooth directional hold timers for responsive terminal movement
        self.hold_l = 0.0
        self.hold_r = 0.0
        self.hold_u = 0.0
        self.hold_d = 0.0

        # Player 2 state (Wingman in --2p co-op mode)
        self.p2_lives = base_lives if self.coop else 0
        self.p2_x = self.pf_w * 0.65
        self.p2_y = self.pf_h - 3.0
        self.p2_vx = 0.0
        self.p2_vy = 0.0
        self.p2_purser = any(c in self.cheats for c in ("dev", "nyaa", "lyna"))
        self.p2_invuln_timer = 2.0
        self.p2_respawn_timer = 0.0
        self.p2_fire_cd = 0.0
        self.p2_auto_fire = True
        self.p2_hold_l = 0.0
        self.p2_hold_r = 0.0
        self.p2_hold_u = 0.0
        self.p2_hold_d = 0.0

        # Scroll, parallax, wave & event timers
        self.time = 0.0
        self.scroll_y = 0.0
        self.parallax_x = 0.0
        self.area_timer = 0.0
        self.area_kills = 0
        self.area_bonus_b = 0
        self.wave_idx = 0
        self.wave_cd = 0.9
        self.ground_cd = 0.65
        self.purser_cd = 14.0
        self.larios_spawned_in_area = False
        self.area_banner_timer = 2.4
        self.area_banner_text = self._area_banner_label()

        # Separate 4-hit counters for Zmuda & Magikka + Zmuda column streak
        self.zmuda_hits = 0
        self.magikka_hits = 0
        self.zmuda_streak = 0
        self.zmuda_last_col = -1
        self.next_cluster_id = 1
        self.gymdas_escaped_clusters: set = set()
        self.cleo_spawned_in_area = False
        self.cleo_spawned_in_loop = False
        self.magikka_spawned_in_area = False

        # Stats for telemetry & tests
        self.enemies_killed = 0
        self.ground_destroyed = 0
        self.larios_bonuses = 0
        self.cleo_bonuses = 0
        self.zmuda_bonuses = 0
        self.magikka_bonuses = 0
        self.gymdas_bonuses = 0
        self.bosses_defeated = 0
        self.pursers_docked = 0

        # Active entities
        self.bullets: List[Bullet] = []
        self.enemies: List[Enemy] = []
        self.ground: List[GroundTarget] = []
        self.particles: List[Particle] = []
        self.popups: List[Popup] = []
        self.stars: List[Star] = []
        self.larios = LariosState()
        self.boss = AreaBoss()
        self.hud_callout = self._initial_callout()
        self.hud_callout_timer = 3.0 if self.hud_callout else 0.0

        self._init_stars()
        self._seed_initial_ground()

    def _initial_callout(self) -> str:
        if "dev" in self.cheats:
            return "DEV MODE [N:SKIP]"
        if "nyaa" in self.cheats:
            return "NYAA REFLEX!"
        if "lyna" in self.cheats:
            return "LYNA TARGET LOCK!"
        if "bonk" in self.cheats:
            return "BONK BONUS HUNT!"
        if "miku" in self.cheats:
            return "MIKU CALM SKIES!"
        if "slime" in self.cheats:
            return "SLIME QA SHIELD!"
        if "hazel" in self.cheats:
            return "HAZEL LUCKY RUN!"
        return ""

    def _area_banner_label(self) -> str:
        name, sym, _ = GREEK_AREAS[self.area_idx % len(GREEK_AREAS)]
        loop_txt = f" +{self.area_loop}" if self.area_loop > 0 else ""
        return f"AREA {self.area_idx + 1:02d} {sym} {name}{loop_txt}"

    def area_name(self) -> str:
        return GREEK_AREAS[self.area_idx % len(GREEK_AREAS)][0]

    def area_symbol(self, ascii_only: bool = False) -> str:
        _, uni, asc = GREEK_AREAS[self.area_idx % len(GREEK_AREAS)]
        return asc if ascii_only else uni

    def _init_stars(self) -> None:
        self.stars.clear()
        for _ in range(34):
            layer = 0 if self.rng.random() < 0.65 else 1
            spd = 4.0 if layer == 0 else 8.0
            self.stars.append(Star(
                x=self.rng.uniform(0.5, self.pf_w - 0.5),
                y=self.rng.uniform(0.0, self.pf_h),
                speed=spd,
                layer=layer,
            ))

    def _seed_initial_ground(self) -> None:
        for row in (3.0, 8.0, 13.0):
            x = self.rng.uniform(6.0, self.pf_w - 6.0)
            self.ground.append(GroundTarget(kind="bera", x=x, y=row, hp=1, max_hp=1))

    # -- Scoring & Extra Lives ---------------------------------------------

    def add_score(self, points: int, popup_x: Optional[float] = None, popup_y: Optional[float] = None,
                  label: Optional[str] = None, color: int = C_PURSER) -> None:
        if points <= 0:
            return
        self.score = min(MAX_TOP_SCORE, self.score + points)
        if self.score > self.top_score:
            self.top_score = self.score
        while self.score >= self.next_extend:
            if self.lives > 0 and self.lives < 9:
                self.lives += 1
                self._set_callout("1UP EXTEND!", 2.5)
                self._add_popup(self.px, max(2.0, self.py - 1.5), "1UP!", C_PURSER, 1.8)
            if self.coop and self.p2_lives > 0 and self.p2_lives < 9:
                self.p2_lives += 1
                self._set_callout("1UP EXTEND!", 2.5)
                self._add_popup(self.p2_x, max(2.0, self.p2_y - 1.5), "P2 1UP!", C_ENEMY_B, 1.8)
            if self.next_extend == 20_000:
                self.next_extend = 70_000
            else:
                self.next_extend += 80_000
        if popup_x is not None and popup_y is not None:
            txt = label if label is not None else f"+{points}"
            self._add_popup(popup_x, popup_y, txt, color, 1.25)

    def _add_popup(self, x: float, y: float, text: str, color: int, ttl: float = 1.25) -> None:
        py = y
        for _ in range(4):
            clash = False
            for pop in self.popups:
                if abs(pop.y - py) < 1.15 and abs(pop.x - x) < (len(pop.text) + len(text)) * 0.5 + 1.5:
                    clash = True
                    break
            if not clash:
                break
            py = (py + 1.2) if py < 3.0 else (py - 1.2)
        py = max(1.0, min(self.pf_h - 1.5, py))
        self.popups.append(Popup(x, py, text, color, ttl))

    def _set_callout(self, text: str, duration: float = 2.4) -> None:
        self.hud_callout = text[:19]
        self.hud_callout_timer = duration

    # -- Controls ----------------------------------------------------------

    def press_dir(self, dx: int, dy: int) -> None:
        hold = 0.085
        if dx < 0:
            self.hold_l = hold
            self.hold_r = 0.0
        elif dx > 0:
            self.hold_r = hold
            self.hold_l = 0.0
        if dy < 0:
            self.hold_u = hold
            self.hold_d = 0.0
        elif dy > 0:
            self.hold_d = hold
            self.hold_u = 0.0

    def press_p2_dir(self, dx: int, dy: int) -> None:
        if not self.coop:
            return
        hold = 0.085
        if dx < 0:
            self.p2_hold_l = hold
            self.p2_hold_r = 0.0
        elif dx > 0:
            self.p2_hold_r = hold
            self.p2_hold_l = 0.0
        if dy < 0:
            self.p2_hold_u = hold
            self.p2_hold_d = 0.0
        elif dy > 0:
            self.p2_hold_d = hold
            self.p2_hold_u = 0.0

    def toggle_autofire(self) -> None:
        self.auto_fire = not self.auto_fire
        self._set_callout("AUTOFIRE ON" if self.auto_fire else "AUTOFIRE OFF", 1.4)

    def toggle_p2_ai(self) -> None:
        if not self.coop:
            return
        self.p2_ai = not self.p2_ai
        self._set_callout("P2 AI: ON" if self.p2_ai else "P2 AI: OFF", 1.6)

    def share_life(self) -> bool:
        """In --2p mode, transfer 1 life to revive a downed wingman."""
        if not self.coop or self.game_over:
            return False
        if self.lives <= 0 and self.p2_lives >= 2:
            self.p2_lives -= 1
            self.lives = 1
            self.respawn_timer = 0.0
            self.px = self.pf_w * 0.35
            self.py = self.pf_h - 3.0
            self.invuln_timer = 2.4
            self._set_callout("P1 REVIVED!", 2.0)
            self._add_popup(self.px, self.py - 1.0, "REVIVED!", C_SHIP, 1.4)
            return True
        if self.p2_lives <= 0 and self.lives >= 2:
            self.lives -= 1
            self.p2_lives = 1
            self.p2_respawn_timer = 0.0
            self.p2_x = self.pf_w * 0.65
            self.p2_y = self.pf_h - 3.0
            self.p2_invuln_timer = 2.4
            self._set_callout("P2 REVIVED!", 2.0)
            self._add_popup(self.p2_x, self.p2_y - 1.0, "REVIVED!", C_ENEMY_B, 1.4)
            return True
        return False

    def fire_p2_laser(self) -> bool:
        if not self.coop or self.game_over or self.p2_lives <= 0 or self.p2_respawn_timer > 0.0 or self.p2_fire_cd > 0.0:
            return False
        friendly_cnt = sum(1 for b in self.bullets if b.friendly and b.alive)
        max_shots = (16 if self.p2_purser else 10)
        if friendly_cnt >= max_shots:
            return False
        spd = -36.0 if self.p2_purser else -28.0
        cd = 0.11 if self.p2_purser else 0.17
        if self.p2_purser:
            self.bullets.append(Bullet(self.p2_x - 1.2, self.p2_y - 0.8, 0.0, spd, friendly=True, twin=True))
            self.bullets.append(Bullet(self.p2_x + 1.2, self.p2_y - 0.8, 0.0, spd, friendly=True, twin=True))
        else:
            self.bullets.append(Bullet(self.p2_x, self.p2_y - 0.8, 0.0, spd, friendly=True, twin=False))
        self.p2_fire_cd = cd
        return True

    def apply_p2_bridge_command(self, cmd: Dict[str, object]) -> None:
        if not self.coop or self.p2_lives <= 0:
            return
        dx_raw = cmd.get("dx", 0)
        dy_raw = cmd.get("dy", 0)
        dx = -1 if isinstance(dx_raw, (int, float)) and dx_raw < 0 else (1 if isinstance(dx_raw, (int, float)) and dx_raw > 0 else 0)
        dy = -1 if isinstance(dy_raw, (int, float)) and dy_raw < 0 else (1 if isinstance(dy_raw, (int, float)) and dy_raw > 0 else 0)
        if dx or dy:
            self.press_p2_dir(dx, dy)
        if cmd.get("fire"):
            self.fire_p2_laser()

    def export_bridge_state(self) -> Dict[str, object]:
        return {
            "tick": self.tick,
            "area": self.area_name(),
            "score": self.score,
            "p1": {
                "x": round(self.px, 2), "y": round(self.py, 2),
                "alive": self.lives > 0 and self.respawn_timer <= 0.0,
                "lives": self.lives, "purser": self.purser,
            },
            "p2": {
                "x": round(self.p2_x, 2), "y": round(self.p2_y, 2),
                "alive": self.p2_lives > 0 and self.p2_respawn_timer <= 0.0,
                "lives": self.p2_lives, "purser": self.p2_purser,
            },
            "enemies": [
                {"kind": e.kind, "x": round(e.x, 1), "y": round(e.y, 1), "primed": e.primed}
                for e in self.enemies if e.alive
            ][:24],
            "bullets": [
                {"x": round(b.x, 1), "y": round(b.y, 1), "vx": round(b.vx, 1), "vy": round(b.vy, 1)}
                for b in self.bullets if b.alive and not b.friendly
            ][:24],
            "ground": [
                {"kind": g.kind, "x": round(g.x, 1), "y": round(g.y, 1), "revealed": g.revealed}
                for g in self.ground if not g.destroyed
            ][:16],
            "boss": {"active": self.boss.active, "x": round(self.boss.x, 1), "y": round(self.boss.y, 1), "hp": self.boss.hp},
            "larios": {"active": self.larios.active, "phase": self.larios.phase, "x": round(self.larios.x, 1), "y": round(self.larios.y, 1)},
        }

    def fire_laser(self) -> bool:
        if self.game_over or self.lives <= 0 or self.respawn_timer > 0.0 or self.fire_cd > 0.0:
            return False
        friendly_cnt = sum(1 for b in self.bullets if b.friendly and b.alive)
        max_shots = (12 if self.coop else 8) if self.purser else (8 if self.coop else 4)
        if "nyaa" in self.cheats or "lyna" in self.cheats:
            max_shots += 4
        if friendly_cnt >= max_shots:
            return False

        spd = -36.0 if self.purser else -28.0
        cd = 0.11 if self.purser else 0.17
        if "nyaa" in self.cheats:
            cd *= 0.72
        if "lyna" in self.cheats:
            cd *= 0.65

        if self.purser:
            self.bullets.append(Bullet(self.px - 1.2, self.py - 0.8, 0.0, spd, friendly=True, twin=True))
            self.bullets.append(Bullet(self.px + 1.2, self.py - 0.8, 0.0, spd, friendly=True, twin=True))
        else:
            self.bullets.append(Bullet(self.px, self.py - 0.8, 0.0, spd, friendly=True, twin=False))
        self.fire_cd = cd
        return True

    def skip_area(self) -> None:
        """Dev-mode area skip."""
        self.enemies.clear()
        self.bullets = [b for b in self.bullets if b.friendly]
        self.larios = LariosState()
        self.boss = AreaBoss()
        self._advance_area(award_bonus=False)

    # -- Spawning: Waves, Ground, Purser, Larios, Area Boss ----------------

    def _difficulty_scale(self) -> float:
        return 1.0 + 0.06 * min(24, self.area_idx) + 0.25 * self.area_loop

    def _spawn_wave(self) -> None:
        if self.boss.active or self.larios.active:
            return
        scale = self._difficulty_scale() * self.diff_cfg["enemy_speed"]
        area = self.area_idx
        pool = ["galli", "lope", "riva", "titta"]
        if area >= 1 or self.wave_idx >= 2:
            pool.extend(["zoff", "splitta"])
        if area >= 2 or self.wave_idx >= 4:
            pool.extend(["obsess", "guiler"])
        if area >= 3 or self.wave_idx >= 6:
            pool.append("meteor")

        kind = pool[(self.wave_idx + area * 3) % len(pool)]
        self.wave_idx += 1
        spec = ENEMY_SPECS[kind]
        base_hp = int(spec["hp"])
        base_score = int(spec["score"])
        rx = float(spec["rx"])
        ry = float(spec["ry"])
        fire_mult = 1.0 / (self.diff_cfg["fire_rate"] * (1.0 + 0.04 * min(16, area)))

        if kind == "galli":
            count = 5
            start_x = self.rng.uniform(8.0, self.pf_w - 8.0)
            for i in range(count):
                self.enemies.append(Enemy(
                    kind="galli", x=start_x, y=-1.0 - i * 1.8,
                    vx=0.0, vy=7.5 * scale, hp=base_hp, max_hp=base_hp,
                    phase=start_x, fire_cd=(1.1 + i * 0.25) * fire_mult,
                    score=base_score, radius_x=rx, radius_y=ry,
                ))
        elif kind == "lope":
            for i in range(3):
                sx = 10.0 + i * ((self.pf_w - 20.0) / 2.0)
                self.enemies.append(Enemy(
                    kind="lope", x=sx, y=-1.0 - i * 1.5,
                    vx=0.0, vy=6.5 * scale, hp=base_hp, max_hp=base_hp,
                    phase=i * 1.3, fire_cd=(0.9 + i * 0.3) * fire_mult,
                    score=base_score, radius_x=rx, radius_y=ry,
                ))
        elif kind == "riva":
            for i in range(4):
                sx = self.rng.uniform(5.0, self.pf_w - 5.0)
                self.enemies.append(Enemy(
                    kind="riva", x=sx, y=-1.0 - i * 1.3,
                    vx=0.0, vy=11.5 * scale, hp=base_hp, max_hp=base_hp,
                    fire_cd=(1.0 + i * 0.2) * fire_mult,
                    score=base_score, radius_x=rx, radius_y=ry,
                ))
        elif kind == "titta":
            left_side = (self.wave_idx % 2 == 0)
            sx = 6.0 if left_side else self.pf_w - 6.0
            vx = 9.0 * scale if left_side else -9.0 * scale
            for i in range(4):
                self.enemies.append(Enemy(
                    kind="titta", x=sx, y=-1.0 - i * 1.7,
                    vx=vx, vy=5.5 * scale, hp=base_hp, max_hp=base_hp,
                    fire_cd=(0.8 + i * 0.25) * fire_mult,
                    score=base_score, radius_x=rx, radius_y=ry,
                ))
        elif kind == "obsess":
            sx = self.rng.uniform(10.0, self.pf_w - 10.0)
            self.enemies.append(Enemy(
                kind="obsess", x=sx, y=-1.5,
                vx=0.0, vy=5.2 * scale, hp=base_hp, max_hp=base_hp,
                fire_cd=1.1 * fire_mult, score=base_score, radius_x=rx, radius_y=ry,
            ))
        elif kind == "splitta":
            cx = self.rng.uniform(14.0, self.pf_w - 14.0)
            for sign in (-1, 1):
                self.enemies.append(Enemy(
                    kind="splitta", x=cx + sign * 2.0, y=-1.2,
                    vx=0.0, vy=7.0 * scale, hp=base_hp, max_hp=base_hp,
                    phase=float(sign), fire_cd=1.0 * fire_mult,
                    score=base_score, radius_x=rx, radius_y=ry,
                ))
        elif kind == "guiler":
            sx = self.rng.uniform(12.0, self.pf_w - 12.0)
            self.enemies.append(Enemy(
                kind="guiler", x=sx, y=-1.5,
                vx=6.0 * (1 if self.wave_idx % 2 == 0 else -1), vy=4.2 * scale,
                hp=base_hp, max_hp=base_hp, fire_cd=0.95 * fire_mult,
                score=base_score, radius_x=rx, radius_y=ry,
            ))
        elif kind == "zoff":
            from_left = (self.wave_idx % 2 == 0)
            for i in range(4):
                self.enemies.append(Enemy(
                    kind="zoff",
                    x=-1.5 - i * 2.8 if from_left else self.pf_w + 1.5 + i * 2.8,
                    y=3.0 + i * 1.4,
                    vx=(13.5 if from_left else -13.5) * scale,
                    vy=2.5 * scale,
                    hp=base_hp, max_hp=base_hp,
                    fire_cd=(0.8 + i * 0.2) * fire_mult,
                    score=base_score, radius_x=rx, radius_y=ry,
                ))
        elif kind == "meteor":
            for i in range(3):
                sx = self.rng.uniform(8.0, self.pf_w - 8.0)
                vx = self.rng.uniform(-6.0, 6.0)
                self.enemies.append(Enemy(
                    kind="meteor", x=sx, y=-1.0 - i * 2.2,
                    vx=vx, vy=12.5 * scale, hp=base_hp, max_hp=base_hp,
                    fire_cd=99.0, score=base_score, radius_x=rx, radius_y=ry,
                ))

    def spawn_purser(self) -> None:
        both_have = self.purser and (not self.coop or self.p2_lives <= 0 or self.p2_purser)
        if both_have or any(e.kind == "purser" and e.alive for e in self.enemies):
            return
        sx = self.rng.uniform(10.0, self.pf_w - 10.0)
        self.enemies.append(Enemy(
            kind="purser", x=sx, y=-1.5,
            vx=0.0, vy=5.8, hp=1, max_hp=1,
            fire_cd=99.0, score=1000, radius_x=1.8, radius_y=1.0,
        ))
        self._set_callout("CALDERON INBOUND!", 2.0)

    def _spawn_ground_feature(self) -> None:
        if self.boss.active:
            return
        r = self.rng.random()
        hazel_boost = "hazel" in self.cheats
        bonk_boost = "bonk" in self.cheats

        # Authentic Cleopatra rarity: Area 13 (NU) once per 25-area loop (or Hazel cheat)
        cleo_normal = (self.area_idx == 12) and (not self.cleo_spawned_in_loop) and (self.area_timer > 8.0)
        cleo_hazel = hazel_boost and (not self.cleo_spawned_in_area) and (self.area_timer > 4.0)
        if cleo_normal or cleo_hazel:
            self.cleo_spawned_in_area = True
            if cleo_normal:
                self.cleo_spawned_in_loop = True
            x = self.rng.uniform(10.0, self.pf_w - 10.0)
            self.ground.append(GroundTarget(
                kind="cleopatra", x=x, y=-1.0, hp=8, max_hp=8,
                revealed=False, reveal_hits=8,
            ))
            return

        if (not self.magikka_spawned_in_area) and (
            (hazel_boost and self.area_timer > 2.5) or (r < 0.09)
        ):
            self.magikka_spawned_in_area = True
            x = self.rng.uniform(8.0, self.pf_w - 8.0)
            self.ground.append(GroundTarget(kind="magikka", x=x, y=-1.0, hp=1, max_hp=1))
            return

        if r < 0.24:
            # Gymdas linked cluster (3 linked tiles)
            cid = self.next_cluster_id
            self.next_cluster_id += 1
            cx = self.rng.uniform(8.0, self.pf_w - 12.0)
            for dx, dy in ((0.0, 0.0), (2.5, 0.0), (1.25, -1.5)):
                self.ground.append(GroundTarget(
                    kind="gymdas", x=cx + dx, y=-1.0 + dy, hp=1, max_hp=1, cluster_id=cid,
                ))
        elif r < 0.44:
            # Zmuda green arrow column
            col_b = int(self.rng.choice([10, 20, 30, 40]))
            x = min(self.pf_w - 5.0, max(5.0, float(col_b)))
            self.ground.append(GroundTarget(kind="zmuda", x=x, y=-1.0, hp=1, max_hp=1, col_bucket=col_b))
        elif r < (0.72 if bonk_boost else 0.58):
            # Bonus Target (B)
            x = self.rng.uniform(6.0, self.pf_w - 6.0)
            self.ground.append(GroundTarget(kind="bonus_b", x=x, y=-1.0, hp=1, max_hp=1))
            if bonk_boost:
                x2 = max(5.0, min(self.pf_w - 5.0, x + 5.0))
                self.ground.append(GroundTarget(kind="bonus_b", x=x2, y=-2.0, hp=1, max_hp=1))
        elif r < 0.70:
            # Hidden H target
            x = self.rng.uniform(7.0, self.pf_w - 7.0)
            self.ground.append(GroundTarget(
                kind="hidden_h", x=x, y=-1.0, hp=1, max_hp=1, revealed=False, reveal_hits=2,
            ))
        elif r < 0.84:
            # Ground Turret
            x = self.rng.uniform(7.0, self.pf_w - 7.0)
            self.ground.append(GroundTarget(kind="turret", x=x, y=-1.0, hp=2, max_hp=2, fire_cd=1.2))
        else:
            # Small/Large structures (Bera / Kera)
            kind = "kera" if self.rng.random() < 0.45 else "bera"
            x = self.rng.uniform(6.0, self.pf_w - 6.0)
            self.ground.append(GroundTarget(kind=kind, x=x, y=-1.0, hp=1, max_hp=1))

    def start_larios(self) -> None:
        if self.larios.active or self.boss.active:
            return
        cx = self.pf_w * 0.5
        cy = 5.0
        parts = [
            # Stage 1: axial (cross)
            LariosPart(0.0, -2.0, cx, -3.0, stage=1),
            LariosPart(0.0, 2.0, cx, self.pf_h + 2.0, stage=1),
            LariosPart(-4.0, 0.0, -4.0, cy, stage=1),
            LariosPart(4.0, 0.0, self.pf_w + 4.0, cy, stage=1),
            # Stage 2: diagonal
            LariosPart(-3.0, -1.5, -3.0, -3.0, stage=2),
            LariosPart(3.0, -1.5, self.pf_w + 3.0, -3.0, stage=2),
            LariosPart(-3.0, 1.5, -3.0, self.pf_h + 2.0, stage=2),
            LariosPart(3.0, 1.5, self.pf_w + 3.0, self.pf_h + 2.0, stage=2),
        ]
        self.larios = LariosState(
            active=True, phase="approach", x=cx, y=-2.0,
            hp=6, max_hp=6, timer=0.0, flash_timer=0.0, fire_cd=0.9,
            parts=parts, bonus_awarded=False,
        )
        self.larios_spawned_in_area = True
        self._set_callout("WARNING: LARIOS!", 2.5)

    def start_boss(self) -> None:
        if self.boss.active:
            return
        self.larios = LariosState()
        # Authentic 1984 Star Force trick: (score // 100) % 2 selects initial sweep direction
        odd = (self.score // 100) % 2
        init_dir = -1 if odd else 1
        area = self.area_idx
        guard_cd = max(0.45, 1.35 - 0.10 * min(8, area))
        hp = 8 + min(8, self.area_loop * 2)
        self.boss = AreaBoss(
            active=True, phase="approach", area_idx=area,
            x=self.pf_w * 0.5, y=-2.0, vx=12.0 * init_dir, vy=0.0,
            hp=hp, max_hp=hp, timer=0.0, fire_cd=0.9,
            guard_l_hp=4, guard_r_hp=4,
            guard_l_cd=guard_cd, guard_r_cd=guard_cd * 0.6,
            initial_dir=init_dir,
        )
        self._set_callout(f"AREA {self.area_name()} BOSS!", 2.8)

    def _advance_area(self, award_bonus: bool = True) -> None:
        if award_bonus:
            clear_pts = 5000 + (self.area_idx + 1) * 1000 + self.area_bonus_b * 1000
            self.add_score(clear_pts, self.pf_w * 0.5, self.pf_h * 0.4,
                           label=f"AREA CLEAR +{clear_pts}!", color=C_PURSER)
            self.bosses_defeated += 1
        self.area_idx += 1
        if self.area_idx >= len(GREEK_AREAS):
            self.area_idx = 0
            self.area_loop += 1
            self.cleo_spawned_in_loop = False
        self.area_timer = 0.0
        self.area_kills = 0
        self.area_bonus_b = 0
        self.larios_spawned_in_area = False
        self.cleo_spawned_in_area = False
        self.magikka_spawned_in_area = False
        self.area_banner_text = self._area_banner_label()
        self.area_banner_timer = 2.6
        self._set_callout(f"AREA {self.area_idx + 1:02d} {self.area_name()}", 2.6)

    # -- AI Attract Mode (--demo) ------------------------------------------

    def _update_demo_ai(self, dt: float) -> None:
        if self.respawn_timer > 0.0:
            return
        # 1. Dodge nearest threatening enemy bullet
        danger_x = 0.0
        danger_y = 0.0
        for b in self.bullets:
            if not b.friendly and b.alive:
                dx = self.px - b.x
                dy = self.py - b.y
                dist2 = dx * dx + dy * dy
                if dist2 < 36.0 and dy > -1.5:
                    inv = 1.0 / max(0.5, math.sqrt(dist2))
                    danger_x += (dx if abs(dx) > 0.3 else (1.0 if self.px < self.pf_w * 0.5 else -1.0)) * inv * 4.0
                    danger_y += (1.0 if dy > 0 else -0.5) * inv * 2.0

        # 2. Avoid direct enemy collision (including sealed Calderon carrier)
        for e in self.enemies:
            if not e.alive or (e.kind == "purser" and e.primed):
                continue
            dx = self.px - e.x
            dy = self.py - e.y
            if dx * dx + dy * dy < 20.0:
                danger_x += (1.0 if dx >= 0 else -1.0) * 3.0
                danger_y += (1.0 if dy >= 0 else -1.0) * 1.5

        target_x = self.pf_w * 0.5 + math.sin(self.time * 1.1) * 14.0
        target_y = self.pf_h - 3.2

        # 3. Prioritize Purser release (shoot Calderon) and fly-in docking!
        pursers = [e for e in self.enemies if e.alive and e.kind == "purser"]
        if pursers and not self.purser:
            target_x = pursers[0].x
            if pursers[0].primed:
                target_y = min(self.pf_h - 2.0, max(4.0, pursers[0].y))
            else:
                target_y = self.pf_h - 3.2
        elif self.boss.active and self.boss.phase == "battle":
            target_x = self.boss.x
        elif self.larios.active:
            target_x = self.larios.x
        else:
            # Aim at lowest enemy or bonus ground target
            best_x = None
            best_y = -99.0
            for e in self.enemies:
                if e.alive and 0.5 < e.y < self.py - 2.0 and e.y > best_y:
                    best_y = e.y
                    best_x = e.x
            if best_x is None:
                for g in self.ground:
                    if not g.destroyed and 1.0 < g.y < self.py - 2.0:
                        best_x = g.x
                        break
            if best_x is not None:
                target_x = best_x

        steer_x = (target_x - self.px) * 0.55 + danger_x * 2.4
        steer_y = (target_y - self.py) * 0.55 + danger_y * 2.0
        dx = -1 if steer_x < -0.6 else (1 if steer_x > 0.6 else 0)
        dy = -1 if steer_y < -0.6 else (1 if steer_y > 0.6 else 0)
        if dx or dy:
            self.press_dir(dx, dy)
        self.fire_laser()

    def _update_p2_ai(self, dt: float) -> None:
        if not self.coop or self.p2_lives <= 0 or self.p2_respawn_timer > 0.0:
            return
        danger_x = 0.0
        danger_y = 0.0
        for b in self.bullets:
            if not b.friendly and b.alive:
                dx = self.p2_x - b.x
                dy = self.p2_y - b.y
                dist2 = dx * dx + dy * dy
                if dist2 < 36.0 and dy > -1.5:
                    inv = 1.0 / max(0.5, math.sqrt(dist2))
                    danger_x += (dx if abs(dx) > 0.3 else (1.0 if self.p2_x < self.pf_w * 0.5 else -1.0)) * inv * 4.2
                    danger_y += (1.0 if dy > 0 else -0.5) * inv * 2.0
        for e in self.enemies:
            if not e.alive or (e.kind == "purser" and e.primed):
                continue
            dx = self.p2_x - e.x
            dy = self.p2_y - e.y
            if dx * dx + dy * dy < 20.0:
                danger_x += (1.0 if dx >= 0 else -1.0) * 3.0
                danger_y += (1.0 if dy >= 0 else -1.0) * 1.5

        # Flank opposite side of P1 by default so both pilots cover the field
        flank_x = self.pf_w * 0.72 if self.px < self.pf_w * 0.5 else self.pf_w * 0.28
        target_x = flank_x + math.sin(self.time * 1.3 + 1.5) * 8.0
        target_y = self.pf_h - 3.2

        pursers = [e for e in self.enemies if e.alive and e.kind == "purser"]
        if pursers and not self.p2_purser:
            target_x = pursers[0].x
            target_y = min(self.pf_h - 2.0, max(4.0, pursers[0].y)) if pursers[0].primed else (self.pf_h - 3.2)
        elif self.boss.active and self.boss.phase == "battle":
            target_x = self.boss.x
        elif self.larios.active:
            target_x = self.larios.x
        else:
            best_x = None
            best_y = -99.0
            for e in self.enemies:
                if e.alive and 0.5 < e.y < self.p2_y - 2.0 and e.y > best_y:
                    best_y = e.y
                    best_x = e.x
            if best_x is not None:
                target_x = best_x

        steer_x = (target_x - self.p2_x) * 0.55 + danger_x * 2.4
        steer_y = (target_y - self.p2_y) * 0.55 + danger_y * 2.0
        dx = -1 if steer_x < -0.6 else (1 if steer_x > 0.6 else 0)
        dy = -1 if steer_y < -0.6 else (1 if steer_y > 0.6 else 0)
        if dx or dy:
            self.press_p2_dir(dx, dy)
        self.fire_p2_laser()

    # -- Main Simulation Tick ----------------------------------------------

    def update(self, dt: float) -> None:
        if self.paused or self.game_over:
            return
        dt = min(dt, 0.08)
        self.tick += 1
        self.time += dt
        self.area_timer += dt

        if self.area_banner_timer > 0.0:
            self.area_banner_timer = max(0.0, self.area_banner_timer - dt)
        if self.hud_callout_timer > 0.0:
            self.hud_callout_timer = max(0.0, self.hud_callout_timer - dt)
            if self.hud_callout_timer == 0.0:
                self.hud_callout = ""

        # Lyna regenerating shield
        if "lyna" in self.cheats and self.shield_charge == 0:
            self.shield_regen_timer += dt
            if self.shield_regen_timer >= 10.0:
                self.shield_charge = 1
                self.shield_regen_timer = 0.0

        # Demo AI
        if self.demo:
            self._update_demo_ai(dt)

        # Player 1 respawn & invulnerability
        if self.lives > 0:
            if self.respawn_timer > 0.0:
                self.respawn_timer = max(0.0, self.respawn_timer - dt)
                if self.respawn_timer == 0.0:
                    self.px = self.pf_w * (0.35 if self.coop else 0.5)
                    self.py = self.pf_h - 3.0
                    self.invuln_timer = 2.4
            else:
                if self.invuln_timer > 0.0:
                    self.invuln_timer = max(0.0, self.invuln_timer - dt)
                self._update_player(dt)

        if self.fire_cd > 0.0:
            self.fire_cd = max(0.0, self.fire_cd - dt)
        if self.auto_fire and self.lives > 0 and self.respawn_timer <= 0.0:
            self.fire_laser()

        # Player 2 (Co-op Wingman): bridge, AI, respawn, movement, firing
        if self.coop:
            if self.bridge is not None:
                cmd = self.bridge.poll_command()
                if cmd is not None:
                    self.apply_p2_bridge_command(cmd)
            if self.p2_ai and (self.bridge is None or not self.bridge.connected):
                self._update_p2_ai(dt)
            if self.p2_lives > 0:
                if self.p2_respawn_timer > 0.0:
                    self.p2_respawn_timer = max(0.0, self.p2_respawn_timer - dt)
                    if self.p2_respawn_timer == 0.0:
                        self.p2_x = self.pf_w * 0.65
                        self.p2_y = self.pf_h - 3.0
                        self.p2_invuln_timer = 2.4
                else:
                    if self.p2_invuln_timer > 0.0:
                        self.p2_invuln_timer = max(0.0, self.p2_invuln_timer - dt)
                    self._update_p2(dt)
            if self.p2_fire_cd > 0.0:
                self.p2_fire_cd = max(0.0, self.p2_fire_cd - dt)
            if self.p2_auto_fire and self.p2_lives > 0 and self.p2_respawn_timer <= 0.0:
                if self.bridge is None or not self.bridge.connected:
                    self.fire_p2_laser()

        # Scroll stars & ground
        ground_scroll = 0.0 if (self.boss.active and self.boss.phase == "battle") else 5.2
        self.scroll_y += ground_scroll * dt
        for s in self.stars:
            s.y += s.speed * dt
            if s.y >= self.pf_h:
                s.y -= self.pf_h
                s.x = self.rng.uniform(0.5, self.pf_w - 0.5)

        # Wave & event pacing
        if not self.boss.active:
            if not self.larios.active:
                self.wave_cd -= dt * self.diff_cfg["spawn_rate"]
                if self.wave_cd <= 0.0:
                    self._spawn_wave()
                    self.wave_cd = max(1.05, 2.35 - 0.06 * min(16, self.area_idx))

                self.ground_cd -= dt
                if self.ground_cd <= 0.0:
                    self._spawn_ground_feature()
                    self.ground_cd = self.rng.uniform(1.0, 1.75)

                self.purser_cd -= dt
                if self.purser_cd <= 0.0:
                    self.spawn_purser()
                    self.purser_cd = 18.0

            # Trigger Larios mid-area
            if not self.larios_spawned_in_area and (self.area_timer >= 14.0 or self.area_kills >= 12):
                self.start_larios()

            # Trigger Area Boss near end of area
            if not self.larios.active and (self.area_timer >= 32.0 or self.area_kills >= 28):
                self.start_boss()

        self._update_ground(dt, ground_scroll)
        self._update_enemies(dt)
        self._update_larios(dt)
        self._update_boss(dt)
        self._update_bullets(dt)
        self._resolve_collisions()
        self._finalize_larios_phase()
        self._update_fx(dt)
        if self.coop and self.bridge is not None and self.bridge.connected:
            self.bridge.send_state(self.export_bridge_state())

    def _update_player(self, dt: float) -> None:
        ix = (-1.0 if self.hold_l > 0.0 else 0.0) + (1.0 if self.hold_r > 0.0 else 0.0)
        iy = (-1.0 if self.hold_u > 0.0 else 0.0) + (1.0 if self.hold_d > 0.0 else 0.0)
        self.hold_l = max(0.0, self.hold_l - dt)
        self.hold_r = max(0.0, self.hold_r - dt)
        self.hold_u = max(0.0, self.hold_u - dt)
        self.hold_d = max(0.0, self.hold_d - dt)

        if ix != 0.0 and iy != 0.0:
            ix *= 0.7071
            iy *= 0.7071

        # Authentic Purser speed boost (1.25x horizontal, 1.5x vertical)
        spd_x = 29.0 * (1.25 if self.purser else 1.0)
        spd_y = 18.5 * (1.50 if self.purser else 1.0)
        self.pvx = ix * spd_x
        self.pvy = iy * spd_y
        self.px = max(2.0, min(self.pf_w - 3.0, self.px + self.pvx * dt))
        self.py = max(2.0, min(self.pf_h - 2.0, self.py + self.pvy * dt))
        # Bounded subtle lateral parallax shift
        self.parallax_x = max(-2.0, min(2.0, self.parallax_x - ix * 2.5 * dt))

    def _update_p2(self, dt: float) -> None:
        ix = (-1.0 if self.p2_hold_l > 0.0 else 0.0) + (1.0 if self.p2_hold_r > 0.0 else 0.0)
        iy = (-1.0 if self.p2_hold_u > 0.0 else 0.0) + (1.0 if self.p2_hold_d > 0.0 else 0.0)
        self.p2_hold_l = max(0.0, self.p2_hold_l - dt)
        self.p2_hold_r = max(0.0, self.p2_hold_r - dt)
        self.p2_hold_u = max(0.0, self.p2_hold_u - dt)
        self.p2_hold_d = max(0.0, self.p2_hold_d - dt)
        if ix != 0.0 and iy != 0.0:
            ix *= 0.7071
            iy *= 0.7071
        spd_x = 29.0 * (1.25 if self.p2_purser else 1.0)
        spd_y = 18.5 * (1.50 if self.p2_purser else 1.0)
        self.p2_vx = ix * spd_x
        self.p2_vy = iy * spd_y
        self.p2_x = max(2.0, min(self.pf_w - 3.0, self.p2_x + self.p2_vx * dt))
        self.p2_y = max(2.0, min(self.pf_h - 2.0, self.p2_y + self.p2_vy * dt))

    def _fire_enemy_bullet(self, x: float, y: float, speed: float = 13.0, dx_bias: float = 0.0) -> None:
        bullet_mult = self.diff_cfg["bullet_speed"] * (0.55 if "miku" in self.cheats else 1.0)
        spd = speed * bullet_mult
        aim_x, aim_y = self.px, self.py
        if self.coop and self.p2_lives > 0 and self.p2_respawn_timer <= 0.0:
            if self.lives <= 0 or self.respawn_timer > 0.0:
                aim_x, aim_y = self.p2_x, self.p2_y
            else:
                d1 = math.hypot(self.px - x, self.py - y)
                d2 = math.hypot(self.p2_x - x, self.p2_y - y)
                if d2 < d1:
                    aim_x, aim_y = self.p2_x, self.p2_y
        tx = aim_x - x + dx_bias
        ty = aim_y - y
        dist = max(0.1, math.hypot(tx, ty))
        self.bullets.append(Bullet(x, y, (tx / dist) * spd, (ty / dist) * spd, friendly=False))

    def _update_ground(self, dt: float, scroll_spd: float) -> None:
        alive_ground: List[GroundTarget] = []
        for g in self.ground:
            g.y += scroll_spd * dt
            if g.destroyed:
                g.crater_age += dt
            elif g.kind == "turret" and 1.0 < g.y < self.pf_h - 4.0:
                g.fire_cd -= dt
                if g.fire_cd <= 0.0:
                    self._fire_enemy_bullet(g.x, g.y, speed=11.0)
                    g.fire_cd = 2.0 / self.diff_cfg["fire_rate"]
            if g.y < self.pf_h + 2.0:
                alive_ground.append(g)
            elif not g.destroyed:
                if g.kind == "gymdas" and g.cluster_id:
                    self.gymdas_escaped_clusters.add(g.cluster_id)
                elif g.kind == "zmuda":
                    self.zmuda_streak = 0
                    self.zmuda_last_col = -1
        self.ground = alive_ground

    def _update_enemies(self, dt: float) -> None:
        for e in self.enemies:
            if not e.alive:
                continue
            e.age += dt
            if e.kind == "galli":
                e.y += e.vy * dt
                e.x = max(2.0, min(self.pf_w - 3.0, e.phase + math.sin(e.age * 3.8) * 7.0))
            elif e.kind == "lope":
                e.y += e.vy * dt
                pull = max(-10.0, min(10.0, (self.px - e.x) * 1.4))
                e.x = max(2.0, min(self.pf_w - 3.0, e.x + (pull + math.sin(e.age * 4.5 + e.phase) * 5.0) * dt))
            elif e.kind == "riva":
                e.y += e.vy * dt
                if e.y > self.pf_h * 0.45:
                    e.vx = 10.0 if e.x < self.pf_w * 0.5 else -10.0
                e.x += e.vx * dt
            elif e.kind == "titta":
                e.x += e.vx * dt
                e.y += e.vy * dt
                if e.x < 3.0 or e.x > self.pf_w - 4.0:
                    e.vx = -e.vx
                    e.x = max(3.0, min(self.pf_w - 4.0, e.x))
            elif e.kind == "obsess":
                e.y += e.vy * dt
                dx = self.px - e.x
                e.x += max(-8.0, min(8.0, dx * 1.6)) * dt
            elif e.kind == "splitta":
                e.y += e.vy * dt
                if not e.split_done and e.y > self.pf_h * 0.35:
                    e.split_done = True
                    e.vx = e.phase * 11.0
                e.x += e.vx * dt
            elif e.kind == "guiler":
                e.x += e.vx * dt
                e.y += e.vy * dt
                if e.x < 4.0 or e.x > self.pf_w - 5.0:
                    e.vx = -e.vx
            elif e.kind == "purser":
                e.y += e.vy * dt
                e.x += math.sin(e.age * 2.4) * 5.0 * dt
                e.x = max(4.0, min(self.pf_w - 5.0, e.x))
            else:
                e.x += e.vx * dt
                e.y += e.vy * dt

            # Enemy shooting
            if e.kind not in ("purser", "lava", "meteor") and 0.5 < e.y < self.pf_h - 4.5:
                e.fire_cd -= dt
                if e.fire_cd <= 0.0:
                    if e.kind == "guiler":
                        for bias in (-6.0, 0.0, 6.0):
                            self._fire_enemy_bullet(e.x, e.y + 0.5, speed=11.5, dx_bias=bias)
                        e.fire_cd = 1.6 / self.diff_cfg["fire_rate"]
                    else:
                        self._fire_enemy_bullet(e.x, e.y + 0.5, speed=12.0)
                        e.fire_cd = 1.9 / self.diff_cfg["fire_rate"]

            if e.y > self.pf_h + 3.0 or e.x < -8.0 or e.x > self.pf_w + 8.0:
                e.alive = False

        self.enemies = [e for e in self.enemies if e.alive]

    def _update_larios(self, dt: float) -> None:
        L = self.larios
        if not L.active:
            return
        L.timer += dt
        if L.phase == "approach":
            L.y += 7.0 * dt
            if L.y >= 5.0:
                L.y = 5.0
                L.phase = "cross"
                L.timer = 0.0
        elif L.phase in ("cross", "diag"):
            stage_num = 1 if L.phase == "cross" else 2
            all_docked = True
            for p in L.parts:
                if p.stage > stage_num:
                    continue
                if p.docked:
                    p.x = L.x + p.dx
                    p.y = L.y + p.dy
                    continue
                tx = L.x + p.dx
                ty = L.y + p.dy
                dx = tx - p.x
                dy = ty - p.y
                dist = math.hypot(dx, dy)
                step = 20.0 * dt
                if dist <= step:
                    p.x, p.y, p.docked = tx, ty, True
                else:
                    p.x += (dx / dist) * step
                    p.y += (dy / dist) * step
                    all_docked = False
            if all_docked:
                if L.phase == "cross":
                    L.phase = "diag"
                    L.timer = 0.0
                else:
                    L.phase = "flash"
                    L.flash_timer = 2.0
                    L.timer = 0.0
                    self._set_callout("LARIOS FLASH 50K!", 2.0)
        elif L.phase == "flash":
            L.flash_timer -= dt
            for p in L.parts:
                p.x = L.x + p.dx
                p.y = L.y + p.dy
        elif L.phase == "attack":
            L.x = self.pf_w * 0.5 + math.sin(L.timer * 1.8) * 14.0
            for p in L.parts:
                p.x = L.x + p.dx
                p.y = L.y + p.dy
            L.fire_cd -= dt
            if L.fire_cd <= 0.0:
                for bias in (-8.0, 0.0, 8.0):
                    self._fire_enemy_bullet(L.x, L.y + 1.0, speed=12.5, dx_bias=bias)
                L.fire_cd = 1.0 / self.diff_cfg["fire_rate"]
            if L.timer >= 8.5:
                L.phase = "retreat"
        elif L.phase == "retreat":
            L.y -= 10.0 * dt
            for p in L.parts:
                p.x = L.x + p.dx
                p.y = L.y + p.dy
            if L.y < -4.0:
                self.larios = LariosState()

    def _finalize_larios_phase(self) -> None:
        L = self.larios
        if L.active and L.phase == "flash" and L.flash_timer <= 0.0:
            L.phase = "attack"
            L.timer = 0.0

    def _update_boss(self, dt: float) -> None:
        B = self.boss
        if not B.active:
            return
        B.timer += dt
        if B.phase == "approach":
            B.y += 6.5 * dt
            if B.y >= 4.0:
                B.y = 4.0
                B.phase = "battle"
                B.timer = 0.0
            return

        # Sweeping figure-8 / arc movement
        B.x += B.vx * dt
        if B.x < 8.0:
            B.x = 8.0
            B.vx = abs(B.vx)
        elif B.x > self.pf_w - 9.0:
            B.x = self.pf_w - 9.0
            B.vx = -abs(B.vx)
        B.y = 4.0 + math.sin(B.timer * 2.2) * 1.6

        # Boss core fire
        B.fire_cd -= dt
        if B.fire_cd <= 0.0:
            for bias in (-5.0, 0.0, 5.0):
                self._fire_enemy_bullet(B.x, B.y + 1.0, speed=12.0, dx_bias=bias)
            B.fire_cd = max(0.55, (1.25 - 0.04 * min(10, self.area_idx)) / self.diff_cfg["fire_rate"])

        # Twin Guard Turrets
        gx_l, gx_r, gy = 9.0, self.pf_w - 10.0, 6.0
        if B.guard_l_hp > 0:
            B.guard_l_cd -= dt
            if B.guard_l_cd <= 0.0:
                self._fire_enemy_bullet(gx_l, gy, speed=11.0)
                B.guard_l_cd = max(0.65, (1.5 - 0.08 * min(8, self.area_idx)) / self.diff_cfg["fire_rate"])
        if B.guard_r_hp > 0:
            B.guard_r_cd -= dt
            if B.guard_r_cd <= 0.0:
                self._fire_enemy_bullet(gx_r, gy, speed=11.0)
                B.guard_r_cd = max(0.65, (1.5 - 0.08 * min(8, self.area_idx)) / self.diff_cfg["fire_rate"])

    def _update_bullets(self, dt: float) -> None:
        for b in self.bullets:
            if not b.alive:
                continue
            b.x += b.vx * dt
            b.y += b.vy * dt
            if b.y < -1.5 or b.y > self.pf_h + 1.5 or b.x < -2.0 or b.x > self.pf_w + 2.0:
                b.alive = False
        self.bullets = [b for b in self.bullets if b.alive]

    def _spawn_explosion(self, x: float, y: float, big: bool = False) -> None:
        cnt = 10 if big else 5
        chars = ("*", "+", "·", "×")
        for i in range(cnt):
            ang = (math.tau * i) / cnt + self.rng.uniform(-0.25, 0.25)
            spd = self.rng.uniform(4.0, 12.0 if big else 8.0)
            self.particles.append(Particle(
                x=x, y=y, vx=math.cos(ang) * spd, vy=math.sin(ang) * spd * 0.65,
                ch=chars[i % len(chars)], color=C_EXPLODE, ttl=0.35 if big else 0.22,
            ))

    def _update_fx(self, dt: float) -> None:
        for p in self.particles:
            p.x += p.vx * dt
            p.y += p.vy * dt
            p.ttl -= dt
        self.particles = [p for p in self.particles if p.ttl > 0.0]

        for pop in self.popups:
            pop.y -= 2.0 * dt
            pop.ttl -= dt
        self.popups = [pop for pop in self.popups if pop.ttl > 0.0]

    # -- Collisions & Authentic Scoring Rules ------------------------------

    def _dock_purser(self, x: float, y: float) -> None:
        self.purser = True
        self.pursers_docked += 1
        self.add_score(1000, x, y, label="PURSER +1000", color=C_PURSER)
        self._set_callout("TWIN LASER ONLINE!", 2.5)
        self._spawn_explosion(x, y, big=False)

    def _hit_ground(self, g: GroundTarget) -> None:
        if g.destroyed:
            return
        # Hidden targets (Cleopatra / Hidden H) require reveal hits first
        if not g.revealed:
            g.reveal_hits -= 1
            if g.reveal_hits <= 0:
                g.revealed = True
                if g.kind == "cleopatra":
                    self._set_callout("CLEOPATRA FOUND!", 2.2)
                    self._add_popup(g.x, g.y - 0.5, "CLEOPATRA!", C_PURSER, 1.5)
                elif g.kind == "hidden_h":
                    self._add_popup(g.x, g.y - 0.5, "H!", C_PURSER, 0.9)
            return

        # Separate 4-hit counters for Zmuda arrows and Magikka
        if g.kind == "zmuda":
            self.zmuda_hits += 1
            if self.zmuda_hits < 4:
                self.particles.append(Particle(g.x, g.y - 0.8, 0.0, -2.5, "·", C_ENEMY_C, 0.15))
                return
            self.zmuda_hits = 0
        elif g.kind == "magikka":
            self.magikka_hits += 1
            if self.magikka_hits < 4:
                self.particles.append(Particle(g.x, g.y - 0.8, 0.0, -2.5, "·", C_PURSER, 0.15))
                return
            self.magikka_hits = 0

        g.hp -= 1
        if g.hp > 0:
            if g.kind == "cleopatra":
                # Spark beside Cleopatra so its center glyph stays visible
                side = -2.0 if (g.hp % 2 == 0) else 2.0
                self.particles.append(Particle(g.x + side, g.y, side * 1.5, -1.5, "+", C_PURSER, 0.14))
            else:
                self.particles.append(Particle(g.x, g.y - 0.7, 0.0, -2.0, "+", C_PURSER, 0.15))
            return

        g.destroyed = True
        self.ground_destroyed += 1
        self._spawn_explosion(g.x, g.y, big=(g.kind in ("cleopatra", "magikka", "kera")))

        if g.kind == "bera":
            self.add_score(100, g.x, g.y)
        elif g.kind == "kera":
            self.add_score(300, g.x, g.y)
        elif g.kind == "turret":
            self.add_score(400, g.x, g.y)
        elif g.kind == "bonus_b":
            self.area_bonus_b += 1
            self.add_score(500, g.x, g.y, label="B +500")
        elif g.kind == "hidden_h":
            self.add_score(2000, g.x, g.y, label="H +2000!")
        elif g.kind == "gymdas":
            self.add_score(300, g.x, g.y)
            if (
                g.cluster_id
                and g.cluster_id not in self.gymdas_escaped_clusters
                and all(other.destroyed for other in self.ground if other.cluster_id == g.cluster_id)
            ):
                self.gymdas_bonuses += 1
                self.add_score(2000, g.x, g.y - 1.0, label="GYMDAS +2000!", color=C_PURSER)
                self._set_callout("GYMDAS +2,000!", 2.0)
        elif g.kind == "zmuda":
            self.add_score(1000, g.x, g.y, label="ZMUDA +1000", color=C_ENEMY_C)
            if g.col_bucket == self.zmuda_last_col:
                self.zmuda_streak += 1
            else:
                self.zmuda_last_col = g.col_bucket
                self.zmuda_streak = 1
            if self.zmuda_streak >= 16:
                self.zmuda_streak = 0
                self.zmuda_bonuses += 1
                self.add_score(80_000, g.x, g.y - 1.0, label="ZMUDA 80,000!", color=C_PURSER)
                self._set_callout("ZMUDA +80,000!", 3.0)
            elif self.zmuda_streak == 4:
                self.zmuda_bonuses += 1
                self.add_score(10_000, g.x, g.y - 1.0, label="ZMUDA x4 +10K!", color=C_PURSER)
        elif g.kind == "magikka":
            self.magikka_bonuses += 1
            self.add_score(5000, g.x, g.y, label="MAGIKKA +5000!", color=C_PURSER)
            if self.lives < 9:
                self.lives += 1
            self._set_callout("MAGIKKA LUCKY 1UP!", 2.5)
        elif g.kind == "cleopatra":
            self.cleo_bonuses += 1
            self.add_score(1_000_000, g.x, g.y, label="CLEOPATRA 1M!", color=C_PURSER)
            self._set_callout("CLEOPATRA +1M!", 3.5)

    def _hit_enemy(self, e: Enemy) -> None:
        if e.kind == "purser":
            # Shooting the sealed Calderon carrier releases the friendly Purser;
            # docking requires actually flying into the released Purser!
            if not e.primed:
                e.primed = True
                e.vy = 6.2
                self._add_popup(e.x, e.y - 0.5, "PURSER FREE!", C_PURSER, 1.1)
                self._set_callout("DOCK WITH PURSER!", 2.0)
            return

        e.hp -= 1
        if e.hp > 0:
            self.particles.append(Particle(e.x, e.y, 0.0, -2.0, "+", C_LASER, 0.12))
            return

        e.alive = False
        self.enemies_killed += 1
        self.area_kills += 1
        self.add_score(e.score, e.x, e.y)
        self._spawn_explosion(e.x, e.y, big=(e.max_hp >= 2))

        # Authentic Obsess split: 4 lava fragments at horizontal velocities -2, -1, +1, +2
        if e.kind == "obsess":
            for mult in (-2.0, -1.0, 1.0, 2.0):
                self.enemies.append(Enemy(
                    kind="lava", x=e.x, y=e.y,
                    vx=mult * 5.0, vy=7.5, hp=1, max_hp=1,
                    fire_cd=99.0, score=150, radius_x=0.8, radius_y=0.7,
                ))

    def _hit_larios_core(self) -> None:
        L = self.larios
        # Pre-flash assembly is shielded so autofire doesn't cheaply melt Larios for 3000
        if L.phase in ("approach", "cross", "diag"):
            side = -2.2 if (int(self.time * 20) % 2 == 0) else 2.2
            self.particles.append(Particle(L.x + side, L.y + 0.5, side * 1.8, 2.5, "·", C_DIM, 0.12))
            return
        L.hp -= 1
        if L.hp > 0:
            side = -2.2 if (L.hp % 2 == 0) else 2.2
            self.particles.append(Particle(L.x + side, L.y + 0.4, side * 2.0, 2.2, "+", C_PURSER, 0.14))
            return
        self._spawn_explosion(L.x, L.y, big=True)
        if L.phase == "flash":
            L.bonus_awarded = True
            self.larios_bonuses += 1
            self.add_score(50_000, L.x, L.y, label="LARIOS +50,000!", color=C_PURSER)
            self._set_callout("LARIOS +50,000!", 3.2)
        else:
            self.add_score(3000, L.x, L.y, label="LARIOS +3000", color=C_PURSER)
            self._set_callout("LARIOS DESTROYED!", 2.0)
        self.larios = LariosState()

    def _hit_boss_core(self) -> None:
        B = self.boss
        B.hp -= 1
        if B.hp > 0:
            # Offset hit spark beside boss sprite so center glyph stays crisp
            side = -2.2 if (B.hp % 2 == 0) else 2.2
            self.particles.append(Particle(B.x + side, B.y + 0.4, side * 2.0, 2.2, "+", C_PURSER, 0.14))
            return
        self._spawn_explosion(B.x, B.y, big=True)
        self.boss = AreaBoss()
        self._advance_area(award_bonus=True)

    def _damage_player(self) -> None:
        if self.respawn_timer > 0.0 or self.invuln_timer > 0.0:
            return
        if "dev" in self.cheats or "slime" in self.cheats:
            self.invuln_timer = 0.6
            self._add_popup(self.px, self.py - 1.0, "SHIELD!", C_SHIP, 0.7)
            return
        if self.shield_charge > 0:
            self.shield_charge -= 1
            self.invuln_timer = 1.6
            self._add_popup(self.px, self.py - 1.0, "SHIELD ABSORB!", C_SHIP, 1.0)
            return

        self._spawn_explosion(self.px, self.py, big=True)
        self.purser = False  # Lost on death until next Purser!
        self.lives -= 1
        if not self.coop or self.p2_lives <= 0:
            self.bullets = [b for b in self.bullets if b.friendly]
        if self.lives <= 0:
            self.lives = 0
            if not self.coop or self.p2_lives <= 0:
                self.game_over = True
                self.state = "gameover"
                self._set_callout("GAME OVER", 99.0)
            else:
                self._set_callout("P1 DOWN! C:REVIVE", 2.6)
        else:
            self.respawn_timer = 1.4
            self._set_callout("FINAL STAR LOST!", 1.8)

    def _dock_p2_purser(self, x: float, y: float) -> None:
        self.p2_purser = True
        self.pursers_docked += 1
        self.add_score(1000, x, y, label="P2 PURSER +1000", color=C_PURSER)
        self._set_callout("P2 TWIN LASER!", 2.5)
        self._spawn_explosion(x, y, big=False)

    def _damage_p2(self) -> None:
        if not self.coop or self.p2_lives <= 0 or self.p2_respawn_timer > 0.0 or self.p2_invuln_timer > 0.0:
            return
        if "dev" in self.cheats or "slime" in self.cheats:
            self.p2_invuln_timer = 0.6
            self._add_popup(self.p2_x, self.p2_y - 1.0, "SHIELD!", C_ENEMY_B, 0.7)
            return
        self._spawn_explosion(self.p2_x, self.p2_y, big=True)
        self.p2_purser = False
        self.p2_lives -= 1
        if self.p2_lives <= 0:
            self.p2_lives = 0
            if self.lives <= 0:
                self.game_over = True
                self.state = "gameover"
                self._set_callout("GAME OVER", 99.0)
            else:
                self._set_callout("P2 DOWN! C:REVIVE", 2.6)
        else:
            self.p2_respawn_timer = 1.4
            self._set_callout("WINGMAN LOST!", 1.8)

    def _resolve_collisions(self) -> None:
        # 1. Friendly bullets vs Air Enemies, Larios, Area Boss, Ground Targets
        for b in self.bullets:
            if not b.friendly or not b.alive:
                continue
            hit_air = False
            for e in self.enemies:
                if not e.alive or (e.kind == "purser" and e.primed):
                    continue
                if abs(b.x - e.x) <= e.radius_x + 0.5 and abs(b.y - e.y) <= e.radius_y + 0.6:
                    b.alive = False
                    self._hit_enemy(e)
                    hit_air = True
                    break
            if hit_air:
                continue

            if self.larios.active and abs(b.x - self.larios.x) <= 2.2 and abs(b.y - self.larios.y) <= 1.3:
                b.alive = False
                self._hit_larios_core()
                continue

            if self.boss.active and self.boss.phase == "battle":
                if abs(b.x - self.boss.x) <= 2.4 and abs(b.y - self.boss.y) <= 1.4:
                    b.alive = False
                    self._hit_boss_core()
                    continue
                if self.boss.guard_l_hp > 0 and abs(b.x - 9.0) <= 1.6 and abs(b.y - 6.0) <= 1.1:
                    b.alive = False
                    self.boss.guard_l_hp -= 1
                    if self.boss.guard_l_hp <= 0:
                        self.add_score(1000, 9.0, 6.0, label="+1000")
                        self._spawn_explosion(9.0, 6.0, big=True)
                    continue
                if self.boss.guard_r_hp > 0 and abs(b.x - (self.pf_w - 10.0)) <= 1.6 and abs(b.y - 6.0) <= 1.1:
                    b.alive = False
                    self.boss.guard_r_hp -= 1
                    if self.boss.guard_r_hp <= 0:
                        self.add_score(1000, self.pf_w - 10.0, 6.0, label="+1000")
                        self._spawn_explosion(self.pf_w - 10.0, 6.0, big=True)
                    continue

            for g in self.ground:
                if g.destroyed:
                    continue
                if abs(b.x - g.x) <= 1.4 and abs(b.y - g.y) <= 1.0:
                    b.alive = False
                    self._hit_ground(g)
                    break

        if self.game_over:
            return

        # 2. Player 1 vs Released Purser (dock!) & Calderon / Air Enemies (crash!)
        if self.lives > 0 and self.respawn_timer <= 0.0:
            for e in self.enemies:
                if not e.alive:
                    continue
                if abs(self.px - e.x) <= e.radius_x + 0.9 and abs(self.py - e.y) <= e.radius_y + 0.6:
                    if e.kind == "purser" and e.primed:
                        e.alive = False
                        self._dock_purser(e.x, e.y)
                    else:
                        e.alive = False
                        self._spawn_explosion(e.x, e.y, big=False)
                        self._damage_player()
                        break

        # 2b. Player 2 (Co-op Wingman) vs Released Purser & Enemies
        if self.coop and self.p2_lives > 0 and self.p2_respawn_timer <= 0.0:
            for e in self.enemies:
                if not e.alive:
                    continue
                if abs(self.p2_x - e.x) <= e.radius_x + 0.9 and abs(self.p2_y - e.y) <= e.radius_y + 0.6:
                    if e.kind == "purser" and e.primed:
                        e.alive = False
                        self._dock_p2_purser(e.x, e.y)
                    else:
                        e.alive = False
                        self._spawn_explosion(e.x, e.y, big=False)
                        self._damage_p2()
                        break

        # 3. Enemy bullets vs Player 1 & Player 2
        for b in self.bullets:
            if b.friendly or not b.alive:
                continue
            if self.lives > 0 and self.respawn_timer <= 0.0:
                if abs(b.x - self.px) <= 1.05 and abs(b.y - self.py) <= 0.75:
                    b.alive = False
                    self._damage_player()
                    continue
            if self.coop and self.p2_lives > 0 and self.p2_respawn_timer <= 0.0:
                if abs(b.x - self.p2_x) <= 1.05 and abs(b.y - self.p2_y) <= 0.75:
                    b.alive = False
                    self._damage_p2()
                    continue


# --------------------------------------------------------------------------
# Virtual Canvas & Renderer (also used for deterministic self-tests & PNGs)
# --------------------------------------------------------------------------

class Canvas:
    def __init__(self, rows: int, cols: int) -> None:
        self.rows = max(1, rows)
        self.cols = max(1, cols)
        self.chars: List[List[str]] = [[" "] * self.cols for _ in range(self.rows)]
        self.colors: List[List[int]] = [[C_DEFAULT] * self.cols for _ in range(self.rows)]
        self.bolds: List[List[bool]] = [[False] * self.cols for _ in range(self.rows)]

    def put(self, r: int, c: int, text: str, color: int = C_DEFAULT, bold: bool = False) -> None:
        if r < 0 or r >= self.rows:
            return
        for i, ch in enumerate(text):
            cc = c + i
            if 0 <= cc < self.cols:
                self.chars[r][cc] = ch
                self.colors[r][cc] = color
                self.bolds[r][cc] = bold

    def put_center(self, r: int, x0: int, width: int, text: str, color: int = C_DEFAULT, bold: bool = False) -> None:
        if len(text) > width:
            text = text[:width]
        c = x0 + max(0, (width - len(text)) // 2)
        self.put(r, c, text, color, bold)

    def box(self, r0: int, c0: int, h: int, w: int, color: int = C_DIM, ascii_only: bool = False,
            title: str = "") -> None:
        if h < 2 or w < 2:
            return
        tl, tr, bl, br, hz, vt = ("+", "+", "+", "+", "-", "|") if ascii_only else ("╔", "╗", "╚", "╝", "═", "║")
        self.put(r0, c0, tl + hz * (w - 2) + tr, color, False)
        for rr in range(r0 + 1, r0 + h - 1):
            self.put(rr, c0, vt, color, False)
            self.put(rr, c0 + w - 1, vt, color, False)
        self.put(r0 + h - 1, c0, bl + hz * (w - 2) + br, color, False)
        if title and w > 4:
            t = f" {title[:w - 4]} "
            self.put(r0, c0 + (w - len(t)) // 2, t, C_HUD, True)


class Renderer:
    def __init__(self, ascii_only: bool = False, no_color: bool = False, crt: bool = False) -> None:
        self.ascii_only = ascii_only
        self.no_color = no_color
        self.crt = crt
        self._pairs_ready = False
        self._last_size: Tuple[int, int] = (0, 0)

    def init_curses_colors(self) -> None:
        if self.no_color and not self.crt:
            return
        try:
            curses.start_color()
            curses.use_default_colors()
            if self.crt:
                curses.init_pair(C_CRT, curses.COLOR_GREEN, -1)
                curses.init_pair(C_CRT_DIM, curses.COLOR_GREEN, -1)
                for idx in range(1, 11):
                    curses.init_pair(idx, curses.COLOR_GREEN, -1)
            else:
                curses.init_pair(C_SHIP, curses.COLOR_CYAN, -1)
                curses.init_pair(C_PURSER, curses.COLOR_YELLOW, -1)
                curses.init_pair(C_LASER, curses.COLOR_WHITE, -1)
                curses.init_pair(C_ENEMY_A, curses.COLOR_RED, -1)
                curses.init_pair(C_ENEMY_B, curses.COLOR_MAGENTA, -1)
                curses.init_pair(C_ENEMY_C, curses.COLOR_GREEN, -1)
                curses.init_pair(C_GROUND, curses.COLOR_BLUE, -1)
                curses.init_pair(C_EXPLODE, curses.COLOR_YELLOW, -1)
                curses.init_pair(C_HUD, curses.COLOR_CYAN, -1)
                curses.init_pair(C_DIM, curses.COLOR_WHITE, -1)
            self._pairs_ready = True
        except curses.error:
            self._pairs_ready = False

    def _attr(self, color: int, bold: bool) -> int:
        if self.crt:
            if not self._pairs_ready:
                return curses.A_BOLD if bold else curses.A_DIM
            pair = C_CRT if color != C_DIM else C_CRT_DIM
            return curses.color_pair(pair) | (curses.A_BOLD if bold else (curses.A_DIM if color in (C_DIM, C_GROUND) else 0))
        if self.no_color or not self._pairs_ready:
            if color == C_DIM:
                return curses.A_DIM
            return curses.A_BOLD if bold else 0
        attr = curses.color_pair(color) if color > 0 else 0
        if bold:
            attr |= curses.A_BOLD
        elif color == C_DIM:
            attr |= curses.A_DIM
        return attr

    def flush(self, scr, canvas: Canvas, force_redraw: bool = False) -> None:
        max_y, max_x = scr.getmaxyx()
        if force_redraw or (max_y, max_x) != self._last_size:
            self._last_size = (max_y, max_x)
            try:
                scr.erase()
                scr.clearok(True)
                scr.redrawwin()
            except curses.error:
                pass
        rows = min(max_y, canvas.rows)
        cols = min(max_x, canvas.cols)
        for r in range(rows):
            row_chars = canvas.chars[r]
            row_cols = canvas.colors[r]
            row_bold = canvas.bolds[r]
            # Never write to the bottom-right corner cell (max_y - 1, max_x - 1) in curses
            limit = cols - 1 if (r == max_y - 1 and cols >= max_x) else cols
            c = 0
            while c < limit:
                col_c = row_cols[c]
                bld_c = row_bold[c]
                c_end = c + 1
                while c_end < limit and row_cols[c_end] == col_c and row_bold[c_end] == bld_c:
                    c_end += 1
                seg = "".join(row_chars[c:c_end])
                try:
                    scr.addstr(r, c, seg, self._attr(col_c, bld_c))
                except curses.error:
                    pass
                c = c_end
        try:
            scr.refresh()
        except curses.error:
            pass


def draw_too_small(cv: Canvas, ascii_only: bool = False) -> None:
    r, c = cv.rows, cv.cols
    if r == 1 and c == 1:
        cv.put(0, 0, "!", C_ENEMY_A, True)
        return
    msg1 = "TERM TOO SMALL"
    msg2 = f"NEED {MIN_COLS}x{MIN_ROWS}"
    msg3 = f"GOT {c}x{r}"
    if r >= 5 and c >= 20:
        mid = r // 2
        cv.put_center(mid - 1, 0, c, msg1, C_ENEMY_A, True)
        cv.put_center(mid, 0, c, msg2, C_PURSER, True)
        cv.put_center(mid + 1, 0, c, msg3, C_HUD, False)
    elif r >= 2:
        cv.put(0, 0, f"MIN {MIN_COLS}x{MIN_ROWS}"[:c], C_ENEMY_A, True)
        cv.put(1, 0, f"GOT {c}x{r}"[:c], C_HUD, False)
    else:
        cv.put(0, 0, f"MIN {MIN_COLS}x{MIN_ROWS}"[:c], C_ENEMY_A, True)


def draw_title(cv: Canvas, rend: Renderer, top_score: int, diff_idx: int, anim_t: float) -> None:
    rows, cols = cv.rows, cv.cols
    if rows < MIN_ROWS or cols < MIN_COLS:
        draw_too_small(cv, rend.ascii_only)
        return

    w = min(cols, 80)
    h = min(rows, 24)
    ox = (cols - w) // 2
    oy = (rows - h) // 2

    # Background starfield on title
    star_ch = "." if rend.ascii_only else "·"
    for i in range(28):
        sx = ox + 2 + ((i * 19 + int(anim_t * (4 if i % 2 == 0 else 7))) % max(1, w - 4))
        sy = oy + 1 + ((i * 7) % max(1, h - 3))
        cv.put(sy, sx, star_ch, C_DIM, False)

    cv.box(oy, ox, h - 1, w, C_HUD, rend.ascii_only)

    logo = LOGO_ASCII if rend.ascii_only else LOGO_UNI
    ly = oy + 2
    for i, line in enumerate(logo):
        cv.put_center(ly + i, ox + 1, w - 2, line, C_PURSER if i == 0 else C_SHIP, True)

    cv.put_center(ly + 4, ox + 1, w - 2, "INSPIRED BY TEHKAN 1984", C_HUD, True)
    cv.put_center(ly + 5, ox + 1, w - 2, "PRODUCED BY GROK   ·   PRESENTED BY ODGERZ" if not rend.ascii_only
                  else "PRODUCED BY GROK  -  PRESENTED BY ODGERZ", C_DIM, False)

    ship_art = r"  /▲\   ◄═ FINAL STAR ═►   ◄P►" if not rend.ascii_only else r"  /^\   <= FINAL STAR =>   <P>"
    cv.put_center(ly + 7, ox + 1, w - 2, ship_art, C_SHIP, True)

    cv.put_center(ly + 9, ox + 1, w - 2, f"TOP SCORE: {top_score:08d}", C_PURSER, True)

    diffs = ("EASY", "NORMAL", "HARD")
    parts = [f"[{d}]" if i == diff_idx else f" {d} " for i, d in enumerate(diffs)]
    cv.put_center(ly + 11, ox + 1, w - 2, "DIFFICULTY: " + "  ".join(parts), C_LASER, True)

    highlights = "25 GREEK AREAS · PURSER TWIN LASER · LARIOS 50K · CLEOPATRA 1M"
    if rend.ascii_only:
        highlights = highlights.replace("·", "-")
    cv.put_center(ly + 13, ox + 1, w - 2, highlights, C_ENEMY_C, False)

    blink = (int(anim_t * 2.5) % 2) == 0
    prompt = "PRESS ENTER OR SPACE TO LAUNCH"
    cv.put_center(ly + 15, ox + 1, w - 2, prompt, C_PURSER if blink else C_HUD, True)

    bar = "ENTER: PLAY | ARROWS: DIFFICULTY | D: AI DEMO | Q/ESC: QUIT"
    cv.put_center(oy + h - 1, ox, w, bar, C_DIM, False)


def draw_game(cv: Canvas, rend: Renderer, game: StarForceGame) -> None:
    rows, cols = cv.rows, cv.cols
    if rows < MIN_ROWS or cols < MIN_COLS:
        draw_too_small(cv, rend.ascii_only)
        return

    # Fit cleanly at 80x24 (exact) and scale down cleanly down to 64x20 or center above 80x24
    hud_w = HUD_W
    pf_w = min(game.pf_w, cols - hud_w - 3)
    pf_h = min(game.pf_h, rows - 3)
    total_w = (pf_w + 2) + 1 + hud_w
    total_h = (pf_h + 2) + 1
    ox = max(0, (cols - total_w) // 2)
    oy = max(0, (rows - total_h) // 2)

    pf_x0 = ox + 1
    pf_y0 = oy + 1
    sx = pf_w / float(game.pf_w)
    sy = pf_h / float(game.pf_h)

    def to_screen(wx: float, wy: float) -> Tuple[int, int]:
        return pf_x0 + int(wx * sx), pf_y0 + int(wy * sy)

    # Playfield border
    area_title = f"AREA {game.area_idx + 1:02d} {game.area_symbol(rend.ascii_only)} {game.area_name()}"
    cv.box(oy, ox, pf_h + 2, pf_w + 2, C_HUD if not game.boss.active else C_ENEMY_A, rend.ascii_only, title=area_title)

    # 1. Starfield
    far_ch = "." if rend.ascii_only else "·"
    mid_ch = "," if rend.ascii_only else "∙"
    for st in game.stars:
        gx, gy = to_screen((st.x + game.parallax_x * (0.3 if st.layer == 0 else 0.6)) % game.pf_w, st.y)
        if pf_x0 <= gx < pf_x0 + pf_w and pf_y0 <= gy < pf_y0 + pf_h:
            cv.put(gy, gx, far_ch if st.layer == 0 else mid_ch, C_DIM, False)

    # 2. Ground terrain & targets
    for g in game.ground:
        gx, gy = to_screen(g.x, g.y)
        if not (pf_x0 <= gx < pf_x0 + pf_w and pf_y0 <= gy < pf_y0 + pf_h):
            continue
        if g.destroyed:
            ch = "x" if rend.ascii_only else "░"
            cv.put(gy, gx, ch, C_DIM, False)
            continue
        if not g.revealed:
            ch = "=" if rend.ascii_only else "▒"
            cv.put(gy, gx, ch, C_GROUND, False)
            continue
        if g.kind == "bera":
            cv.put(gy, gx, "#" if rend.ascii_only else "▪", C_GROUND, False)
        elif g.kind == "kera":
            cv.put(gy, max(pf_x0, gx - 1), "[#]" if rend.ascii_only else "▓█▓", C_GROUND, True)
        elif g.kind == "gymdas":
            cv.put(gy, gx, "G" if rend.ascii_only else "◈", C_HUD, True)
        elif g.kind == "bonus_b":
            cv.put(gy, gx, "B", C_PURSER, True)
        elif g.kind == "zmuda":
            cv.put(gy, gx, "^" if rend.ascii_only else "↑", C_ENEMY_C, True)
        elif g.kind == "magikka":
            cv.put(gy, gx, "?", C_PURSER, True)
        elif g.kind == "hidden_h":
            cv.put(gy, gx, "H", C_PURSER, True)
        elif g.kind == "cleopatra":
            cv.put(gy, max(pf_x0, gx - 1), "[C]" if rend.ascii_only else "◄♛►", C_PURSER, True)
        elif g.kind == "turret":
            cv.put(gy, gx, "T" if rend.ascii_only else "╬", C_ENEMY_A, True)

    # 3. Larios multi-part boss
    if game.larios.active:
        L = game.larios
        for p in L.parts:
            px_, py_ = to_screen(p.x, p.y)
            if pf_x0 <= px_ < pf_x0 + pf_w and pf_y0 <= py_ < pf_y0 + pf_h:
                cv.put(py_, px_, "o" if rend.ascii_only else "◆", C_ENEMY_B, p.docked)
        cx_, cy_ = to_screen(L.x, L.y)
        if pf_x0 <= cx_ < pf_x0 + pf_w and pf_y0 <= cy_ < pf_y0 + pf_h:
            if L.phase == "flash":
                flashing = (int(game.time * 16) % 2 == 0)
                if flashing:
                    core_s = "[*]" if rend.ascii_only else "◄★►"
                    cv.put(cy_, max(pf_x0, cx_ - 1), core_s, C_PURSER, True)
                else:
                    core_s = "[o]" if rend.ascii_only else "◄◎►"
                    cv.put(cy_, max(pf_x0, cx_ - 1), core_s, C_ENEMY_A, False)
            else:
                core_s = "[#]" if rend.ascii_only else "◄◉►"
                cv.put(cy_, max(pf_x0, cx_ - 1), core_s, C_ENEMY_A, True)

    # 4. Area Boss + Twin Guard Turrets
    if game.boss.active:
        B = game.boss
        if B.guard_l_hp > 0:
            gx, gy = to_screen(9.0, 6.0)
            cv.put(gy, max(pf_x0, gx - 1), "[T]" if rend.ascii_only else "╠╬╣", C_ENEMY_B, True)
        if B.guard_r_hp > 0:
            gx, gy = to_screen(game.pf_w - 10.0, 6.0)
            cv.put(gy, max(pf_x0, gx - 1), "[T]" if rend.ascii_only else "╠╬╣", C_ENEMY_B, True)
        bx, by = to_screen(B.x, B.y)
        if pf_y0 <= by < pf_y0 + pf_h:
            sym = game.area_symbol(rend.ascii_only)
            bs = f"<{sym}>" if rend.ascii_only else f"◄{sym}►"
            cv.put(by, max(pf_x0, min(pf_x0 + pf_w - 3, bx - 1)), bs, C_ENEMY_A, True)

    # 5. Air Enemies
    for e in game.enemies:
        if not e.alive:
            continue
        ex, ey = to_screen(e.x, e.y)
        if not (pf_y0 <= ey < pf_y0 + pf_h):
            continue
        spec = ENEMY_SPECS[e.kind]
        if e.kind == "purser" and not e.primed:
            glyph = "[P]" if rend.ascii_only else "◄⊞►"
            col = C_ENEMY_A
        else:
            glyph = str(spec["asc"] if rend.ascii_only else spec["uni"])
            col = int(spec["color"])
        gx = max(pf_x0, min(pf_x0 + pf_w - len(glyph), ex - len(glyph) // 2))
        if pf_x0 <= gx < pf_x0 + pf_w:
            cv.put(ey, gx, glyph, col, True)

    # 6. Bullets
    for b in game.bullets:
        if not b.alive:
            continue
        bx, by = to_screen(b.x, b.y)
        if pf_x0 <= bx < pf_x0 + pf_w and pf_y0 <= by < pf_y0 + pf_h:
            if b.friendly:
                if rend.ascii_only:
                    ch = '"' if b.twin else "|"
                else:
                    ch = "‖" if b.twin else "│"
                cv.put(by, bx, ch, C_PURSER if b.twin else C_LASER, True)
            else:
                ch = "*" if rend.ascii_only else "•"
                cv.put(by, bx, ch, C_EXPLODE, True)

    # 7. Player 1 (Final Star) & Player 2 (Co-op Wingman)
    if game.lives > 0 and game.respawn_timer <= 0.0 and not game.game_over:
        blink_hide = (game.invuln_timer > 0.0) and (int(game.time * 16) % 2 == 1)
        if not blink_hide:
            px_, py_ = to_screen(game.px, game.py)
            ship_s = "/^\\" if rend.ascii_only else "/▲\\"
            sx0 = max(pf_x0, min(pf_x0 + pf_w - 3, px_ - 1))
            cv.put(py_, sx0, ship_s, C_SHIP, True)
            if game.purser and py_ + 1 < pf_y0 + pf_h:
                wing_s = "<P>" if rend.ascii_only else "◄P►"
                cv.put(py_ + 1, sx0, wing_s, C_PURSER, True)

    if game.coop and game.p2_lives > 0 and game.p2_respawn_timer <= 0.0 and not game.game_over:
        p2_hide = (game.p2_invuln_timer > 0.0) and (int(game.time * 16) % 2 == 1)
        if not p2_hide:
            p2x_, p2y_ = to_screen(game.p2_x, game.p2_y)
            p2_s = "<^>" if rend.ascii_only else "/◆\\"
            p2x0 = max(pf_x0, min(pf_x0 + pf_w - 3, p2x_ - 1))
            cv.put(p2y_, p2x0, p2_s, C_ENEMY_B, True)
            if game.p2_purser and p2y_ + 1 < pf_y0 + pf_h:
                wing_s = "<P>" if rend.ascii_only else "◄P►"
                cv.put(p2y_ + 1, p2x0, wing_s, C_PURSER, True)

    # 8. Particles & Floating Popups
    for p in game.particles:
        px_, py_ = to_screen(p.x, p.y)
        if pf_x0 <= px_ < pf_x0 + pf_w and pf_y0 <= py_ < pf_y0 + pf_h:
            cv.put(py_, px_, p.ch if not rend.ascii_only else "*", p.color, True)

    used_pop_spans: List[Tuple[int, int, int]] = []
    for pop in game.popups:
        px_, py_ = to_screen(pop.x, pop.y)
        txt = pop.text[:pf_w]
        tx = max(pf_x0, min(pf_x0 + pf_w - len(txt), px_ - len(txt) // 2))
        tx_end = tx + len(txt)
        for _ in range(4):
            if not any(r == py_ and not (tx_end <= s0 or tx >= s1) for r, s0, s1 in used_pop_spans):
                break
            py_ = (py_ + 1) if py_ <= pf_y0 + 1 else (py_ - 1)
        if pf_y0 <= py_ < pf_y0 + pf_h:
            used_pop_spans.append((py_, tx, tx_end))
            cv.put(py_, tx, txt, pop.color, True)

    # 9. Center Banners (Area Transition / Pause / Game Over)
    if game.area_banner_timer > 0.0 and not game.paused and not game.game_over:
        cv.put_center(pf_y0 + 3, pf_x0, pf_w, f"  {game.area_banner_text}  ", C_PURSER, True)

    if game.paused:
        mid = pf_y0 + pf_h // 2
        cv.put_center(mid - 1, pf_x0, pf_w, "=== PAUSED ===", C_PURSER, True)
        cv.put_center(mid + 1, pf_x0, pf_w, "P/ESC: RESUME  Q: TITLE", C_HUD, False)
    elif game.game_over:
        mid = pf_y0 + pf_h // 2
        cv.put_center(mid - 1, pf_x0, pf_w, "=== GAME OVER ===", C_ENEMY_A, True)
        cv.put_center(mid + 1, pf_x0, pf_w, "R/ENTER: RETRY  Q: TITLE", C_PURSER, True)

    # 10. Right-hand HUD Sidebar (23 cols outer, 21 inner)
    hx = ox + pf_w + 3
    cv.box(oy, hx, pf_h + 2, hud_w, C_HUD, rend.ascii_only, title="STAR FORCE")
    hi = hx + 2
    hw = hud_w - 4

    cv.put(oy + 2, hi, "SCORE", C_DIM, False)
    cv.put(oy + 3, hi, f"{game.score:08d}", C_LASER, True)
    cv.put(oy + 5, hi, "TOP SCORE", C_DIM, False)
    cv.put(oy + 6, hi, f"{game.top_score:08d}", C_PURSER, True)

    cv.put(oy + 8, hi, f"AREA {game.area_idx + 1:02d} {game.area_symbol(rend.ascii_only)}", C_HUD, True)
    cv.put(oy + 9, hi, game.area_name()[:hw], C_LASER, False)

    life_ch = "^" if rend.ascii_only else "▲"
    if game.coop:
        p1_str = (life_ch * min(9, game.lives)) if game.lives > 0 else "-"
        p2_ch = "v" if rend.ascii_only else "◆"
        p2_str = (p2_ch * min(9, game.p2_lives)) if game.p2_lives > 0 else "-"
        cv.put(oy + 11, hi, f"P1: {p1_str}"[:hw], C_SHIP, True)
        cv.put(oy + 12, hi, f"P2: {p2_str}"[:hw], C_ENEMY_B, True)
        p2_mode = "BRIDGE" if (game.bridge is not None and game.bridge.connected) else ("AI" if game.p2_ai else "KEYS")
        cv.put(oy + 14, hi, f"CO-OP P2: {p2_mode}"[:hw], C_ENEMY_B, True)
        wpn = "TWIN" if game.purser else "SINGLE"
        cv.put(oy + 16, hi, f"P1 WPN: {wpn}"[:hw], C_PURSER if game.purser else C_SHIP, False)
        cv.put(oy + 17, hi, f"BONUS B:  {game.area_bonus_b:02d}"[:hw], C_PURSER, False)
    else:
        lives_str = (life_ch * min(7, game.lives)) if game.lives > 0 else "-"
        cv.put(oy + 11, hi, f"SHIPS: {lives_str}"[:hw], C_SHIP, True)

        wpn = "TWIN PURSER" if game.purser else "SINGLE LASER"
        cv.put(oy + 13, hi, "WEAPON", C_DIM, False)
        cv.put(oy + 14, hi, wpn[:hw], C_PURSER if game.purser else C_SHIP, True)

        af = "ON" if game.auto_fire else "OFF"
        cv.put(oy + 16, hi, f"AUTOFIRE: {af}"[:hw], C_ENEMY_C if game.auto_fire else C_DIM, False)
        cv.put(oy + 17, hi, f"BONUS B:  {game.area_bonus_b:02d}"[:hw], C_PURSER, False)

    if game.boss.active and oy + 19 < oy + pf_h + 1:
        bar_len = max(1, hw - 5)
        filled = int(round((game.boss.hp / float(max(1, game.boss.max_hp))) * bar_len))
        bch = "#" if rend.ascii_only else "█"
        cv.put(oy + 19, hi, f"BOSS {bch * filled}"[:hw], C_ENEMY_A, True)
    elif game.larios.active and oy + 19 < oy + pf_h + 1:
        st_lbl = "FLASH 50K!" if game.larios.phase == "flash" else "LARIOS!"
        cv.put(oy + 19, hi, st_lbl[:hw], C_PURSER, True)
    elif game.hud_callout and oy + 19 < oy + pf_h + 1:
        cv.put(oy + 19, hi, game.hud_callout[:hw], C_PURSER, True)
    elif game.demo and oy + 19 < oy + pf_h + 1:
        cv.put(oy + 19, hi, "AI ATTRACT DEMO"[:hw], C_ENEMY_C, True)

    # 11. Bottom Key Bar (crisp, uncluttered at 80x24 and adapts cleanly down to 64 cols)
    bar_y = oy + pf_h + 2
    if game.coop:
        keybar = "P1:WASD+Spc | P2:Arrows+. | B:P2-AI | C:Revive | P:Pause | Q:Quit"
    elif total_w >= 76:
        keybar = "MOVE: Arrows/WASD | FIRE: Space/Z | F: Auto | P/Esc: Pause | Q: Quit"
    else:
        keybar = "Arrows/WASD:Move | Space:Fire | F:Auto | P/Esc:Pause | Q:Quit"
    cv.put_center(bar_y, ox, total_w, keybar, C_DIM, False)


# --------------------------------------------------------------------------
# Bulletproof 50 ms Esc CSI/SS3 Arrow Decoder
# --------------------------------------------------------------------------

def _getch_wait(scr, timeout_s: float) -> int:
    deadline = time.monotonic() + timeout_s
    while True:
        k = scr.getch()
        if k != -1:
            return k
        if time.monotonic() >= deadline:
            return -1
        time.sleep(0.002)


_ARROW_FINAL: Dict[int, int] = {
    ord("A"): curses.KEY_UP,
    ord("B"): curses.KEY_DOWN,
    ord("C"): curses.KEY_RIGHT,
    ord("D"): curses.KEY_LEFT,
}


def decode_escape(scr, pending: List[int]) -> List[int]:
    """Decode CSI (ESC [ ...) and SS3 (ESC O ...) sequences without firing bare Esc."""
    if pending:
        nxt = pending.pop(0)
    else:
        nxt = _getch_wait(scr, ESC_SEQ_WAIT_S)
    if nxt == -1:
        return [27]
    if nxt == curses.KEY_RESIZE:
        return [curses.KEY_RESIZE]
    if nxt not in (ord("["), ord("O")):
        if nxt != 27:
            pending.insert(0, nxt)
        return []
    intro = nxt
    params: List[int] = []
    while True:
        if pending:
            b = pending.pop(0)
        else:
            b = _getch_wait(scr, ESC_SEQ_WAIT_S)
        if b == -1:
            return []
        if b == curses.KEY_RESIZE:
            continue
        if b == 27:
            pending.insert(0, b)
            return []
        if intro == ord("O"):
            return [_ARROW_FINAL[b]] if b in _ARROW_FINAL else []
        if 0x40 <= b <= 0x7E:
            if b in _ARROW_FINAL and all(chr(x) in "0123456789;" for x in params):
                return [_ARROW_FINAL[b]]
            return []
        params.append(b)
        if len(params) > 12:
            return []


def read_decoded_keys(scr) -> List[int]:
    raw: List[int] = []
    while True:
        k = scr.getch()
        if k == -1:
            break
        raw.append(k)
    out: List[int] = []
    pending = raw
    while pending:
        k = pending.pop(0)
        if k == 27:
            out.extend(decode_escape(scr, pending))
        else:
            out.append(k)
    return out


# --------------------------------------------------------------------------
# Interactive Curses Runner + Signal-Safe Persistence
# --------------------------------------------------------------------------

def parse_area_arg(val: str) -> int:
    s = str(val).strip().upper()
    if s.isdigit() or (s.startswith("-") and s[1:].isdigit()):
        n = int(s)
        if 1 <= n <= len(GREEK_AREAS):
            return n
        raise argparse.ArgumentTypeError(
            f"Area must be between 1 and {len(GREEK_AREAS)} (got '{val}')"
        )
    for i, (name, sym, _) in enumerate(GREEK_AREAS):
        if s in (name, sym):
            return i + 1
    raise argparse.ArgumentTypeError(f"Unknown area '{val}' (use 1-25 or ALPHA..OMEGA/INFINITY)")


def run_curses(scr, args: argparse.Namespace, exit_state: Optional[Dict[str, bool]] = None) -> None:
    cheats = active_cheats(args)
    persist_ok = can_persist_score(args)
    no_color = args.no_color or bool(os.environ.get("NO_COLOR"))
    ascii_only = args.ascii or (not _codeset_is_utf8())
    rend = Renderer(ascii_only=ascii_only, no_color=no_color, crt=args.crt)

    try:
        curses.curs_set(0)
    except curses.error:
        pass
    scr.nodelay(True)
    scr.keypad(True)
    rend.init_curses_colors()

    top_score = load_top_score()
    best_session_score = top_score
    stop_flag = {"stop": False, "hangup": False, "resized": False}

    def _on_signal(signum, _frame) -> None:
        stop_flag["stop"] = True
        if signum == getattr(signal, "SIGHUP", -1):
            stop_flag["hangup"] = True

    def _on_winch(_signum, _frame) -> None:
        stop_flag["resized"] = True

    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGQUIT, signal.SIGHUP):
        try:
            signal.signal(sig, _on_signal)
        except (OSError, ValueError):
            pass
    if hasattr(signal, "SIGWINCH"):
        try:
            signal.signal(signal.SIGWINCH, _on_winch)
        except (OSError, ValueError):
            pass

    diffs = ("easy", "normal", "hard")
    diff_idx = diffs.index(args.difficulty)
    is_coop = bool(getattr(args, "coop", False) or getattr(args, "p2_ai", False) or getattr(args, "bridge", None))
    bridge_inst: Optional[CoOpBridge] = CoOpBridge(args.bridge) if getattr(args, "bridge", None) else None
    mode = "playing" if (args.demo or is_coop) else "title"
    game: Optional[StarForceGame] = None
    if args.demo or is_coop:
        game = StarForceGame(
            difficulty=diffs[diff_idx], start_area=args.area, seed=args.seed,
            demo=args.demo, cheats=cheats,
            coop=is_coop, p2_ai=bool(getattr(args, "p2_ai", False)), bridge=bridge_inst,
        )
        game.top_score = top_score

    t_prev = time.monotonic()
    anim_t = 0.0

    try:
        while not stop_flag["stop"]:
            now = time.monotonic()
            dt = min(0.08, max(0.001, now - t_prev))
            t_prev = now
            anim_t += dt

            # Detect PTY EOF / closed stdin cleanly
            try:
                if sys.stdin.closed or not os.isatty(sys.stdin.fileno()):
                    stop_flag["hangup"] = True
                    break
            except Exception:
                stop_flag["hangup"] = True
                break

            try:
                keys = read_decoded_keys(scr)
            except (curses.error, OSError):
                stop_flag["hangup"] = True
                break

            did_resize = stop_flag["resized"] or (curses.KEY_RESIZE in keys)
            if did_resize:
                stop_flag["resized"] = False
                if hasattr(curses, "update_lines_cols"):
                    try:
                        curses.update_lines_cols()
                    except curses.error:
                        pass

            if mode == "title":
                for k in keys:
                    if k == curses.KEY_RESIZE:
                        continue
                    if k in (ord("q"), ord("Q"), 27):
                        stop_flag["stop"] = True
                        break
                    elif k in (curses.KEY_LEFT, ord("a"), ord("A")):
                        diff_idx = (diff_idx - 1) % len(diffs)
                    elif k in (curses.KEY_RIGHT, ord("d"), ord("D")) and k != ord("d") and k != ord("D"):
                        diff_idx = (diff_idx + 1) % len(diffs)
                    elif k in (ord("d"), ord("D")):
                        game = StarForceGame(
                            difficulty=diffs[diff_idx], start_area=args.area, seed=args.seed,
                            demo=True, cheats=cheats,
                        )
                        game.top_score = best_session_score
                        mode = "playing"
                        break
                    elif k in (10, 13, curses.KEY_ENTER, ord(" ")):
                        game = StarForceGame(
                            difficulty=diffs[diff_idx], start_area=args.area, seed=args.seed,
                            demo=False, cheats=cheats,
                        )
                        game.top_score = best_session_score
                        mode = "playing"
                        break
                if stop_flag["stop"]:
                    break
                rows, cols = scr.getmaxyx()
                cv = Canvas(rows, cols)
                draw_title(cv, rend, best_session_score, diff_idx, anim_t)
                rend.flush(scr, cv, force_redraw=did_resize)
            else:
                assert game is not None
                for k in keys:
                    if k == curses.KEY_RESIZE:
                        continue
                    if game.game_over:
                        if k in (ord("r"), ord("R"), 10, 13, curses.KEY_ENTER, ord(" ")):
                            game = StarForceGame(
                                difficulty=diffs[diff_idx], start_area=args.area, seed=args.seed,
                                demo=game.demo, cheats=cheats,
                                coop=game.coop, p2_ai=game.p2_ai, bridge=bridge_inst,
                            )
                            game.top_score = best_session_score
                        elif k in (ord("q"), ord("Q"), 27):
                            mode = "title"
                            break
                        continue
                    if k in (ord("p"), ord("P"), 27):
                        game.paused = not game.paused
                        continue
                    if game.paused:
                        if k in (ord("q"), ord("Q")):
                            mode = "title"
                            break
                        continue
                    if k in (ord("q"), ord("Q")):
                        mode = "title"
                        break
                    elif game.coop:
                        if k in (ord("a"), ord("A")):
                            game.press_dir(-1, 0)
                        elif k in (ord("d"), ord("D")):
                            game.press_dir(1, 0)
                        elif k in (ord("w"), ord("W")):
                            game.press_dir(0, -1)
                        elif k in (ord("s"), ord("S")):
                            game.press_dir(0, 1)
                        elif k in (ord(" "), ord("z"), ord("Z")):
                            game.fire_laser()
                        elif k == curses.KEY_LEFT:
                            game.press_p2_dir(-1, 0)
                        elif k == curses.KEY_RIGHT:
                            game.press_p2_dir(1, 0)
                        elif k == curses.KEY_UP:
                            game.press_p2_dir(0, -1)
                        elif k == curses.KEY_DOWN:
                            game.press_p2_dir(0, 1)
                        elif k in (10, 13, curses.KEY_ENTER, ord(".")):
                            game.fire_p2_laser()
                        elif k in (ord("b"), ord("B")):
                            game.toggle_p2_ai()
                        elif k in (ord("c"), ord("C")):
                            game.share_life()
                        elif k in (ord("f"), ord("F")):
                            game.toggle_autofire()
                        elif k in (ord("n"), ord("N")) and "dev" in cheats:
                            game.skip_area()
                    elif k in (curses.KEY_LEFT, ord("a"), ord("A")):
                        game.press_dir(-1, 0)
                    elif k in (curses.KEY_RIGHT, ord("d"), ord("D")):
                        game.press_dir(1, 0)
                    elif k in (curses.KEY_UP, ord("w"), ord("W")):
                        game.press_dir(0, -1)
                    elif k in (curses.KEY_DOWN, ord("s"), ord("S")):
                        game.press_dir(0, 1)
                    elif k in (ord(" "), ord("z"), ord("Z")):
                        game.fire_laser()
                    elif k in (ord("f"), ord("F")):
                        game.toggle_autofire()
                    elif k in (ord("n"), ord("N")) and "dev" in cheats:
                        game.skip_area()

                if mode == "playing" and game is not None:
                    game.update(dt)
                    if not game.demo and not game.coop and game.score > best_session_score:
                        best_session_score = game.score
                    rows, cols = scr.getmaxyx()
                    cv = Canvas(rows, cols)
                    draw_game(cv, rend, game)
                    rend.flush(scr, cv, force_redraw=did_resize)

            elapsed = time.monotonic() - now
            if elapsed < DT:
                time.sleep(DT - elapsed)
    finally:
        if bridge_inst is not None:
            bridge_inst.close()
        if persist_ok and best_session_score > top_score:
            save_top_score(best_session_score)
        if exit_state is not None:
            exit_state["hangup"] = bool(stop_flag["hangup"])


# --------------------------------------------------------------------------
# Comprehensive Deterministic --self-test Suite
# --------------------------------------------------------------------------

def run_self_test() -> int:
    passed = 0
    failed = 0

    def check(cond: bool, msg: str) -> None:
        nonlocal passed, failed
        if cond:
            passed += 1
        else:
            failed += 1
            print(f"FAIL: {msg}", file=sys.stderr)

    # 1. Greek areas & parser
    check(len(GREEK_AREAS) == 25, "25 Greek areas defined")
    check(GREEK_AREAS[0][0] == "ALPHA" and GREEK_AREAS[23][0] == "OMEGA" and GREEK_AREAS[24][0] == "INFINITY",
          "Greek area endpoints ALPHA..OMEGA..INFINITY")
    for idx, (name, sym, _asc) in enumerate(GREEK_AREAS, start=1):
        check(parse_area_arg(str(idx)) == idx, f"parse area {idx}")
        check(parse_area_arg(name) == idx, f"parse area {name}")
        check(parse_area_arg(sym) == idx, f"parse area symbol {sym}")

    # 2. All 12 enemy families spawn, update, and can be destroyed
    for fam, spec in ENEMY_SPECS.items():
        g = StarForceGame(seed=42)
        g.enemies.clear()
        e = Enemy(kind=fam, x=25.0, y=6.0, vx=2.0, vy=3.0,
                  hp=int(spec["hp"]), max_hp=int(spec["hp"]),
                  score=int(spec["score"]), radius_x=float(spec["rx"]), radius_y=float(spec["ry"]))
        g.enemies.append(e)
        g.update(DT)
        check(e.age > 0.0, f"enemy family {fam} updated")
        if fam == "purser":
            g._hit_enemy(e)
            check(e.primed and not g.purser, "calderon shot releases friendly purser")
            g._hit_enemy(e)
            check(e.alive and not g.purser and g.pursers_docked == 0, "second shot does not remotely dock purser")
            g.px, g.py = e.x, e.y
            g._resolve_collisions()
            check(g.purser and g.pursers_docked == 1 and not e.alive, "flying into released purser docks it")
        else:
            for _ in range(int(spec["hp"])):
                g._hit_enemy(e)
            check(not e.alive, f"enemy family {fam} destroyed after {spec['hp']} hits")
            if fam == "obsess":
                lavas = [x for x in g.enemies if x.kind == "lava" and x.alive]
                check(len(lavas) == 4, "obsess splits into 4 lava fragments")

    # 3. Purser docking upgrade & downgrade on death
    gp = StarForceGame(seed=10)
    gp.invuln_timer = 0.0
    check(not gp.purser, "starts without Purser")
    gp.fire_cd = 0.0
    gp.bullets.clear()
    gp.fire_laser()
    check(len(gp.bullets) == 1 and not gp.bullets[0].twin, "normal Final Star fires single laser")
    gp._dock_purser(25.0, 10.0)
    check(gp.purser and gp.score >= 1000, "Purser docking activates twin laser + 1000 pts")
    gp.fire_cd = 0.0
    gp.bullets.clear()
    gp.fire_laser()
    check(len(gp.bullets) == 2 and all(b.twin for b in gp.bullets), "Purser Final Star fires twin laser")
    gp._damage_player()
    check(not gp.purser and gp.lives == 2, "death removes Purser and costs 1 life")

    # 4. Larios 9-piece assembly & 50,000 timing bonus
    gl = StarForceGame(seed=20)
    gl.auto_fire = False
    gl.start_larios()
    check(gl.larios.active and len(gl.larios.parts) == 8, "Larios starts with 8 outer parts + core")
    saw_cross = saw_diag = saw_flash = False
    for _ in range(400):
        gl.update(DT)
        if gl.larios.phase == "cross":
            saw_cross = True
        elif gl.larios.phase == "diag":
            saw_diag = True
        elif gl.larios.phase == "flash":
            saw_flash = True
            break
    check(saw_cross and saw_diag and saw_flash, "Larios progresses approach -> cross -> diag -> flash")
    score_before = gl.score
    gl.larios.hp = 1
    gl._hit_larios_core()
    check(gl.score - score_before == 50_000 and gl.larios_bonuses == 1, "Larios flash-window kill awards 50,000 bonus")

    # Non-flash Larios kill awards regular 3000 (not 50,000)
    gl2 = StarForceGame(seed=21)
    gl2.start_larios()
    gl2.larios.phase = "attack"
    gl2.larios.hp = 1
    s0 = gl2.score
    gl2._hit_larios_core()
    check(gl2.score - s0 == 3000 and gl2.larios_bonuses == 0, "Larios non-flash kill awards 3000 pts")

    # 5. Ground targets: Bera, Kera, Gymdas cluster, Bonus B, Hidden H, Zmuda shared 4-hit + streak, Magikka, Cleopatra 1M
    gg = StarForceGame(seed=30)
    gg.ground.clear()
    # Bera & Kera
    b_t = GroundTarget("bera", 10.0, 10.0, 1, 1)
    k_t = GroundTarget("kera", 14.0, 10.0, 1, 1)
    gg.ground.extend([b_t, k_t])
    gg._hit_ground(b_t)
    check(b_t.destroyed and gg.score == 100, "Bera awards 100 pts")
    gg._hit_ground(k_t)
    check(k_t.destroyed and gg.score == 400, "Kera awards 300 pts")

    # Gymdas linked cluster
    c1 = GroundTarget("gymdas", 20.0, 10.0, 1, 1, cluster_id=99)
    c2 = GroundTarget("gymdas", 22.0, 10.0, 1, 1, cluster_id=99)
    gg.ground.extend([c1, c2])
    s0 = gg.score
    gg._hit_ground(c1)
    check(gg.gymdas_bonuses == 0 and gg.score - s0 == 300, "partial Gymdas gives 300")
    gg._hit_ground(c2)
    check(gg.gymdas_bonuses == 1 and gg.score - s0 == 2600, "full Gymdas cluster awards +2000 bonus")

    # Hidden H reveal -> destroy
    hh = GroundTarget("hidden_h", 25.0, 10.0, 1, 1, revealed=False, reveal_hits=2)
    gg.ground.append(hh)
    gg._hit_ground(hh)
    check(not hh.revealed and not hh.destroyed, "Hidden H stays disguised after 1 hit")
    gg._hit_ground(hh)
    check(hh.revealed and not hh.destroyed, "Hidden H revealed after 2 hits")
    s0 = gg.score
    gg._hit_ground(hh)
    check(hh.destroyed and gg.score - s0 == 2000, "Hidden H destroyed for 2000 pts")

    # Shared 4-hit counter across Zmuda & Magikka + 4x & 16x Zmuda column bonus
    gz = StarForceGame(seed=31)
    gz.ground.clear()
    for i in range(16):
        z = GroundTarget("zmuda", 20.0, 10.0, 1, 1, col_bucket=20)
        gz.ground.append(z)
        for _ in range(3):
            gz._hit_ground(z)
        check(not z.destroyed, f"zmuda {i+1} survives 3 shared hits")
        gz._hit_ground(z)
        check(z.destroyed, f"zmuda {i+1} destroyed on 4th shared hit")
    check(gz.zmuda_bonuses == 2 and gz.score >= 106_000, "Zmuda 4x (+10k) and 16x (+80k) column bonuses awarded")

    # Magikka lucky 1UP
    gm = StarForceGame(seed=32)
    gm.lives = 3
    mg = GroundTarget("magikka", 15.0, 10.0, 1, 1)
    for _ in range(4):
        gm._hit_ground(mg)
    check(mg.destroyed and gm.magikka_bonuses == 1 and gm.lives == 4, "Magikka awards 5000 pts + 1UP")

    # Cleopatra 1,000,000 bonus
    gc = StarForceGame(seed=33)
    cl = GroundTarget("cleopatra", 26.0, 10.0, hp=8, max_hp=8, revealed=False, reveal_hits=8)
    for _ in range(8):
        gc._hit_ground(cl)
    check(cl.revealed and not cl.destroyed, "Cleopatra revealed after 8 hits")
    s0 = gc.score
    for _ in range(8):
        gc._hit_ground(cl)
    check(cl.destroyed and gc.cleo_bonuses == 1 and gc.score - s0 == 1_000_000,
          "Cleopatra destroyed for 1,000,000 bonus")

    # 6. Area Boss odd/even score direction trick & Area advancement
    gb1 = StarForceGame(seed=40)
    gb1.score = 1200  # 12 -> even -> +1
    gb1.start_boss()
    check(gb1.boss.initial_dir == 1, "even hundreds digit starts boss moving right")
    gb2 = StarForceGame(seed=40)
    gb2.score = 1300  # 13 -> odd -> -1
    gb2.start_boss()
    check(gb2.boss.initial_dir == -1, "odd hundreds digit starts boss moving left")
    gb2.boss.phase = "battle"
    gb2.boss.hp = 1
    gb2._hit_boss_core()
    check(not gb2.boss.active and gb2.area_idx == 1 and gb2.bosses_defeated == 1,
          "defeating boss advances from ALPHA to BETA")

    # Area wrap OMEGA -> INFINITY -> ALPHA (loop +1)
    gw = StarForceGame(start_area=25, seed=41)
    check(gw.area_name() == "INFINITY", "start_area=25 is INFINITY")
    gw._advance_area(award_bonus=False)
    check(gw.area_name() == "ALPHA" and gw.area_loop == 1, "INFINITY wraps cleanly to ALPHA +1")

    # 7. Extra lives (1UP milestones)
    ge = StarForceGame(seed=50)
    check(ge.lives == 3, "normal starts with 3 lives")
    ge.add_score(20_000)
    check(ge.lives == 4, "1UP at 20,000")
    ge.add_score(50_000)
    check(ge.lives == 5, "1UP at 70,000")
    ge.add_score(80_000)
    check(ge.lives == 6, "1UP at 150,000")

    # 8. AI --demo mode survives and scores over 600 frames (20 simulated seconds)
    gd = StarForceGame(seed=77, demo=True)
    for _ in range(600):
        gd.update(DT)
    check(not gd.game_over and gd.score > 0 and gd.enemies_killed > 0,
          f"AI demo survives 20s and scores (score={gd.score}, kills={gd.enemies_killed})")

    # 9. Hidden crew cheat flags: absent from --help, all 7 active & block score saving
    ap = build_arg_parser()
    help_txt = ap.format_help()
    for ch in CHEAT_NAMES:
        check(f"--{ch}" not in help_txt, f"cheat --{ch} hidden from --help")
        ns = ap.parse_args([f"--{ch}"])
        check(ch in active_cheats(ns), f"cheat --{ch} parsed")
        check(not can_persist_score(ns), f"cheat --{ch} blocks score persistence")
    check(not can_persist_score(ap.parse_args(["--demo"])), "--demo blocks score persistence")
    check(not can_persist_score(ap.parse_args(["--self-test"])), "--self-test blocks score persistence")
    check(can_persist_score(ap.parse_args([])), "normal run allows score persistence")

    # Cheat behaviors
    for ch in CHEAT_NAMES:
        gc_ = StarForceGame(seed=88, cheats=[ch])
        check(bool(gc_.hud_callout), f"cheat --{ch} sets HUD callout")
        if ch in ("dev", "slime"):
            gc_.invuln_timer = 0.0
            l0 = gc_.lives
            gc_._damage_player()
            check(gc_.lives == l0, f"cheat --{ch} protects hull")
        if ch == "dev":
            gc_.skip_area()
            check(gc_.area_idx == 1, "--dev skip_area works")

    # 10. Layout safety across 80x24, 64x20, 100x32, 20x3, 10x5, 1x1 + --crt / --ascii / --no-color
    for (rr, cc) in ((24, 80), (20, 64), (32, 100), (10, 5), (3, 20), (1, 1)):
        for asc in (False, True):
            for crt in (False, True):
                rend = Renderer(ascii_only=asc, no_color=(not crt and asc), crt=crt)
                cv_t = Canvas(rr, cc)
                draw_title(cv_t, rend, 123456, 1, 1.5)
                cv_g = Canvas(rr, cc)
                draw_game(cv_g, rend, gd)
                check(len(cv_t.chars) == rr and len(cv_t.chars[0]) == cc, f"title canvas {cc}x{rr} intact")
                check(len(cv_g.chars) == rr and len(cv_g.chars[0]) == cc, f"game canvas {cc}x{rr} intact")

    # Check 80x24 title credits & NO copyright line
    cv80 = Canvas(24, 80)
    draw_title(cv80, Renderer(), 50000, 1, 0.5)
    t80 = "\n".join("".join(r) for r in cv80.chars)
    check("INSPIRED BY TEHKAN 1984" in t80, "title has TEHKAN 1984 credit")
    check("PRODUCED BY GROK" in t80 and "PRESENTED BY ODGERZ" in t80, "title has GROK & ODGERZ credits")
    check("COPYRIGHT" not in t80.upper() and "©" not in t80, "title has no copyright line")

    # Check 80x24 bottom key bar is unclipped
    cvg80 = Canvas(24, 80)
    draw_game(cvg80, Renderer(), gd)
    last_row = "".join(cvg80.chars[23])
    check("MOVE: Arrows/WASD" in last_row and "Q: Quit" in last_row, "80x24 bottom key bar complete and unclipped")

    # 11. 50 ms Esc CSI/SS3 arrow decoder (intact, split, modifier, unknown, resize, bare Esc)
    class _FakeScr:
        def __init__(self, data: List[int], later: Optional[List[int]] = None):
            self.q = list(data)
            self.later = list(later or [])
        def getch(self) -> int:
            if self.q:
                return self.q.pop(0)
            if self.later:
                return self.later.pop(0)
            return -1

    for seq, want in (
        ([27, 91, 65], curses.KEY_UP), ([27, 91, 66], curses.KEY_DOWN),
        ([27, 91, 67], curses.KEY_RIGHT), ([27, 91, 68], curses.KEY_LEFT),
        ([27, 79, 65], curses.KEY_UP), ([27, 79, 66], curses.KEY_DOWN),
        ([27, 79, 67], curses.KEY_RIGHT), ([27, 79, 68], curses.KEY_LEFT),
        ([27, 91, 49, 59, 53, 65], curses.KEY_UP),
        ([27, 91, curses.KEY_RESIZE, 65], curses.KEY_UP),
    ):
        got = read_decoded_keys(_FakeScr(seq))
        check(got == [want] and 27 not in got, f"escape seq {seq} decoded cleanly")
    check(read_decoded_keys(_FakeScr([27], later=[91, 67])) == [curses.KEY_RIGHT], "split CSI arrow decoded")
    check(read_decoded_keys(_FakeScr([27], later=[79, 68])) == [curses.KEY_LEFT], "split SS3 arrow decoded")
    check(read_decoded_keys(_FakeScr([27, 91, 72])) == [], "unknown CSI swallowed")
    check(read_decoded_keys(_FakeScr([27, 91])) == [], "truncated CSI swallowed")
    check(read_decoded_keys(_FakeScr([27])) == [27], "bare Esc still returns 27")

    # 12. High-score persistence + error resilience (read-only, dir at path, dangling symlink)
    import tempfile
    import shutil
    td = tempfile.mkdtemp(prefix="starforce_st_")
    try:
        p_ok = os.path.join(td, "ok", "top_score.json")
        check(load_top_score(p_ok) == 0, "missing top_score returns 0")
        check(save_top_score(42500, p_ok), "atomic save succeeds")
        check(load_top_score(p_ok) == 42500, "reloaded top_score matches 42500")

        # Directory at save path
        p_dir = os.path.join(td, "as_dir")
        os.makedirs(p_dir, exist_ok=True)
        check(not save_top_score(1000, p_dir), "directory at save path handled without crash")
        check(load_top_score(p_dir) == 0, "loading directory returns 0")

        # Dangling symlink
        p_sym = os.path.join(td, "dangling.json")
        os.symlink(os.path.join(td, "nonexistent", "target.json"), p_sym)
        check(load_top_score(p_sym) == 0, "loading dangling symlink returns 0")
        save_top_score(999, p_sym)  # must not crash

        # Read-only directory
        ro_dir = os.path.join(td, "ro")
        os.makedirs(ro_dir, exist_ok=True)
        os.chmod(ro_dir, 0o555)
        try:
            res_ro = save_top_score(1234, os.path.join(ro_dir, "top_score.json"))
            check(res_ro in (True, False), "read-only dir save handled without crash")
        finally:
            os.chmod(ro_dir, 0o755)
    finally:
        shutil.rmtree(td, ignore_errors=True)

    # 13. Real PTY persistence + signal + cheat save-guard tests
    import fcntl
    import pty
    import select
    import struct
    import termios

    script_path = os.path.abspath(__file__)

    def _pty_run(cli_args: List[str], actions: List[Tuple[bytes, float]], home: str,
                 sig: Optional[int] = None) -> Optional[int]:
        pid, fd = pty.fork()
        if pid == 0:
            os.environ["TERM"] = "xterm-256color"
            os.environ["HOME"] = home
            os.environ.pop("XDG_DATA_HOME", None)
            os.environ["LANG"] = "C.UTF-8"
            try:
                os.execvp(sys.executable, [sys.executable, "-B", script_path] + cli_args)
            finally:
                os._exit(127)
        fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", 24, 80, 0, 0))

        def pump(dur: float) -> None:
            end = time.monotonic() + dur
            while time.monotonic() < end:
                rr, _, _ = select.select([fd], [], [], max(0.0, end - time.monotonic()))
                if rr:
                    try:
                        if not os.read(fd, 1 << 16):
                            return
                    except OSError:
                        return

        pump(0.45)
        for data, wait_s in actions:
            try:
                os.write(fd, data)
            except OSError:
                break
            pump(wait_s)
        if sig is not None:
            try:
                os.kill(pid, sig)
            except OSError:
                pass
        rc: Optional[int] = None
        end = time.monotonic() + 3.0
        while time.monotonic() < end:
            try:
                wpid, st = os.waitpid(pid, os.WNOHANG)
            except ChildProcessError:
                break
            if wpid == pid:
                rc = os.waitstatus_to_exitcode(st)
                break
            pump(0.04)
        if rc is None:
            try:
                os.kill(pid, signal.SIGKILL)
                os.waitpid(pid, 0)
            except OSError:
                pass
        try:
            os.close(fd)
        except OSError:
            pass
        return rc

    def _home_saved(home: str) -> Optional[int]:
        p = os.path.join(home, ".local", "share", "tty-starforce", "top_score.json")
        if not os.path.exists(p):
            return None
        return load_top_score(p)

    # Normal run with SIGTERM and SIGINT saves positive score cleanly with rc=0
    for sig_name, sig_val in (("SIGTERM", signal.SIGTERM), ("SIGINT", signal.SIGINT)):
        h_sig = tempfile.mkdtemp(prefix=f"sf_pty_{sig_name}_")
        try:
            rc_sig = _pty_run(["--seed", "7"], [(b"\n", 2.6)], h_sig, sig=sig_val)
            saved_val = _home_saved(h_sig)
            check(rc_sig == 0, f"{sig_name} exits cleanly rc=0 (got {rc_sig})")
            check((saved_val or 0) > 0, f"{sig_name} persisted positive top_score (got {saved_val})")
        finally:
            shutil.rmtree(h_sig, ignore_errors=True)

    # --demo never creates top_score.json
    h_demo = tempfile.mkdtemp(prefix="sf_pty_demo_")
    try:
        rc_demo = _pty_run(["--demo", "--seed", "7"], [(b"q", 0.3), (b"q", 0.3)], h_demo)
        check(rc_demo == 0 and _home_saved(h_demo) is None, "--demo never creates top_score.json")
    finally:
        shutil.rmtree(h_demo, ignore_errors=True)

    # All 7 hidden cheat flags never create top_score.json in live PTY
    for ch in CHEAT_NAMES:
        hc = tempfile.mkdtemp(prefix=f"sf_pty_{ch}_")
        try:
            rc_c = _pty_run([f"--{ch}", "--seed", "7"], [(b"\n", 0.7)], hc, sig=signal.SIGTERM)
            check(rc_c == 0 and _home_saved(hc) is None, f"live PTY --{ch} never writes top_score.json")
        finally:
            shutil.rmtree(hc, ignore_errors=True)

    # 14. v1.1.0 Regression Suite (Bonk, Slime, Nyaa)
    import subprocess

    # 14a. Unshot Calderon kills player; released Purser docks + 1.5x vertical speed
    gcal = StarForceGame(seed=101)
    gcal.invuln_timer = 0.0
    gcal.enemies.clear()
    cal = Enemy(kind="purser", x=gcal.px, y=gcal.py, vx=0.0, vy=5.8, hp=1, max_hp=1, radius_x=1.8, radius_y=1.0)
    gcal.enemies.append(cal)
    lives_before = gcal.lives
    gcal._resolve_collisions()
    check(not gcal.purser and gcal.lives == lives_before - 1, "unshot Calderon collision damages player")

    # 1.5x vertical speed with Purser
    gspd = StarForceGame(seed=102)
    gspd.py = 12.0
    gspd.press_dir(0, -1)
    gspd._update_player(DT)
    dy_norm = 12.0 - gspd.py
    gspd.purser = True
    gspd.py = 12.0
    gspd.press_dir(0, -1)
    gspd._update_player(DT)
    dy_purs = 12.0 - gspd.py
    check(abs((dy_purs / max(1e-6, dy_norm)) - 1.5) < 0.05, "Purser grants 1.5x vertical speed boost")

    # 14b. Larios pre-flash shield + last-frame flash kill + monochrome glyph blink
    glv = StarForceGame(seed=103)
    glv.start_larios()
    glv.larios.phase = "cross"
    hp_init = glv.larios.hp
    for _ in range(10):
        glv._hit_larios_core()
    check(glv.larios.active and glv.larios.hp == hp_init, "Larios shielded during pre-flash assembly")

    # Last flash frame kill resolves BEFORE flash -> attack transition
    glf = StarForceGame(seed=104)
    glf.auto_fire = False
    glf.start_larios()
    glf.larios.phase = "flash"
    glf.larios.y = 5.0
    glf.larios.x = 27.0
    glf.larios.hp = 1
    glf.larios.flash_timer = DT * 0.5  # expires on this exact tick
    glf.bullets.append(Bullet(glf.larios.x, glf.larios.y + 0.3, 0.0, -28.0, friendly=True))
    s_before = glf.score
    glf.update(DT)
    check(glf.score - s_before == 50_000 and glf.larios_bonuses == 1,
          "Larios kill on last flash frame awards 50,000 bonus")

    # Monochrome glyph blink during flash (different glyphs on even vs odd ticks in --crt & --ascii)
    glb = StarForceGame(seed=105)
    glb.start_larios()
    glb.larios.phase = "flash"
    glb.larios.y = 5.0
    for asc_mode in (False, True):
        r_mono = Renderer(ascii_only=asc_mode, no_color=True, crt=False)
        glb.time = 0.0
        cv_a = Canvas(24, 80)
        draw_game(cv_a, r_mono, glb)
        txt_a = "\n".join("".join(row) for row in cv_a.chars)
        glb.time = 1.0 / 16.0
        cv_b = Canvas(24, 80)
        draw_game(cv_b, r_mono, glb)
        txt_b = "\n".join("".join(row) for row in cv_b.chars)
        check(txt_a != txt_b, f"Larios flash visibly changes glyph in mono (ascii={asc_mode})")

    # 14c. Gymdas scrolled-off member blocks +2000 bonus
    ggym = StarForceGame(seed=106)
    ggym.ground.clear()
    g_esc = GroundTarget("gymdas", 20.0, ggym.pf_h + 1.9, 1, 1, cluster_id=77)
    g_rem = GroundTarget("gymdas", 22.0, 10.0, 1, 1, cluster_id=77)
    ggym.ground.extend([g_esc, g_rem])
    ggym._update_ground(0.2, 5.2)  # g_esc scrolls off undestroyed
    s_before = ggym.score
    ggym._hit_ground(g_rem)
    check(ggym.gymdas_bonuses == 0 and ggym.score - s_before == 300,
          "Gymdas cluster with escaped member does not award +2000")

    # 14d. Zmuda missed arrow resets streak; Zmuda hits do not carry over to Magikka
    gzm = StarForceGame(seed=107)
    gzm.ground.clear()
    gzm.zmuda_streak = 3
    gzm.zmuda_last_col = 20
    z_miss = GroundTarget("zmuda", 20.0, gzm.pf_h + 1.9, 1, 1, col_bucket=20)
    gzm.ground.append(z_miss)
    gzm._update_ground(0.2, 5.2)
    check(gzm.zmuda_streak == 0 and gzm.zmuda_last_col == -1, "missed Zmuda arrow resets streak")
    z_part = GroundTarget("zmuda", 20.0, 10.0, 1, 1, col_bucket=20)
    m_sep = GroundTarget("magikka", 25.0, 10.0, 1, 1)
    for _ in range(3):
        gzm._hit_ground(z_part)
    gzm._hit_ground(m_sep)
    check(not m_sep.destroyed, "3 Zmuda hits do not let 1 shot destroy Magikka")

    # 14e. HUD callouts <= 19 chars (no truncation at HUD_W=23)
    gcall = StarForceGame(seed=108)
    for ch_name in CHEAT_NAMES:
        gch = StarForceGame(seed=108, cheats=[ch_name])
        check(len(gch.hud_callout) <= 19, f"initial callout for {ch_name} <= 19 chars")
    gcall._dock_purser(25.0, 10.0)
    check(len(gcall.hud_callout) <= 19, "dock_purser callout <= 19 chars")
    gcall.spawn_purser()
    check(len(gcall.hud_callout) <= 19, "spawn_purser callout <= 19 chars")
    gcall.start_larios()
    check(len(gcall.hud_callout) <= 19, "start_larios callout <= 19 chars")
    for idx_a in range(len(GREEK_AREAS)):
        gcall.area_idx = idx_a
        gcall.boss = AreaBoss()
        gcall.start_boss()
        check(len(gcall.hud_callout) <= 19, f"area {idx_a+1} boss callout <= 19 chars")

    # 14f. Strict --area validation rejects 0, -1, 26
    for bad_area in ("0", "-1", "26", "999"):
        raised = False
        try:
            parse_area_arg(bad_area)
        except argparse.ArgumentTypeError:
            raised = True
        check(raised, f"parse_area_arg rejects out-of-range '{bad_area}'")

    # 14g. Cleopatra rarity: never spawns in Areas 1-12 or 14-25 in normal play; spawns once in Area 13 NU
    gcleo_non_nu = StarForceGame(start_area=1, seed=109)
    gcleo_non_nu.area_timer = 15.0
    for _ in range(200):
        gcleo_non_nu.ground.clear()
        gcleo_non_nu._spawn_ground_feature()
        if any(g.kind == "cleopatra" for g in gcleo_non_nu.ground):
            break
    check(not any(g.kind == "cleopatra" for g in gcleo_non_nu.ground),
          "Cleopatra does not spawn outside Area 13 NU in normal play")
    gcleo_nu = StarForceGame(start_area=13, seed=110)
    gcleo_nu.area_timer = 10.0
    gcleo_nu.ground.clear()
    gcleo_nu._spawn_ground_feature()
    check(any(g.kind == "cleopatra" for g in gcleo_nu.ground) and gcleo_nu.cleo_spawned_in_loop,
          "Cleopatra spawns in Area 13 NU once per loop")

    # 14h. Distinct glyphs (twin laser != border, zmuda != ship, ascii lava != bullet)
    gvis = StarForceGame(seed=111)
    gvis.purser = True
    gvis.bullets.append(Bullet(25.0, 10.0, 0.0, -30.0, friendly=True, twin=True))
    gvis.ground.append(GroundTarget("zmuda", 15.0, 10.0, 1, 1, col_bucket=15))
    cv_u = Canvas(24, 80)
    draw_game(cv_u, Renderer(ascii_only=False), gvis)
    u_txt = "\n".join("".join(row) for row in cv_u.chars)
    check("‖" in u_txt and "↑" in u_txt, "Unicode twin laser uses ‖ and Zmuda uses ↑")
    cv_a = Canvas(24, 80)
    draw_game(cv_a, Renderer(ascii_only=True), gvis)
    a_txt = "\n".join("".join(row) for row in cv_a.chars)
    check('"' in a_txt, "ASCII twin laser uses distinct double-quote glyph")
    check(ENEMY_SPECS["lava"]["asc"] != "*", "ASCII lava glyph distinct from enemy bullet *")

    # 14i. Non-TTY stdin/stdout guard & bad TERM guard (no raw traceback)
    proc_ntty = subprocess.run(
        [sys.executable, "-B", script_path],
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=5,
    )
    check(proc_ntty.returncode == 1 and "Traceback" not in proc_ntty.stderr and "interactive terminal" in proc_ntty.stderr,
          f"non-TTY exits 1 cleanly without traceback (rc={proc_ntty.returncode})")

    # PTY with empty TERM and nonexistent TERM exits 1 cleanly without traceback
    def _pty_env_test(term_val: Optional[str]) -> Tuple[Optional[int], str]:
        pid, fd = pty.fork()
        if pid == 0:
            if term_val is None:
                os.environ.pop("TERM", None)
            else:
                os.environ["TERM"] = term_val
            try:
                os.execvp(sys.executable, [sys.executable, "-B", script_path])
            finally:
                os._exit(127)
        chunks: List[bytes] = []
        end = time.monotonic() + 3.0
        while time.monotonic() < end:
            rr, _, _ = select.select([fd], [], [], 0.1)
            if rr:
                try:
                    d = os.read(fd, 4096)
                    if not d:
                        break
                    chunks.append(d)
                except OSError:
                    break
            wpid, st = os.waitpid(pid, os.WNOHANG)
            if wpid == pid:
                try:
                    os.close(fd)
                except OSError:
                    pass
                return os.waitstatus_to_exitcode(st), b"".join(chunks).decode("utf-8", "replace")
        # Child may have exited before EIO broke the read loop; reap it cleanly
        try:
            _, st = os.waitpid(pid, 0)
            os.close(fd)
            return os.waitstatus_to_exitcode(st), b"".join(chunks).decode("utf-8", "replace")
        except OSError:
            pass
        try:
            os.kill(pid, signal.SIGKILL)
            os.waitpid(pid, 0)
            os.close(fd)
        except OSError:
            pass
        return None, b"".join(chunks).decode("utf-8", "replace")

    for t_val, t_lbl in ((None, "unset TERM"), ("", "empty TERM"), ("nonexistent_term_xyz", "unknown TERM")):
        rc_t, out_t = _pty_env_test(t_val)
        check(rc_t == 1 and "Traceback" not in out_t, f"{t_lbl} exits 1 cleanly without traceback (rc={rc_t})")

    # 14j. PTY master close (hangup) saves score and exits 0 (not 120)
    h_hup = tempfile.mkdtemp(prefix="sf_pty_hup_")
    try:
        pid, fd = pty.fork()
        if pid == 0:
            os.environ["TERM"] = "xterm-256color"
            os.environ["HOME"] = h_hup
            os.environ.pop("XDG_DATA_HOME", None)
            os.environ["LANG"] = "C.UTF-8"
            try:
                os.execvp(sys.executable, [sys.executable, "-B", script_path, "--seed", "7"])
            finally:
                os._exit(127)
        fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", 24, 80, 0, 0))
        time.sleep(0.45)
        os.write(fd, b"\n")
        t_end = time.monotonic() + 2.4
        while time.monotonic() < t_end:
            rr, _, _ = select.select([fd], [], [], 0.05)
            if rr:
                try:
                    os.read(fd, 1 << 16)
                except OSError:
                    break
        os.close(fd)  # Master close -> hangup!
        rc_hup: Optional[int] = None
        w_end = time.monotonic() + 3.0
        while time.monotonic() < w_end:
            wpid, st = os.waitpid(pid, os.WNOHANG)
            if wpid == pid:
                rc_hup = os.waitstatus_to_exitcode(st)
                break
            time.sleep(0.05)
        if rc_hup is None:
            os.kill(pid, signal.SIGKILL)
            os.waitpid(pid, 0)
        saved_hup = _home_saved(h_hup)
        check(rc_hup == 0, f"PTY master close exits rc=0 (got {rc_hup})")
        check((saved_hup or 0) > 0, f"PTY master close persisted positive top_score (got {saved_hup})")
    finally:
        shutil.rmtree(h_hup, ignore_errors=True)

    # 14k. Resize storm canvas rebuild (80x24 -> 1x1 -> 300x100 -> 80x24)
    gres = StarForceGame(seed=112)
    r_storm = Renderer()
    for (rr, cc) in ((24, 80), (12, 40), (1, 1), (100, 300), (20, 64), (24, 80)):
        cv_s = Canvas(rr, cc)
        draw_game(cv_s, r_storm, gres)
        check(cv_s.rows == rr and cv_s.cols == cc, f"resize storm canvas {cc}x{rr} clean")

    # 15. --2p / --2P / --coop + --p2-ai + --2p-bridge Co-Op Suite
    ap_coop = build_arg_parser()
    for flag in ("--2p", "--2P", "--coop"):
        ns_c = ap_coop.parse_args([flag])
        check(ns_c.coop and not can_persist_score(ns_c), f"{flag} enables coop and blocks 1P top_score save")

    # Dual-ship movement, lasers, revive, and 80x24 co-op HUD rendering
    gc2 = StarForceGame(seed=201, coop=True)
    x1_0, x2_0 = gc2.px, gc2.p2_x
    gc2.press_dir(-1, 0)
    gc2.press_p2_dir(1, 0)
    gc2.bullets.clear()
    gc2.fire_cd = 0.0
    gc2.p2_fire_cd = 0.0
    gc2.fire_laser()
    gc2.fire_p2_laser()
    check(len(gc2.bullets) == 2, "P1 and P2 both fire independent lasers in --2p")
    gc2.update(DT)
    check(gc2.px < x1_0 and gc2.p2_x > x2_0, "P1 and P2 move independently in --2p")
    gc2.p2_lives = 0
    gc2.lives = 3
    check(gc2.share_life() and gc2.p2_lives == 1 and gc2.lives == 2, "C share_life revives downed wingman")
    cv_2p = Canvas(24, 80)
    draw_game(cv_2p, Renderer(), gc2)
    t_2p = "\n".join("".join(r) for r in cv_2p.chars)
    check("P1:" in t_2p and "P2:" in t_2p and "CO-OP P2:" in t_2p, "80x24 co-op HUD renders P1/P2 status")

    # --p2-ai wingman survival & scoring
    gai = StarForceGame(seed=202, coop=True, p2_ai=True)
    for _ in range(300):
        gai.update(DT)
    check(not gai.game_over and gai.p2_lives > 0 and gai.score > 0, "--p2-ai wingman survives and scores")

    # --2p-bridge TCP JSONL command injection & state broadcast
    br = CoOpBridge("127.0.0.1:0")
    addr = br.bound_address()
    check(addr is not None, "CoOpBridge binds local ephemeral TCP port")
    if addr is not None:
        gbr = StarForceGame(seed=203, coop=True, bridge=br)
        cli = socket.create_connection(addr, timeout=1.0)
        cli.settimeout(1.0)
        try:
            gbr.p2_auto_fire = False
            gbr.p2_fire_cd = 0.0
            gbr.bullets.clear()
            p2x_before = gbr.p2_x
            cli.sendall(b'{"dx": 1, "dy": 0, "fire": true}\n')
            for _ in range(4):
                gbr.update(DT)
                time.sleep(0.01)
            check(gbr.p2_x > p2x_before, "--2p-bridge command moves P2 right")
            check(any(b.friendly for b in gbr.bullets), "--2p-bridge command fires P2 laser")
            state_line = cli.recv(4096).decode("utf-8", "replace").splitlines()[0]
            state_obj = json.loads(state_line)
            check("p1" in state_obj and "p2" in state_obj and "enemies" in state_obj,
                  "--2p-bridge streams valid JSON state frames")
        finally:
            cli.close()
            br.close()

    # Live PTY --2p never creates or modifies top_score.json
    h_2p = tempfile.mkdtemp(prefix="sf_pty_2p_")
    try:
        rc_2p = _pty_run(["--2p", "--p2-ai", "--seed", "7"], [(b"a", 1.2)], h_2p, sig=signal.SIGTERM)
        check(rc_2p == 0 and _home_saved(h_2p) is None, "live PTY --2p never writes top_score.json")
    finally:
        shutil.rmtree(h_2p, ignore_errors=True)

    print(f"tty-starforce self-test: {passed}/{passed + failed} passed")
    return 0 if failed == 0 else 1


# --------------------------------------------------------------------------
# CLI Entry Point
# --------------------------------------------------------------------------

def build_arg_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="tty-starforce.py",
        description="TTY-STARFORCE — Vertical terminal shmup inspired by Tehkan's 1984 Star Force.",
    )
    ap.add_argument("--crt", "--phosphor", dest="crt", action="store_true",
                    help="Monochrome green phosphor CRT mode")
    ap.add_argument("--ascii", action="store_true", help="Pure 7-bit ASCII rendering")
    ap.add_argument("--no-color", dest="no_color", action="store_true", help="Disable ANSI colors")
    ap.add_argument("--demo", action="store_true", help="Launch directly into AI attract mode")
    ap.add_argument("--2p", "--2P", "--coop", dest="coop", action="store_true",
                    help="2-Player Co-Op mode (P1: WASD+Space, P2: Arrows+Enter/. ; does not save 1P top score)")
    ap.add_argument("--p2-ai", dest="p2_ai", action="store_true",
                    help="Enable built-in co-pilot wingman AI for P2 in --2p mode (toggle mid-game with B)")
    ap.add_argument("--2p-bridge", dest="bridge", type=str, default=None, metavar="TARGET",
                    help="Optional JSONL co-pilot bot bridge for P2 (TCP host:port or Unix socket path)")
    ap.add_argument("--difficulty", choices=("easy", "normal", "hard"), default="normal",
                    help="Difficulty setting (default: normal)")
    ap.add_argument("--area", type=parse_area_arg, default=1,
                    help="Starting Greek area (1-25 or ALPHA..OMEGA/INFINITY)")
    ap.add_argument("--seed", type=int, default=None, help="Deterministic RNG seed")
    ap.add_argument("--self-test", dest="self_test", action="store_true",
                    help="Run built-in deterministic verification suite and exit")

    # Undocumented crew flags (completely suppressed from --help, block high-score saving)
    for ch in CHEAT_NAMES:
        ap.add_argument(f"--{ch}", dest=ch, action="store_true", help=argparse.SUPPRESS)
    return ap


def main(argv: Optional[Sequence[str]] = None) -> int:
    locale.setlocale(locale.LC_ALL, "")
    ap = build_arg_parser()
    args = ap.parse_args(argv)
    if args.self_test:
        return run_self_test()
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        print("tty-starforce: requires an interactive terminal (TTY).", file=sys.stderr)
        return 1
    if not os.environ.get("TERM"):
        print("tty-starforce: TERM environment variable is unset or empty.", file=sys.stderr)
        return 1
    exit_state: Dict[str, bool] = {"hangup": False}
    try:
        curses.wrapper(run_curses, args, exit_state)
    except KeyboardInterrupt:
        pass
    except curses.error as exc:
        if exit_state["hangup"]:
            os._exit(0)
        print(f"tty-starforce: terminal initialization failed ({exc}).", file=sys.stderr)
        return 1
    if exit_state["hangup"]:
        os._exit(0)
    return 0


if __name__ == "__main__":
    sys.exit(main())
