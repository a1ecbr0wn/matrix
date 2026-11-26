from ..core.log import log as _log

# The service type that marks a host as a matrix display. It is this project's own, not one CircuitPython defines;
# the leading underscore is the DNS-SD convention, and the name is within the 15 characters it allows.
SERVICE_TYPE = "_matrix-display"
_PROTOCOL = "_tcp"


def start_mdns(radio, hostname, port, mdns_module=None, log=_log):
    """Advertise the board over mDNS as <hostname>.local, with the instance named hostname and the service
    _matrix-display._tcp on `port`.

    Returns the mdns.Server, which must be kept alive for the advertisement to last, or None when the build has no
    mdns module or a step fails. Each of those is logged as "mdns: not available (<step> failed)" or
    "mdns: not available (no mdns module)" and the board carries on, since the boot log line gives the IP address.
    The firmware cannot publish TXT records on Espressif boards, so the service type alone says what the host is.
    """
    if mdns_module is None:
        try:
            import mdns as mdns_module
        except ImportError:
            log("mdns: not available (no mdns module)")
            return None
    step = "start"
    try:
        server = mdns_module.Server(radio)
        step = "hostname"
        server.hostname = hostname
        step = "instance_name"
        server.instance_name = hostname
        step = "service"
        server.advertise_service(service_type=SERVICE_TYPE, protocol=_PROTOCOL, port=port)
    except (OSError, RuntimeError, ValueError, TypeError, AttributeError):
        log(f"mdns: not available ({step} failed)")
        return None
    log(f"mdns: {hostname}.local, service {SERVICE_TYPE}.{_PROTOCOL}, port {port}")
    return server
