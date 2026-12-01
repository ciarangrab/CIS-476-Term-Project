from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from typing import Optional
import store
from models import CarListing


@dataclass
class WatchCriteria:
    renter_id: int
    max_price: Optional[float] = None
    desired_start: Optional[datetime] = None
    desired_end: Optional[datetime] = None


class CarObserver(ABC):
    @abstractmethod
    def on_car_updated(
        self,
        car: CarListing,
        old_price: float,
        availability_changed: bool,
    ) -> None:
        ...


class RenterWatchObserver(CarObserver):
    def __init__(self, criteria: WatchCriteria) -> None:
        self.criteria = criteria

    def on_car_updated(
        self,
        car: CarListing,
        old_price: float,
        availability_changed: bool,
    ) -> None:
        reasons: list[str] = []

        price_dropped = car.price_per_day < old_price
        meets_target_price = (
            self.criteria.max_price is not None and car.price_per_day <= self.criteria.max_price
        )
        if price_dropped and (self.criteria.max_price is None or meets_target_price):
            reasons.append(f"price dropped from ${old_price:.2f} to ${car.price_per_day:.2f}/day")

        date_match = False
        if availability_changed and self.criteria.desired_start and self.criteria.desired_end:
            if (
                car.available_from <= self.criteria.desired_start
                and car.available_to >= self.criteria.desired_end
                and not store.has_booking_overlap(
                    car.id, self.criteria.desired_start, self.criteria.desired_end
                )
            ):
                date_match = True
                reasons.append("requested dates are now available")
        elif availability_changed and not self.criteria.desired_start:
            reasons.append("availability window was updated")

        if reasons or date_match:
            detail = ", ".join(reasons) if reasons else "updated availability"
            store.add_notification(
                user_id=self.criteria.renter_id,
                kind="watchlist",
                text=f"Watch Alert for {car.year} {car.model} (#{car.id}): {detail}.",
            )


class ObservableCarSubject:
    """Subject holding observers for a specific car listing """

    def __init__(self, car_id: int) -> None:
        self.car_id = car_id
        self._observers: list[RenterWatchObserver] = []

    def attach(self, observer: RenterWatchObserver) -> None:
        """Subscribe an observer --> A renter has one watch per car: re-attaching replaces it """
        renter_id = observer.criteria.renter_id
        self._observers = [o for o in self._observers if o.criteria.renter_id != renter_id]
        self._observers.append(observer)

    def detach(self, renter_id: int) -> None:
        self._observers = [o for o in self._observers if o.criteria.renter_id != renter_id]

    def has_observer(self, renter_id: int) -> bool:
        return any(o.criteria.renter_id == renter_id for o in self._observers)

    def notify(
        self,
        car: CarListing,
        old_price: float,
        availability_changed: bool,
    ) -> None:
        for obs in list(self._observers):
            obs.on_car_updated(car, old_price, availability_changed)


_car_subjects: dict[int, ObservableCarSubject] = {}


def get_car_subject(car_id: int) -> ObservableCarSubject:
    if car_id not in _car_subjects:
        _car_subjects[car_id] = ObservableCarSubject(car_id)
    return _car_subjects[car_id]


def reset_subjects() -> None:
    _car_subjects.clear()
