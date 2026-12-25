import gc
import os
import sys
import time

import microcontroller
import storage
import supervisor
import wifi
from adafruit_bitmap_font import bitmap_font

from matrix_apps.core.config import app_entries, hostname_of
from matrix_apps.core.config_store import load_startup_config
from matrix_apps.core.config_validation import validate_config
from matrix_apps.core.clock import now_utc
from matrix_apps.core.clock_config import load_local_clock
from matrix_apps.core.log import log
from matrix_apps.core.message import status_row
from matrix_apps.core.network_start import NetworkStart
from matrix_apps.core.app_registry import build_app
from matrix_apps.core.app_updates import AppUpdates
from matrix_apps.core.state import AppCycler
from matrix_apps.apps.base import apply_schedule
from matrix_apps.core.color_order import check_brightness, check_color_mode
from matrix_apps.core.display_settings import settings_lines
from matrix_apps.core.message import UPDATING
from matrix_apps.core.schedule import check_night
from matrix_apps.core import update_files
from matrix_apps.core.updater import DEFAULT_REPO, Updater
from matrix_apps.hardware.display_setup import build_display
from matrix_apps.hardware.network import (
    board_address,
    get_requests_session,
    get_socket_pool,
    join_wifi,
    sync_ntp,
)
from matrix_apps.hardware.renderer import Renderer, draw_splash
from matrix_apps.hardware.updater_io import BoardUpdateIO
from matrix_apps.hardware.control_api import build_control_api, poll_safely, start_api
from matrix_apps.hardware.discovery import start_mdns
from matrix_apps.apps.claude_usage import ClaudeUsageApp
from matrix_apps.apps.local_clock import LocalClockApp

# The control API port when control_api.port is not set.
DEFAULT_CONTROL_PORT = 5000
# How long after start-up, with Wi-Fi up and the apps built, a newly installed release is confirmed as working. The
# confirmation clears the pending mark, so the release is kept; until then each restart counts a boot against it.
CONFIRM_AFTER_SECONDS = 60


def build_app_list(config):
    """Build the app objects for the configured entries, in list order, each with its schedule applied.

    Each app's config_name is its entry's name, or else its type; GET /v1/status reports it as current_app.
    Raises ValueError when the app list is malformed (see app_entries).
    """
    api_keys = config.get("api_keys", {})
    local_tz = load_local_clock(config).tz
    apps = []
    for entry in app_entries(config):
        app = build_app(entry, api_keys, local_tz)
        apply_schedule(app, entry)
        # What GET /v1/status reports as the app on screen: the entry's name, else its type.
        app.config_name = entry.get("name") or entry["type"]
        apps.append(app)
    return apps


def main():
    """Run the board: start the display, Wi-Fi, NTP and the apps, then loop forever.

    Display settings are checked before anything else, so a bad one raises ValueError at start-up. The display and the
    fonts then come up before Wi-Fi, and a splash of MATRIX over the release in VERSION ("dev" when there is none) is
    drawn until the first frame of the loop replaces it; a splash that cannot be drawn is logged and skipped. The
    dimmer of the day and night brightnesses is used for it, as the time is not yet known. NetworkStart then joins
    Wi-Fi and syncs the clock, retrying every 20 s until both work; while it retries, the splash shows the reason on
    its bottom row (`no wifi`, `no ip address` or `no internet`). The control API
    is served on its port and advertised over mDNS only when build_control_api returns a server and start_api succeeds;
    otherwise it stays off and the board runs without it.

    The Updater (matrix_apps.core.updater) is stepped on every pass of the loop. It installs a newer release when one
    is due, showing UPDATING on the panel (unless the display is off) before it starts, and the board then restarts.
    A release installed by an earlier run is confirmed once the board has run for CONFIRM_AFTER_SECONDS (60 s) with
    Wi-Fi up and its apps built, which clears its pending mark; the confirmation waits while the flash belongs to a
    computer over USB. Each pass of the loop serves pending requests with
    poll_safely, reloads the board if a request asked for it, updates and renders the apps, and every 30 s logs frame
    timing and memory use. Does not return.
    """
    # config.json, or config.json.bak when that cannot be used, or a clock-only configuration when neither can.
    config, config_state, config_error = load_startup_config(validate_config)
    # Checked first so a typo stops the board before it spends time on Wi-Fi and NTP.
    color_mode = check_color_mode(config.get("display", {}).get("color_mode", "RGB"))
    brightness = check_brightness(config.get("display", {}).get("brightness", 1.0))
    night = check_night(config.get("display", {}).get("night"))
    display_config = config.get("display", {})
    for line in settings_lines(
        color_mode, brightness, display_config.get("off_start_hour"), display_config.get("off_end_hour"), night
    ):
        log(line)

    # The display comes up before Wi-Fi so that every start-up, including the restart after an update, shows what is
    # starting. The dimmer of the two brightnesses is used because the time is not known yet.
    font_small = bitmap_font.load_font("/fonts/3x5.bdf")
    font_large = bitmap_font.load_font("/fonts/5x7.bdf")
    display = build_display()
    release = update_files.read_text("", update_files.VERSION)
    splash_brightness = min(brightness, night[2]) if night else brightness

    def show_splash(status=None):
        """Draw the splash, with `status` on its bottom row when given. A splash that cannot be drawn is logged and
        skipped: the board starts without it."""
        try:
            draw_splash(display, font_small, font_large, release, color_mode, splash_brightness, status)
        except (OSError, ValueError, RuntimeError, MemoryError, KeyError, TypeError, AttributeError) as error:
            log(f"display: could not draw the start-up splash: {error}")

    show_splash()

    ssid = os.getenv("CIRCUITPY_WIFI_SSID")
    password = os.getenv("CIRCUITPY_WIFI_PASSWORD")
    hostname = hostname_of(config)
    waited = {"shown": False}

    def show_network_problem(message):
        waited["shown"] = True
        show_splash(status_row(message))

    # Joins Wi-Fi and sets the clock, trying again every 20 s with the reason on the panel until both work.
    NetworkStart(lambda: join_wifi(ssid, password, hostname), board_address, sync_ntp, show_network_problem).run()
    if waited["shown"]:
        show_splash()
    log(f"wifi: connected to {ssid}, {os_getenv_ip()}")
    log(f"ntp: synced, UTC {now_utc().isoformat()}")

    local_clock_config = load_local_clock(config)
    local_clock_app = LocalClockApp(local_clock_config.tz, local_clock_config.label)

    app_list = build_app_list(config)
    cycler = AppCycler(
        app_list, default_interval=int(display_config.get("app_cycle_interval", 10)), tz_name=local_clock_config.tz
    )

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

    update_config = config.get("update", {})
    update_io = BoardUpdateIO(
        session,
        update_config.get("repo", DEFAULT_REPO),
        writable=lambda: not storage.getmount("/").readonly,
        reset=microcontroller.reset,
        announce=lambda: renderer.show_message(UPDATING, now_utc()),
        blank=renderer.blank_panel,
        restore=renderer.restore_panel,
    )
    updater = Updater(
        update_io,
        enabled=update_config.get("enabled", True),
        night=night,
        tz_name=local_clock_config.tz,
        running=tuple(sys.implementation.version[:3]),
    )
    running_release = update_io.current_version()
    log(f"update: running {running_release or 'an unreleased version'}")
    # The time at which a release that was just installed counts as working; None when none is waiting.
    confirm_at = time.monotonic() + CONFIRM_AFTER_SECONDS if update_files.is_pending("") else None

    # Set by request_reload() and read by the loop, which reloads the board once it sees it set.
    reload_requested = {"now": False}
    reboot_requested = {"now": False}

    def request_reboot():
        """Ask for a reboot, a full reset that runs boot.py again; the loop makes it after the answer has been sent."""
        reboot_requested["now"] = True

    def request_reload():
        """Ask for a reload; the main loop makes it once the answer that asked for it has been sent."""
        reload_requested["now"] = True

    def status():
        """Return the board state for GET /v1/status: the CircuitPython version, uptime_s, free_kb, connections,
        current_app, config_state, config_error and update. connections counts the outgoing ones: open now, and the
        peak since the start. current_app is the config_name of the app on screen, or None when no configured app is
        shown."""
        shown = cycler.current_app(now_utc())
        return {
            "circuitpython": ".".join(str(part) for part in sys.implementation.version[:3]),
            "uptime_s": int(time.monotonic()),
            "free_kb": gc.mem_free() // 1024,
            "connections": session.connections(),
            "current_app": getattr(shown, "config_name", None),
            "config_state": config_state,
            "config_error": config_error,
            "update": updater.status(),
        }

    claude_apps = [app for app in app_list if isinstance(app, ClaudeUsageApp)]

    def show_claude_usage(five_hour, seven_day):
        """Give the percentages to every claude_usage app; returns whether there is one."""
        for app in claude_apps:
            app.set_usage(five_hour, seven_day, now_utc())
        return bool(claude_apps)

    control_api_config = config.get("control_api", {})
    port = control_api_config.get("port", DEFAULT_CONTROL_PORT)
    server = build_control_api(
        config,
        control_api_config.get("token"),
        get_socket_pool(),
        config_state=config_state,
        status=status,
        request_reload=request_reload,
        request_reboot=request_reboot,
        request_update=updater.request,
        show_claude_usage=show_claude_usage,
        release=running_release,
    )
    _mdns_server = None
    if server is not None and start_api(server, str(os_getenv_ip()), port):
        _mdns_server = start_mdns(wifi.radio, hostname_of(config), port)  # kept so the advertisement lasts
    else:
        server = None

    app_updates = AppUpdates(app_list)
    last_tick = time.monotonic()
    frames = 0
    frames_since = last_tick
    busy = {"update": 0.0, "tick": 0.0, "render": 0.0}
    while True:
        now = now_utc()
        if server is not None:
            poll_safely(server)
            # Acted on after poll() has returned, so the answer that asked for it has been sent.
            if reload_requested["now"]:
                log("control: reloading")
                supervisor.reload()
            if reboot_requested["now"]:
                log("control: rebooting")
                microcontroller.reset()

        updater.step(now)
        if confirm_at is not None and time.monotonic() >= confirm_at and update_io.can_write():
            try:
                confirmed = update_files.confirm("")
            except OSError as error:
                confirmed = False
                log(f"update: could not confirm the new release: {error}")
            if confirmed:
                log("update: the new release is working")
            confirm_at = None

        started = time.monotonic()
        if not renderer.root_group.hidden:
            local_clock_app.update(now, session)
            app_updates.run(now, session)
        # Closes what the update check above and the apps left open: each is one socket fewer for the control API.
        session.close_idle()
        busy["update"] += time.monotonic() - started

        elapsed = time.monotonic() - last_tick
        last_tick = time.monotonic()
        cycler.tick(now, elapsed)
        busy["tick"] += time.monotonic() - last_tick

        started = time.monotonic()
        renderer.render(now)
        busy["render"] += time.monotonic() - started
        # Marquees scroll by the clock, not per frame, so a low frame rate makes them jerky rather than slow.
        frames += 1
        if last_tick - frames_since >= 30:
            seconds = last_tick - frames_since
            log(
                f"render: {frames / seconds:.1f} frames/s; per frame, update {int(busy['update'] * 1000 / frames)} ms,"
                f" tick {int(busy['tick'] * 1000 / frames)} ms, render {int(busy['render'] * 1000 / frames)} ms"
                f" (of which refresh {int(renderer.refresh_seconds * 1000 / frames)} ms)"
            )
            # Heap headroom: free as the program runs, then after a collection, which reclaims garbage not yet freed.
            free_running = gc.mem_free()
            gc.collect()
            log(
                f"memory: {free_running // 1024} KB free ({gc.mem_free() // 1024} KB after collecting),"
                f" {gc.mem_alloc() // 1024} KB in use; outgoing connections: {session.connections()['open']} open,"
                f" peak {session.take_recent_peak()}"
            )
            frames = 0
            frames_since = last_tick
            renderer.refresh_seconds = 0.0
            busy = {"update": 0.0, "tick": 0.0, "render": 0.0}
        time.sleep(1.0 / int(display_config.get("animation_fps", 60)))


def os_getenv_ip():
    """The board's IPv4 address, as reported by wifi.radio."""
    return wifi.radio.ipv4_address


if __name__ == "__main__":
    main()
