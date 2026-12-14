from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from common.exceptions import ConflictError, DomainError

from .models import LedgerEntry, Recharge, Wallet


class InsufficientBalance(DomainError):
    code = "insufficient_balance"


class RechargeAlreadySettled(ConflictError):
    code = "recharge_already_settled"


def lock_wallet(user_id: int) -> Wallet:
    return Wallet.objects.select_for_update().get(user_id=user_id)


def credit(wallet: Wallet, amount: Decimal, *, recharge: Recharge) -> LedgerEntry:
    """Add money to a wallet that the caller has locked with lock_wallet()."""
    wallet.balance += amount
    wallet.save(update_fields=["balance", "updated_at"])
    return LedgerEntry.objects.create(
        wallet=wallet,
        entry_type=LedgerEntry.EntryType.CREDIT,
        amount=amount,
        balance_after=wallet.balance,
        recharge=recharge,
    )


def debit(wallet: Wallet, amount: Decimal, *, session, minute: int) -> LedgerEntry:
    """Charge one session minute to a wallet that the caller has locked with lock_wallet()."""
    if wallet.balance < amount:
        raise InsufficientBalance(f"Wallet balance {wallet.balance} cannot cover {amount}.")
    wallet.balance -= amount
    wallet.save(update_fields=["balance", "updated_at"])
    return LedgerEntry.objects.create(
        wallet=wallet,
        entry_type=LedgerEntry.EntryType.DEBIT,
        amount=amount,
        balance_after=wallet.balance,
        session=session,
        minute=minute,
    )


@transaction.atomic
def settle_recharge(recharge: Recharge, *, status: str) -> Recharge:
    """Apply the payment result for a recharge.

    Gateways retry callbacks, so a repeated result returns the recharge unchanged
    and the wallet is credited exactly once.
    """
    recharge = Recharge.objects.select_for_update().get(pk=recharge.pk)
    if recharge.status == status:
        return recharge
    if recharge.status != Recharge.Status.PENDING:
        raise RechargeAlreadySettled(
            f"Recharge {recharge.reference} is already marked as {recharge.status}."
        )

    recharge.status = status
    recharge.settled_at = timezone.now()
    recharge.save(update_fields=["status", "settled_at"])
    if status == Recharge.Status.SUCCESS:
        credit(lock_wallet(recharge.user_id), recharge.amount, recharge=recharge)
    return recharge
