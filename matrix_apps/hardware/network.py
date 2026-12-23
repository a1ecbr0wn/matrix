import ssl

import adafruit_connection_manager
import adafruit_ntp
import adafruit_requests
import rtc
import socketpool
import wifi

from ..core.http import HostSessions, throw_away
from .tls_roots import HOST_ROOTS


def connect_wifi(ssid, password, hostname=None):
    if hostname:
        wifi.radio.hostname = hostname
    wifi.radio.connect(ssid, password)


def join_wifi(ssid, password, hostname=None):
    """Join the network unless the radio is already on it and has an address, so a retry after a failed sync goes
    straight to the sync, while a radio that joined but got no address is joined again.

    Raises ConnectionError when the join fails, and TypeError when `ssid` is None (not set in settings.toml).
    """
    if wifi.radio.connected and board_address() is not None:
        return
    connect_wifi(ssid, password, hostname)


def board_address():
    """The board's IPv4 address, or None when it has none (the radio reports none or 0.0.0.0 before DHCP answers)."""
    address = wifi.radio.ipv4_address
    if address is None or str(address) == "0.0.0.0":
        return None
    return address


def get_socket_pool():
    """Returns a new socketpool.SocketPool on the Wi-Fi radio."""
    return socketpool.SocketPool(wifi.radio)


def get_requests_session():
    """Returns a HostSessions that the apps use for all HTTP requests.

    Hosts not in HOST_ROOTS go through a default session on the radio's built-in root bundle. Each host in
    HOST_ROOTS gets its own session on a context that trusts only its root, because a root loaded into a
    context replaces the built-in bundle there. All sessions share one socket pool.

    Network errors from the library (OutOfRetries and RuntimeError) are raised as OSError by the HostSessions,
    so a caller of get() catches OSError alone; reading the answer can still raise others. When a get() fails
    every socket of the pool is closed, because the library can leave one open that blocks its host. close_idle()
    closes them too, to leave the board's few sockets free for the control API.
    """
    adafruit_requests.Response._throw_away = throw_away  # the library's own can freeze the board, see throw_away
    pool = socketpool.SocketPool(wifi.radio)
    default = adafruit_requests.Session(pool, adafruit_connection_manager.get_radio_ssl_context(wifi.radio))
    pinned = {}
    for host, pem in HOST_ROOTS.items():
        context = ssl.create_default_context()
        context.load_verify_locations(cadata=pem)
        pinned[host] = adafruit_requests.Session(pool, context)
    return HostSessions(
        default,
        pinned,
        network_errors=(adafruit_requests.OutOfRetries, RuntimeError),
        close_sockets=lambda: adafruit_connection_manager.connection_manager_close_all(pool),
        count_sockets=lambda: adafruit_connection_manager.get_connection_manager(pool).managed_socket_count,
    )


def sync_ntp(pool=None):
    pool = pool or socketpool.SocketPool(wifi.radio)
    ntp = adafruit_ntp.NTP(pool, tz_offset=0)
    rtc.RTC().datetime = ntp.datetime
