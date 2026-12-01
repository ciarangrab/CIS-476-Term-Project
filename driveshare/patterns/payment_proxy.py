from __future__ import annotations

from abc import ABC, abstractmethod
import store
from models import Booking, User, utcnow

class PaymentProcessor(ABC):
    @abstractmethod
    def process_payment(self, booking: Booking, payer: User) -> tuple[bool, str]:
        ...


class RealPaymentProcessor(PaymentProcessor):
    """Executes balance transfer, booking confirmation, and notifications."""

    def process_payment(self, booking: Booking, payer: User) -> tuple[bool, str]:
        car = store.get_car_by_id(booking.car_id)
        if not car:
            return False, "Associated car listing was not found."

        owner = store.get_user_by_id(car.owner_id)
        if not owner:
            return False, "Car owner account was not found."

        payer.balance = round(payer.balance - booking.total_amount, 2)
        owner.balance = round(owner.balance + booking.total_amount, 2)
        booking.status = "paid"

        store.add_notification(
            user_id=payer.id,
            kind="payment",
            text=f"Payment of ${booking.total_amount:.2f} completed for booking #{booking.id} ({car.model}).",
        )
        store.add_notification(
            user_id=owner.id,
            kind="payment",
            text=f"Received ${booking.total_amount:.2f} payment from {payer.email} for booking #{booking.id} ({car.model}).",
        )
        store.add_notification(
            user_id=payer.id,
            kind="booking",
            text=(
                f"Booking #{booking.id} confirmed: {car.year} {car.model}, "
                f"{booking.start_time:%b %d, %Y %H:%M} to {booking.end_time:%b %d, %Y %H:%M} UTC. "
                f"Pickup: {car.pickup_location}."
            ),
        )
        return True, f"Paid ${booking.total_amount:.2f} for booking #{booking.id}. Booking confirmed."


class PaymentProxy(PaymentProcessor):
    """Guards RealPaymentProcessor.

    Checks booking ownership, booking status and available funds, records every attempt
    in an audit log, and only then delegates to the real processor. The caller never
    talks to the real processor directly.
    """

    def __init__(self, real_processor: RealPaymentProcessor | None = None) -> None:
        self._real_processor = real_processor or RealPaymentProcessor()
        self.audit_log: list[dict] = []

    def _record(self, booking: Booking, payer: User, approved: bool, reason: str) -> None:
        self.audit_log.append(
            {
                "at": utcnow().isoformat(),
                "booking_id": booking.id,
                "payer_id": payer.id,
                "amount": booking.total_amount,
                "approved": approved,
                "reason": reason,
            }
        )

    def process_payment(self, booking: Booking, payer: User) -> tuple[bool, str]:
        denial = self._check(booking, payer)
        if denial:
            self._record(booking, payer, False, denial)
            return False, denial

        ok, detail = self._real_processor.process_payment(booking, payer)
        self._record(booking, payer, ok, detail)
        return ok, detail

    @staticmethod
    def _check(booking: Booking, payer: User) -> str | None:
        if payer.id != booking.renter_id:
            return "Only the renter who created this booking can pay for it."
        if booking.status == "paid":
            return "This booking has already been paid."
        if booking.status == "cancelled":
            return "Cannot pay for a cancelled booking."
        if payer.balance < booking.total_amount:
            return f"Insufficient balance (${payer.balance:.2f}) for ${booking.total_amount:.2f} total."
        return None
