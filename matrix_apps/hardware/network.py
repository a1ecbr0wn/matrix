import ssl

import adafruit_connection_manager
import adafruit_ntp
import adafruit_requests
import rtc
import socketpool
import wifi

from ..core.http import HostSessions
from .tls_roots import HOST_ROOTS


def connect_wifi(ssid, password, hostname=None):
    if hostname:
        wifi.radio.hostname = hostname
    wifi.radio.connect(ssid, password)


def get_socket_pool():
    """Returns a new socketpool.SocketPool on the Wi-Fi radio."""
    return socketpool.SocketPool(wifi.radio)


def get_requests_session():
    """Returns a HostSessions that the apps use for all HTTP requests.

    Hosts not in HOST_ROOTS go through a default session on the radio's built-in root bundle. Each host in
    HOST_ROOTS gets its own session on a context that trusts only its root, because a root loaded into a
    context replaces the built-in bundle there. All sessions share one socket pool.
    """
    pool = socketpool.SocketPool(wifi.radio)
    default = adafruit_requests.Session(pool, adafruit_connection_manager.get_radio_ssl_context(wifi.radio))
    pinned = {}
    for host, pem in HOST_ROOTS.items():
        context = ssl.create_default_context()
        context.load_verify_locations(cadata=pem)
        pinned[host] = adafruit_requests.Session(pool, context)
    return HostSessions(default, pinned)


def sync_ntp(pool=None):
    pool = pool or socketpool.SocketPool(wifi.radio)
    ntp = adafruit_ntp.NTP(pool, tz_offset=0)
    rtc.RTC().datetime = ntp.datetime
