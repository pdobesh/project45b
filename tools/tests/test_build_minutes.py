import pytest

from build_minutes import billed_minutes, report, seconds


def build(start, end, id_="rl-ci-cb:53d7a2e2-9407-43bf-9151-7d57081672f1"):
    return {"id": id_, "startTime": start, "endTime": end}


def test_a_short_build_is_billed_as_one_minute():
    assert billed_minutes(build("2026-12-16T21:06:31.722000+01:00", "2026-12-16T21:07:08.208000+01:00")) == 1


def test_the_started_minute_is_billed():
    assert billed_minutes(build("2026-12-16T21:00:00+01:00", "2026-12-16T21:01:01+01:00")) == 2
    assert billed_minutes(build("2026-12-16T21:00:00+01:00", "2026-12-16T21:01:00+01:00")) == 1


def test_a_build_that_has_not_ended_is_refused():
    with pytest.raises(ValueError):
        seconds({"id": "p:1", "startTime": "2026-12-16T21:00:00+01:00"})


def test_the_report_sums_the_minutes_and_shortens_the_build_id():
    text = report([build("2026-12-16T21:00:00+01:00", "2026-12-16T21:00:36+01:00"),
                   build("2026-12-16T22:00:00+01:00", "2026-12-16T22:02:10+01:00")])
    assert "rl-ci-cb 53d7a2e2 36 s -> 1 min" in text
    assert "total: 2 build(s), 4 billed minute(s)" in text
    assert "9407" not in text
