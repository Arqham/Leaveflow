from datetime import date

from app.services.working_days import count_working_days


def test_single_weekday_is_one():
    assert count_working_days(date(2026, 1, 5), date(2026, 1, 5), set()) == 1


def test_weekend_only_is_zero():
    assert count_working_days(date(2026, 1, 3), date(2026, 1, 4), set()) == 0


def test_full_work_week_is_five():
    assert count_working_days(date(2026, 1, 5), date(2026, 1, 9), set()) == 5


def test_weekday_holiday_subtracts_one():
    assert count_working_days(date(2026, 1, 5), date(2026, 1, 9), {date(2026, 1, 7)}) == 4


def test_saturday_holiday_does_not_subtract():
    assert count_working_days(date(2026, 1, 5), date(2026, 1, 10), {date(2026, 1, 10)}) == 5


def test_holiday_outside_range_ignored():
    assert count_working_days(date(2026, 1, 5), date(2026, 1, 9), {date(2026, 1, 12)}) == 5


def test_month_boundary_span():
    assert count_working_days(date(2026, 1, 30), date(2026, 2, 2), set()) == 2


def test_empty_holidays():
    assert count_working_days(date(2026, 1, 5), date(2026, 1, 9), set()) == 5


def test_monday_holiday_subtracts_one():
    assert count_working_days(date(2026, 1, 5), date(2026, 1, 9), {date(2026, 1, 5)}) == 4
