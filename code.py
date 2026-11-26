import gc
import json
import os
import time

from adafruit_bitmap_font import bitmap_font

from matrix_apps.core.config import app_entries, deep_merge_config
from matrix_apps.core.clock import now_utc
from matrix_apps.core.clock_config import load_local_clock
from matrix_apps.core.log import log
from matrix_apps.core.app_registry import build_app
from matrix_apps.core.state import AppCycler
from matrix_apps.apps.base import apply_schedule
from matrix_apps.core.color_order import check_brightness, check_color_mode
from matrix_apps.core.display_settings import settings_lines
from matrix_apps.core.schedule import check_night
from matrix_apps.hardware.display_setup import build_display
from matrix_apps.hardware.network import connect_wifi, get_requests_session, get_socket_pool, sync_ntp
from matrix_apps.hardware.renderer import Renderer
from matrix_apps.hardware.control_api import build_control_api
from matrix_apps.apps.local_clock import LocalClockApp

CONFIG_PATH = "/config.json"


def load_base_config():
    try:
        with open(CONFIG_PATH, "r") as f:
            return json.load(f)
    except OSError:
        return {}


def build_app_list(config):
    api_keys = config.get("api_keys", {})
    local_tz = load_local_clock(config).tz
    apps = []
    for entry in app_entries(config):
        app = build_app(entry, api_keys, local_tz)
        apply_schedule(app, entry)
        apps.append(app)
    return apps


def main():
    config = load_base_config()
    # Checked first so a typo stops the board before it spends time on Wi-Fi and NTP.
    color_mode = check_color_mode(config.get("display", {}).get("color_mode", "RGB"))
    brightness = check_brightness(config.get("display", {}).get("brightness", 1.0))
    night = check_night(config.get("display", {}).get("night"))
    display_config = config.get("display", {})
    for line in settings_lines(
        color_mode, brightness, display_config.get("off_start_hour"), display_config.get("off_end_hour"), night
    ):
        log(line)

    ssid = os.getenv("CIRCUITPY_WIFI_SSID")
    connect_wifi(ssid, os.getenv("CIRCUITPY_WIFI_PASSWORD"), config.get("hostname"))
    log("wifi: connected to %s, %s" % (ssid, os_getenv_ip()))
    sync_ntp()
    log("ntp: synced, UTC %s" % now_utc().isoformat())

    font_small = bitmap_font.load_font("/fonts/3x5.bdf")
    font_large = bitmap_font.load_font("/fonts/5x7.bdf")

    local_clock_config = load_local_clock(config)
    local_clock_app = LocalClockApp(local_clock_config.tz, local_clock_config.label)

    app_list = build_app_list(config)
    cycler = AppCycler(
        app_list, default_interval=int(display_config.get("app_cycle_interval", 10)), tz_name=local_clock_config.tz
    )

    display = build_display()
    renderer = Renderer(
        display,
        local_clock_app,
        cycler,
        font_small,
        font_large,
        off_start_hour=display_config.get("off_start_hour"),
        off_end_hour=display_config.get("off_end_hour"),
        color_mode=color_mode,
        brightness=brightness,
        night=night,
    )

    session = get_requests_session()

    def on_config_changed(new_config):
        config.clear()
        config.update(new_config)

    control_api_config = config.get("control_api", {})
    server = build_control_api(config, control_api_config.get("token"), on_config_changed, get_socket_pool())
    server.start(str(os_getenv_ip()))

    last_tick = time.monotonic()
    frames = 0
    frames_since = last_tick
    busy = {"update": 0.0, "tick": 0.0, "render": 0.0}
    while True:
        now = now_utc()
        server.poll()

        started = time.monotonic()
        if not renderer.root_group.hidden:
            local_clock_app.update(now, session)
            for app in app_list:
                app.update(now, session)
        busy["update"] += time.monotonic() - started

        elapsed = time.monotonic() - last_tick
        last_tick = time.monotonic()
        cycler.tick(now, elapsed)
        busy["tick"] += time.monotonic() - last_tick

        started = time.monotonic()
        renderer.render(now)
        busy["render"] += time.monotonic() - started
        # Marquees move a fixed distance per frame, so the frame rate sets their speed.
        frames += 1
        if last_tick - frames_since >= 30:
            seconds = last_tick - frames_since
            log(
                "render: %.1f frames/s; per frame, update %d ms, tick %d ms, render %d ms (of which refresh %d ms)"
                % (
                    frames / seconds,
                    busy["update"] * 1000 / frames,
                    busy["tick"] * 1000 / frames,
                    busy["render"] * 1000 / frames,
                    renderer.refresh_seconds * 1000 / frames,
                )
            )
            # Heap headroom: free as the program runs, then after a collection, which reclaims garbage not yet freed.
            free_running = gc.mem_free()
            gc.collect()
            log(
                "memory: %d KB free (%d KB after collecting), %d KB in use"
                % (free_running // 1024, gc.mem_free() // 1024, gc.mem_alloc() // 1024)
            )
            frames = 0
            frames_since = last_tick
            renderer.refresh_seconds = 0.0
            busy = {"update": 0.0, "tick": 0.0, "render": 0.0}
        time.sleep(1.0 / int(display_config.get("animation_fps", 60)))


def os_getenv_ip():
    import wifi

    return wifi.radio.ipv4_address


if __name__ == "__main__":
    main()
