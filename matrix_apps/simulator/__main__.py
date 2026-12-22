"""Development simulator — run with `python -m matrix_apps.simulator [path/to/config.json]`.

Builds the exact same app_registry/AppCycler pipeline code.py would (see
Matrix Specification.md §13), swapping only the compositor: a pygame window
instead of a real displayio panel. No hardware or network access required.
"""

import json
import sys
import time

import pygame

from ..apps.base import apply_schedule
from ..apps.local_clock import LocalClockApp
from ..core.app_registry import build_app
from ..core.clock import now_utc
from ..core.clock_config import load_local_clock
from ..core.config import app_entries
from ..core.draw_commands import EMPTY_FRAME
from ..core.state import AppCycler
from .compositor import SimulatorCompositor
from .test_data import FakeTestSession, send_claude_usage

DEFAULT_CONFIG_PATH = "config.json"


def load_config(path):
    with open(path, "r") as f:
        return json.load(f)


def build_app_list(config):
    api_keys = config.get("api_keys", {})
    local_tz = load_local_clock(config).tz
    apps = []
    for entry in app_entries(config):
        app = build_app(entry, api_keys, local_tz)
        apply_schedule(app, entry)
        apps.append(app)
    return apps


def main(config_path=DEFAULT_CONFIG_PATH):
    config = load_config(config_path)

    local_clock_config = load_local_clock(config)
    local_clock_app = LocalClockApp(local_clock_config.tz, local_clock_config.label)

    app_list = build_app_list(config)
    display_config = config.get("display", {})
    cycler = AppCycler(
        app_list, default_interval=int(display_config.get("app_cycle_interval", 10)), tz_name=local_clock_config.tz
    )

    session = FakeTestSession() if config.get("test_mode") else None
    compositor = SimulatorCompositor(scale=10)
    pygame_clock = pygame.time.Clock()
    last_tick = time.monotonic()

    running = True
    while running:
        now = now_utc()

        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
            elif event.type == pygame.KEYDOWN:
                active = cycler.active_apps(now)
                if not active:
                    continue
                if event.key == pygame.K_RIGHT:
                    cycler.jump_to((cycler.app_index + 1) % len(active))
                elif event.key == pygame.K_LEFT:
                    cycler.jump_to((cycler.app_index - 1) % len(active))
            elif event.type == pygame.MOUSEBUTTONDOWN:
                active = cycler.active_apps(now)
                index = compositor.dot_index_at(event.pos)
                if index is not None and active and 0 <= index < len(active):
                    cycler.jump_to(index)

        local_clock_app.update(now, session=session)
        if session is not None:
            send_claude_usage(app_list, now)
        for app in app_list:
            app.update(now, session=session)

        elapsed = time.monotonic() - last_tick
        last_tick = time.monotonic()
        cycler.tick(now, elapsed)

        active = cycler.active_apps(now)
        current = cycler.current_app(now)
        active_index = active.index(current) if current in active else -1

        compositor.draw_frame(
            local_clock_app.render(now),
            current.render(now) if current is not None else EMPTY_FRAME,
            dot_count=len(active),
            active_dot_index=active_index,
        )

        pygame_clock.tick(30)

    pygame.quit()


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else DEFAULT_CONFIG_PATH)
