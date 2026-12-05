from datetime import date, timedelta


def count_working_days(start: date, end: date, holidays: set[date]) -> int:
    # SPEC: working days are Mon-Fri minus holidays; weekends are never counted,
    # so a holiday on Sat/Sun cannot reduce the total.
    total = 0
    current = start
    while current <= end:
        if current.weekday() < 5 and current not in holidays:
            total += 1
        current += timedelta(days=1)
    return total
