STATUS_COLORS = {
    "GOOD": "#3cff5a",
    "MINOR": "#8fd98f",
    "SEVERE": "#ffffff",
}


def status_color(status):
    return STATUS_COLORS[status]
