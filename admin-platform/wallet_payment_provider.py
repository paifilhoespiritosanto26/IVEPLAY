"""Payment integration contract only. No network access or live transfers."""
from dataclasses import dataclass
from typing import Protocol

@dataclass(frozen=True)
class PayoutIntent:
    request_id: str
    seller_account_ref: str
    verified_destination_ref: str
    gross_cents: int
    fee_cents: int
    net_cents: int
    currency: str = "BRL"

    def __post_init__(self):
        for value in (self.request_id, self.seller_account_ref, self.verified_destination_ref):
            if not isinstance(value, str) or not value.strip():
                raise ValueError("Missing payment reference")
        if any(type(v) is not int for v in (self.gross_cents, self.fee_cents, self.net_cents)):
            raise ValueError("Amounts must be integer cents")
        if not (0 < self.gross_cents <= 100_000_000 and self.net_cents > 0
                and self.fee_cents >= 0 and self.gross_cents == self.net_cents + self.fee_cents
                and self.currency == "BRL"):
            raise ValueError("Invalid payment amounts")
        if self.fee_cents not in (0, (self.gross_cents * 3 + 50) // 100):
            raise ValueError("Unexpected platform fee")

class PaymentProvider(Protocol):
    def submit_payout(self, intent: PayoutIntent) -> str: ...
    def lookup_payout(self, provider_reference: str) -> str: ...

class PaymentsDisabled(RuntimeError):
    pass

class DisabledPaymentProvider:
    def submit_payout(self, intent: PayoutIntent) -> str:
        raise PaymentsDisabled("Live payments disabled")
    def lookup_payout(self, provider_reference: str) -> str:
        raise PaymentsDisabled("Live payments disabled")

def payment_provider() -> PaymentProvider:
    # No environment setting can enable transfers at this stage.
    return DisabledPaymentProvider()
