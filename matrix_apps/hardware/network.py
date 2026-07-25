import wifi
import socketpool
import adafruit_connection_manager
import adafruit_requests
import adafruit_ntp
import rtc


def connect_wifi(ssid, password, hostname=None):
    if hostname:
        wifi.radio.hostname = hostname
    wifi.radio.connect(ssid, password)


def get_requests_session():
    pool = socketpool.SocketPool(wifi.radio)
    ssl_context = adafruit_connection_manager.get_radio_ssl_context(wifi.radio)
    return adafruit_requests.Session(pool, ssl_context)


def sync_ntp(pool=None):
    pool = pool or socketpool.SocketPool(wifi.radio)
    ntp = adafruit_ntp.NTP(pool, tz_offset=0)
    rtc.RTC().datetime = ntp.datetime
