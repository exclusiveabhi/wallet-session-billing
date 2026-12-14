from django.urls import path

from .views import LedgerView, PaymentCallbackView, RechargeListCreateView, WalletView

urlpatterns = [
    path("wallet/", WalletView.as_view(), name="wallet"),
    path("wallet/ledger/", LedgerView.as_view(), name="wallet-ledger"),
    path("wallet/recharges/", RechargeListCreateView.as_view(), name="wallet-recharges"),
    path("payments/callback/", PaymentCallbackView.as_view(), name="payment-callback"),
]
