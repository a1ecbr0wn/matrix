from matrix_apps.core import log
from matrix_apps.core.log import FetchReport


def test_log_prints_a_line_prefixed_with_the_seconds_since_boot(capsys, mocker):
    mocker.patch.object(log.time, "monotonic", return_value=12.7)
    log.log("wifi: connected")
    assert capsys.readouterr().out == "[12] wifi: connected\n"


def test_report_logs_the_name_and_outcome(capsys):
    FetchReport("bus_1_94").report("ok")
    assert capsys.readouterr().out.endswith("bus_1_94: ok\n")


def test_report_does_not_log_the_same_outcome_twice(capsys):
    report = FetchReport("bus")
    report.report("HTTP 401")
    report.report("HTTP 401")
    assert capsys.readouterr().out.count("HTTP 401") == 1


def test_report_logs_a_different_failure_and_a_recovery(capsys):
    report = FetchReport("bus")
    for outcome in ("ok", "HTTP 500", "HTTP 401", "ok", "ok"):
        report.report(outcome)
    lines = capsys.readouterr().out.splitlines()
    assert [line.split("bus: ")[1] for line in lines] == ["ok", "HTTP 500", "HTTP 401", "ok"]


def test_reports_do_not_share_state(capsys):
    FetchReport("bus").report("ok")
    FetchReport("tube").report("ok")
    out = capsys.readouterr().out
    assert "bus: ok" in out and "tube: ok" in out


def test_report_error_logs_the_exception_type_and_message(capsys):
    FetchReport("weather").report_error(KeyError("main"))
    assert capsys.readouterr().out.endswith("weather: KeyError: 'main'\n")


def test_report_error_redacts_a_url_in_the_message(capsys):
    error = OSError("Request to https://api.example.com/x?appid=SECRET-KEY failed: timed out")
    FetchReport("weather").report_error(error)
    out = capsys.readouterr().out
    assert out.endswith("weather: OSError: Request to <url> failed: timed out\n")
    assert "SECRET-KEY" not in out


def test_report_error_logs_just_the_type_when_the_exception_has_no_message(capsys):
    FetchReport("weather").report_error(OSError())
    assert capsys.readouterr().out.endswith("weather: OSError\n")
