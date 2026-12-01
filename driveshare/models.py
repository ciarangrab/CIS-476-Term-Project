from __future__ import annotations

from datetime import datetime, timezone
from typing import Annotated, Optional

from pydantic import AfterValidator, BaseModel, BeforeValidator, Field


# --- Time helpers -----------------------------------------------------------
# The whole app stores naive UTC datetimes. Anything that arrives with a timezone
# (for example "2026-12-01T10:00:00Z") is converted to naive UTC at the API boundary.

def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def to_naive_utc(value: datetime) -> datetime:
    if value.tzinfo is not None:
        return value.astimezone(timezone.utc).replace(tzinfo=None)
    return value


UtcDateTime = Annotated[datetime, AfterValidator(to_naive_utc)]


def _strip(value):
    return value.strip() if isinstance(value, str) else value


Text = Annotated[str, BeforeValidator(_strip)]

_MAX_YEAR = utcnow().year + 1


# --- Domain models ----------------------------------------------------------

class SecurityQA(BaseModel):
    question: str
    answer: str  # stored as a PBKDF2 hash of the normalized answer


class User(BaseModel):
    id: int
    email: str
    password: str  # stored as a PBKDF2 hash, never plain text
    security_questions: list[SecurityQA] = Field(min_length=3, max_length=3)
    balance: float = 500.0


class CarListing(BaseModel):
    id: int
    owner_id: int
    model: str
    year: int
    mileage: int
    pickup_location: str
    price_per_day: float
    available_from: datetime
    available_to: datetime
    transmission: str = "Automatic"
    seats: int = 5
    features: list[str] = Field(default_factory=list)


class Booking(BaseModel):
    id: int
    car_id: int
    renter_id: int
    start_time: datetime
    end_time: datetime
    total_amount: float
    status: str = "pending_payment"  # "pending_payment" | "paid" | "cancelled"


class Message(BaseModel):
    id: int
    sender_id: int
    recipient_id: int
    car_id: Optional[int] = None
    body: str
    created_at: datetime = Field(default_factory=utcnow)


class Notification(BaseModel):
    id: int
    user_id: int
    kind: str  # "watchlist" | "booking" | "payment" | "message"
    message: str
    read: bool = False
    created_at: datetime = Field(default_factory=utcnow)


# --- Request Schemas --------------------------------------------------------

class RegisterRequest(BaseModel):
    email: Text = Field(max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    password: str = Field(min_length=8, max_length=128)
    q1: Text = Field(min_length=1, max_length=200)
    a1: Text = Field(min_length=1, max_length=200)
    q2: Text = Field(min_length=1, max_length=200)
    a2: Text = Field(min_length=1, max_length=200)
    q3: Text = Field(min_length=1, max_length=200)
    a3: Text = Field(min_length=1, max_length=200)


class LoginRequest(BaseModel):
    email: Text
    password: str


class RecoverPasswordRequest(BaseModel):
    email: Text
    a1: str
    a2: str
    a3: str
    new_password: str = Field(min_length=8, max_length=128)


class CreateListingRequest(BaseModel):
    model: Text = Field(min_length=1, max_length=80)
    year: int = Field(ge=1980, le=_MAX_YEAR)
    mileage: int = Field(ge=0, le=1_000_000)
    pickup_location: Text = Field(min_length=1, max_length=120)
    price_per_day: float = Field(gt=0, le=10_000)
    available_from: UtcDateTime
    available_to: UtcDateTime
    transmission: Text = Field(default="Automatic", min_length=1, max_length=30)
    seats: int = Field(default=5, ge=1, le=15)
    features: list[str] = Field(default_factory=list, max_length=20)


class UpdateListingRequest(BaseModel):
    price_per_day: Optional[float] = Field(default=None, gt=0, le=10_000)
    available_from: Optional[UtcDateTime] = None
    available_to: Optional[UtcDateTime] = None
    pickup_location: Optional[Text] = Field(default=None, min_length=1, max_length=120)


class WatchCarRequest(BaseModel):
    car_id: int
    max_price: Optional[float] = Field(default=None, gt=0)
    desired_start: Optional[UtcDateTime] = None
    desired_end: Optional[UtcDateTime] = None


class CreateBookingRequest(BaseModel):
    car_id: int
    start_time: UtcDateTime
    end_time: UtcDateTime


class PayBookingRequest(BaseModel):
    booking_id: int


class SendMessageRequest(BaseModel):
    recipient_id: int
    body: Text = Field(min_length=1, max_length=1000)
    car_id: Optional[int] = None


class MarkNotificationsReadRequest(BaseModel):
    ids: Optional[list[int]] = None  # None = mark all of the caller's notifications as read
