from datetime import datetime, timezone

from matrix_apps.core.app_registry import build_app


def _texts(entry, now):
    app = build_app(entry, {}, "Europe/London")
    return [row.text for row in app.render(now).rows]


def test_shows_the_month_over_the_day():
    now = datetime(2026, 12, 23, 12, 0, tzinfo=timezone.utc)
    assert _texts({"type": "date"}, now) == ["DECEMBER", "WED 23"]


def test_uses_the_date_in_its_own_timezone():
    now = datetime(2026, 12, 23, 20, 0, tzinfo=timezone.utc)
    assert _texts({"type": "date", "tz": "Asia/Tokyo"}, now) == ["DECEMBER", "THU 24"]
