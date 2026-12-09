"""Calendar term calculation for a separate same-MAC reactivation operation.

This module does not mutate an installation, transfer a MAC or charge a wallet.
The calling operation must enforce authorization, billing and expiry policy.
"""
import calendar
from datetime import datetime, timezone


def reactivation_term(base_timestamp, months):
    """Return the UTC timestamp months after the explicitly selected base."""
    if type(months) is not int or not 1 <= months <= 12:
        raise ValueError("Invalid reactivation period")
    if type(base_timestamp) is not int or base_timestamp < 0:
        raise ValueError("Invalid reactivation base")
    try:
        base = datetime.fromtimestamp(base_timestamp, timezone.utc)
        index = base.month - 1 + months
        year, month = base.year + index // 12, index % 12 + 1
        day = min(base.day, calendar.monthrange(year, month)[1])
        return int(base.replace(year=year, month=month, day=day).timestamp())
    except (OverflowError, OSError, ValueError) as exc:
        raise ValueError("Invalid reactivation base") from exc
