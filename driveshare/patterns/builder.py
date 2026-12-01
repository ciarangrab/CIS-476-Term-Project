from __future__ import annotations

from datetime import datetime
from typing import Optional
from models import CarListing, utcnow

MIN_YEAR = 1950

class CarListingBuilder:
    """ Builder for constructing CarListing objects with optional/variable attributes."""

    def __init__(self, owner_id: int) -> None:
        self._owner_id = owner_id
        self._id: Optional[int] = None
        self._model: Optional[str] = None
        self._year: Optional[int] = None
        self._mileage: Optional[int] = None
        self._pickup_location: Optional[str] = None
        self._price_per_day: Optional[float] = None
        self._available_from: Optional[datetime] = None
        self._available_to: Optional[datetime] = None
        self._transmission: str = "Automatic"
        self._seats: int = 5
        self._features: list[str] = []

    def with_id(self, listing_id: int) -> CarListingBuilder:
        self._id = listing_id
        return self

    def with_model(self, model: str) -> CarListingBuilder:
        self._model = model.strip()
        return self

    def with_year(self, year: int) -> CarListingBuilder:
        self._year = year
        return self

    def with_mileage(self, mileage: int) -> CarListingBuilder:
        self._mileage = mileage
        return self

    def with_pickup_location(self, location: str) -> CarListingBuilder:
        self._pickup_location = location.strip()
        return self

    def with_price_per_day(self, price: float) -> CarListingBuilder:
        self._price_per_day = price
        return self

    def with_availability(self, start: datetime, end: datetime) -> CarListingBuilder:
        self._available_from = start
        self._available_to = end
        return self

    def with_transmission(self, transmission: str) -> CarListingBuilder:
        self._transmission = transmission.strip()
        return self

    def with_seats(self, seats: int) -> CarListingBuilder:
        self._seats = seats
        return self

    def with_features(self, features: list[str]) -> CarListingBuilder:
        self._features = [f.strip() for f in features if f.strip()]
        return self

    def build(self) -> CarListing:
        if self._id is None:
            raise ValueError("Listing ID is required.")
        if not self._model or not self._pickup_location:
            raise ValueError("Car model and pickup location are required.")
        if self._year is None or self._mileage is None or self._price_per_day is None:
            raise ValueError("Year, mileage, and price per day are required.")
        if self._price_per_day <= 0:
            raise ValueError("Price per day must be greater than zero.")
        if not (MIN_YEAR <= self._year <= utcnow().year + 1):
            raise ValueError(f"Year must be between {MIN_YEAR} and {utcnow().year + 1}.")
        if self._mileage < 0:
            raise ValueError("Mileage cannot be negative.")
        if not (1 <= self._seats <= 15):
            raise ValueError("Seats must be between 1 and 15.")
        if not self._available_from or not self._available_to or self._available_to <= self._available_from:
            raise ValueError("Valid availability start and end times are required.")

        return CarListing(
            id=self._id,
            owner_id=self._owner_id,
            model=self._model,
            year=self._year,
            mileage=self._mileage,
            pickup_location=self._pickup_location,
            price_per_day=self._price_per_day,
            available_from=self._available_from,
            available_to=self._available_to,
            transmission=self._transmission,
            seats=self._seats,
            features=self._features,
        )
