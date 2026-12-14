from accounts.models import User

from .models import Wallet


def create_wallet_for_new_user(sender, instance: User, created: bool, **kwargs) -> None:
    if created and instance.role == User.Role.USER:
        Wallet.objects.create(user=instance)
