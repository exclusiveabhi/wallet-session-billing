"""Per-minute billing rules.

Minute n of a session covers the interval ((n - 1) * 60s, n * 60s] after start.
Periodic billing charges minutes that have fully elapsed. When a participant ends
the session, the minute in progress is charged as well, so every started minute is paid.
"""

from datetime import datetime, timedelta

from wallets.models import Wallet
from wallets.services import InsufficientBalance, debit

from .models import ConsultationSession

MINUTE = timedelta(minutes=1)


def completed_minutes(started_at: datetime, now: datetime) -> int:
    return max(now - started_at, timedelta(0)) // MINUTE


def started_minutes(started_at: datetime, now: datetime) -> int:
    whole, remainder = divmod(max(now - started_at, timedelta(0)), MINUTE)
    return whole + 1 if remainder else whole


def charge_minutes(session: ConsultationSession, wallet: Wallet, *, up_to: int) -> bool:
    """Charge every unbilled minute up to and including `up_to`, one ledger entry each.

    Returns False if the wallet ran out before all of them were paid.
    """
    for minute in range(session.billed_minutes + 1, up_to + 1):
        try:
            debit(wallet, session.rate_per_minute, session=session, minute=minute)
        except InsufficientBalance:
            return False
        session.billed_minutes = minute
        session.billed_amount += session.rate_per_minute
    return True
