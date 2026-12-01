import threading
from datetime import datetime, timedelta
from typing import Optional

from models import Booking, CarListing, Message, Notification, SecurityQA, User, utcnow
from security import hash_secret, normalize_answer

# Re-entrant lock guarding every read-check-write sequence on shared state
# (booking creation, payment, listing updates). FastAPI runs sync routes in a
# thread pool, so without this two requests could both pass the overlap check.
lock = threading.RLock()

users: list[User] = []
cars: list[CarListing] = []
bookings: list[Booking] = []
messages: list[Message] = []
notifications: list[Notification] = []
watchlist: list[dict] = []  # {"renter_id", "car_id", "max_price", "desired_start", "desired_end"}
recovery_failures: dict[str, list[datetime]] = {}  # email -> timestamps of failed recovery attempts

_id_counters: dict[str, int] = {}


def _make_user(user_id: int, email: str, password: str, qas: list[tuple[str, str]], balance: float) -> User:
    return User(
        id=user_id,
        email=email,
        password=hash_secret(password),
        security_questions=[
            SecurityQA(question=q, answer=hash_secret(normalize_answer(a))) for q, a in qas
        ],
        balance=balance,
    )


def reset() -> None:
    """(Re)load seed data. Lists are mutated in place so other modules keep valid references """
    now = utcnow()

    users[:] = [
        _make_user(
            1,
            "owner@driveshare.test",
            "password123",
            [("First pet's name?", "milo"), ("Birth city?", "detroit"), ("Favorite car brand?", "toyota")],
            1000.0,
        ),
        _make_user(
            2,
            "renter@driveshare.test",
            "password123",
            [("First pet's name?", "luna"), ("Birth city?", "chicago"), ("Favorite car brand?", "honda")],
            600.0,
        ),
    ]

    cars[:] = [
        CarListing(
            id=1,
            owner_id=1,
            model="Toyota Camry",
            year=2022,
            mileage=28500,
            pickup_location="Downtown",
            price_per_day=55.0,
            available_from=now,
            available_to=now + timedelta(days=14),
            transmission="Automatic",
            seats=5,
            features=["Bluetooth", "Backup Camera"],
        ),
        CarListing(
            id=2,
            owner_id=1,
            model="Honda CR-V",
            year=2023,
            mileage=16200,
            pickup_location="Airport",
            price_per_day=75.0,
            available_from=now + timedelta(days=1),
            available_to=now + timedelta(days=21),
            transmission="Automatic",
            seats=5,
            features=["AWD", "Apple CarPlay"],
        ),
    ]

    bookings.clear()
    messages.clear()
    notifications.clear()
    watchlist.clear()
    recovery_failures.clear()

    _id_counters.clear()
    _id_counters.update(
        {
            "user": len(users) + 1,
            "car": len(cars) + 1,
            "booking": 1,
            "message": 1,
            "notification": 1,
        }
    )


def next_id(entity: str) -> int:
    with lock:
        val = _id_counters[entity]
        _id_counters[entity] += 1
        return val


def get_user_by_email(email: str) -> Optional[User]:
    normalized = email.strip().lower()
    return next((u for u in users if u.email.lower() == normalized), None)


def get_user_by_id(user_id: int) -> Optional[User]:
    return next((u for u in users if u.id == user_id), None)


def get_car_by_id(car_id: int) -> Optional[CarListing]:
    return next((c for c in cars if c.id == car_id), None)


def get_booking_by_id(booking_id: int) -> Optional[Booking]:
    return next((b for b in bookings if b.id == booking_id), None)


def get_bookings_for_user(user_id: int) -> list[Booking]:
    """Bookings the user made as a renter, plus bookings on cars the user owns."""
    owned = {c.id for c in cars if c.owner_id == user_id}
    return [b for b in bookings if b.renter_id == user_id or b.car_id in owned]


def add_notification(user_id: int, kind: str, text: str) -> Notification:
    notif = Notification(
        id=next_id("notification"),
        user_id=user_id,
        kind=kind,
        message=text,
    )
    notifications.append(notif)
    return notif


def has_booking_overlap(car_id: int, start_time: datetime, end_time: datetime) -> bool:
    for b in bookings:
        if b.car_id == car_id and b.status != "cancelled":
            if start_time < b.end_time and end_time > b.start_time:
                return True
    return False


reset()
