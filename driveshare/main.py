import math
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse

import store
from models import (
    Booking,
    CreateBookingRequest,
    CreateListingRequest,
    LoginRequest,
    MarkNotificationsReadRequest,
    Message,
    PayBookingRequest,
    RecoverPasswordRequest,
    RegisterRequest,
    SecurityQA,
    SendMessageRequest,
    UpdateListingRequest,
    User,
    WatchCarRequest,
    to_naive_utc,
    utcnow,
)
from patterns.builder import CarListingBuilder
from patterns.mediator import create_default_mediator
from patterns.observer import RenterWatchObserver, WatchCriteria, get_car_subject
from patterns.payment_proxy import PaymentProxy
from patterns.recovery import build_recovery_chain
from patterns.session import session_manager
from security import hash_secret, normalize_answer, verify_secret

BASE_DIR = Path(__file__).resolve().parent

SESSION_COOKIE = "driveshare_session"
MAX_RECOVERY_FAILURES = 5
RECOVERY_LOCK_WINDOW = timedelta(minutes=15)
BOOKING_START_GRACE = timedelta(minutes=5)

app = FastAPI(title="DriveShare")
payment_proxy = PaymentProxy()
ui_mediator = create_default_mediator()

# Used so a login attempt for an unknown email takes as long as one for a known email.
_DUMMY_HASH = hash_secret("not-a-real-password")


# --- Request validation errors as one readable string -------------------------


@app.exception_handler(RequestValidationError)
async def validation_error_handler(request: Request, exc: RequestValidationError):
    parts = []
    for err in exc.errors():
        loc = list(err["loc"])
        if loc and loc[0] in ("body", "query"):
            loc = loc[1:]  # drop only the leading source marker, keep real field names
        field = ".".join(str(p) for p in loc)
        parts.append(f"{field}: {err['msg']}" if field else err["msg"])
    return JSONResponse(status_code=422, content={"detail": "; ".join(parts)})


# --- Auth helpers --------------------------------------------------------------


def get_optional_user(request: Request) -> Optional[User]:
    return session_manager.get_user(request.cookies.get(SESSION_COOKIE))


def require_auth(user: Optional[User] = Depends(get_optional_user)) -> User:
    if user is None:
        raise HTTPException(status_code=401, detail="Please log in first.")
    return user


def _start_session(request: Request, response: Response, user: User) -> None:
    # Drop any previous session held by this browser, then issue a fresh token.
    session_manager.logout(request.cookies.get(SESSION_COOKIE))
    token = session_manager.login(user)
    response.set_cookie(
        SESSION_COOKIE,
        token,
        httponly=True,
        samesite="lax",
        max_age=int(session_manager.SESSION_TTL.total_seconds()),
        path="/",
    )


@app.get("/", response_class=HTMLResponse)
def home():
    html_file = BASE_DIR / "templates" / "index.html"
    return html_file.read_text(encoding="utf-8")


@app.get("/dashboard")
def get_dashboard(user: Optional[User] = Depends(get_optional_user)):
    return ui_mediator.get_dashboard_state(user)


# --- Part 1: Auth, Singleton Session & Password Recovery ---


@app.post("/auth/register")
def register(req: RegisterRequest, request: Request, response: Response):
    with store.lock:
        if store.get_user_by_email(req.email):
            raise HTTPException(status_code=400, detail="Email already registered.")

        user = User(
            id=store.next_id("user"),
            email=req.email.lower(),
            password=hash_secret(req.password),
            security_questions=[
                SecurityQA(question=req.q1, answer=hash_secret(normalize_answer(req.a1))),
                SecurityQA(question=req.q2, answer=hash_secret(normalize_answer(req.a2))),
                SecurityQA(question=req.q3, answer=hash_secret(normalize_answer(req.a3))),
            ],
        )
        store.users.append(user)

    _start_session(request, response, user)
    ui_mediator.notify("auth_panel", "user_registered", {"user_id": user.id, "email": user.email})
    return {
        "message": "Registered and logged in.",
        "user_id": user.id,
        "email": user.email,
        "balance": user.balance,
    }


@app.post("/auth/login")
def login(req: LoginRequest, request: Request, response: Response):
    user = store.get_user_by_email(req.email)
    stored_hash = user.password if user else _DUMMY_HASH
    password_ok = verify_secret(req.password, stored_hash)
    if not user or not password_ok:
        raise HTTPException(status_code=401, detail="Invalid email or password.")

    _start_session(request, response, user)
    ui_mediator.notify("auth_panel", "user_logged_in", {"user_id": user.id, "email": user.email})
    return {
        "message": "Logged in.",
        "user_id": user.id,
        "email": user.email,
        "balance": user.balance,
    }


@app.post("/auth/logout")
def logout(request: Request, response: Response):
    session_manager.logout(request.cookies.get(SESSION_COOKIE))
    response.delete_cookie(SESSION_COOKIE, path="/")
    ui_mediator.notify("auth_panel", "user_logged_out", {})
    return {"message": "Logged out."}


@app.get("/auth/session")
def get_session(user: Optional[User] = Depends(get_optional_user)):
    if user is None:
        return {"authenticated": False, "user": None}
    return {
        "authenticated": True,
        "user": {"id": user.id, "email": user.email, "balance": user.balance},
    }


@app.get("/auth/recovery-questions")
def get_recovery_questions(email: str):
    """The user's own three questions, so the recovery form can show what to answer. Answers are never returned."""
    user = store.get_user_by_email(email)
    if not user:
        raise HTTPException(status_code=404, detail="No account found for that email.")
    return {"email": user.email, "questions": [qa.question for qa in user.security_questions]}


def _recovery_is_locked(email: str) -> bool:
    now = utcnow()
    recent = [t for t in store.recovery_failures.get(email, []) if now - t < RECOVERY_LOCK_WINDOW]
    store.recovery_failures[email] = recent
    return len(recent) >= MAX_RECOVERY_FAILURES


@app.post("/auth/recover-password")
def recover_password(req: RecoverPasswordRequest):
    user = store.get_user_by_email(req.email)
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")

    with store.lock:
        if _recovery_is_locked(user.email):
            raise HTTPException(
                status_code=429,
                detail="Too many failed recovery attempts. Try again in 15 minutes.",
            )

        chain = build_recovery_chain()
        ok, detail = chain.handle(user, [req.a1, req.a2, req.a3])
        if not ok:
            store.recovery_failures.setdefault(user.email, []).append(utcnow())
            raise HTTPException(status_code=400, detail=detail)

        store.recovery_failures.pop(user.email, None)
        user.password = hash_secret(req.new_password)

    session_manager.revoke_user(user.id)
    ui_mediator.notify("auth_panel", "password_recovered", {"email": user.email})
    return {"message": "Password updated successfully.", "email": user.email}


# --- Part 2: Car Listings (Builder), Search & Watchlist (Observer) ---


@app.post("/cars")
def create_listing(req: CreateListingRequest, user: User = Depends(require_auth)):
    try:
        listing = (
            CarListingBuilder(owner_id=user.id)
            .with_id(store.next_id("car"))
            .with_model(req.model)
            .with_year(req.year)
            .with_mileage(req.mileage)
            .with_pickup_location(req.pickup_location)
            .with_price_per_day(req.price_per_day)
            .with_availability(req.available_from, req.available_to)
            .with_transmission(req.transmission)
            .with_seats(req.seats)
            .with_features(req.features)
            .build()
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    store.cars.append(listing)
    get_car_subject(listing.id)
    ui_mediator.notify("listing_panel", "listing_created", {"car_id": listing.id, "model": listing.model})
    return listing


@app.get("/cars")
def list_cars():
    return store.cars


@app.patch("/cars/{car_id}")
def update_listing(car_id: int, req: UpdateListingRequest, user: User = Depends(require_auth)):
    with store.lock:
        car = store.get_car_by_id(car_id)
        if not car:
            raise HTTPException(status_code=404, detail="Car not found.")
        if car.owner_id != user.id:
            raise HTTPException(status_code=403, detail="Only the car owner can update this listing.")

        # Work out the new values first; nothing on the listing changes until every check passes.
        new_price = req.price_per_day if req.price_per_day is not None else car.price_per_day
        new_from = req.available_from if req.available_from is not None else car.available_from
        new_to = req.available_to if req.available_to is not None else car.available_to
        new_location = req.pickup_location if req.pickup_location is not None else car.pickup_location

        if new_to <= new_from:
            raise HTTPException(status_code=400, detail="available_to must be after available_from.")

        now = utcnow()
        for b in store.bookings:
            if b.car_id == car.id and b.status != "cancelled" and b.end_time > now:
                if not (new_from <= b.start_time and new_to >= b.end_time):
                    raise HTTPException(
                        status_code=409,
                        detail=f"The new availability would exclude existing booking #{b.id}.",
                    )

        old_price = car.price_per_day
        availability_changed = (new_from != car.available_from) or (new_to != car.available_to)

        car.price_per_day = new_price
        car.available_from = new_from
        car.available_to = new_to
        car.pickup_location = new_location

        get_car_subject(car.id).notify(
            car,
            old_price=old_price,
            availability_changed=availability_changed,
        )

    ui_mediator.notify(
        "listing_panel",
        "listing_updated",
        {"car_id": car.id, "price_per_day": car.price_per_day},
    )
    return car


@app.get("/cars/search")
def search_cars(
    location: Optional[str] = None,
    start_time: Optional[datetime] = None,
    end_time: Optional[datetime] = None,
    max_price: Optional[float] = None,
    min_seats: Optional[int] = None,
    feature: Optional[str] = None,
    transmission: Optional[str] = None,
):
    if (start_time is None) != (end_time is None):
        raise HTTPException(status_code=400, detail="Provide both start_time and end_time.")
    if start_time and end_time:
        start_time, end_time = to_naive_utc(start_time), to_naive_utc(end_time)
        if end_time <= start_time:
            raise HTTPException(status_code=400, detail="end_time must be after start_time.")

    results = []
    for car in store.cars:
        if location and location.strip().lower() not in car.pickup_location.lower():
            continue
        if max_price is not None and car.price_per_day > max_price:
            continue
        if min_seats is not None and car.seats < min_seats:
            continue
        if feature and feature.strip().lower() not in [f.lower() for f in car.features]:
            continue
        if transmission and transmission.strip().lower() != car.transmission.lower():
            continue
        if start_time and end_time:
            if not (car.available_from <= start_time and car.available_to >= end_time):
                continue
            if store.has_booking_overlap(car.id, start_time, end_time):
                continue
        results.append(car)

    ui_mediator.notify("search_panel", "cars_searched", {"count": len(results)})
    return results


@app.post("/watchlist")
def watch_car(req: WatchCarRequest, user: User = Depends(require_auth)):
    car = store.get_car_by_id(req.car_id)
    if not car:
        raise HTTPException(status_code=404, detail="Car not found.")
    if car.owner_id == user.id:
        raise HTTPException(status_code=400, detail="You cannot watch your own car.")
    if req.desired_start and req.desired_end and req.desired_end <= req.desired_start:
        raise HTTPException(status_code=400, detail="desired_end must be after desired_start.")

    criteria = WatchCriteria(
        renter_id=user.id,
        max_price=req.max_price,
        desired_start=req.desired_start,
        desired_end=req.desired_end,
    )
    subject = get_car_subject(car.id)
    with store.lock:
        already_watching = subject.has_observer(user.id)
        subject.attach(RenterWatchObserver(criteria))  # replaces this renter's earlier watch

        entry = {
            "renter_id": user.id,
            "car_id": car.id,
            "max_price": req.max_price,
            "desired_start": req.desired_start,
            "desired_end": req.desired_end,
        }
        store.watchlist[:] = [
            w for w in store.watchlist if not (w["renter_id"] == user.id and w["car_id"] == car.id)
        ]
        store.watchlist.append(entry)

    ui_mediator.notify("search_panel", "car_watched", {"car_id": car.id, "renter_id": user.id})
    message = (
        "Watch updated with your new settings."
        if already_watching
        else "Watching car for price/availability updates."
    )
    return {"message": message, "watch": entry}


# --- Part 3: Bookings, Payment Proxy, Messaging & Notifications ---


@app.post("/bookings")
def create_booking(req: CreateBookingRequest, user: User = Depends(require_auth)):
    with store.lock:
        car = store.get_car_by_id(req.car_id)
        if not car:
            raise HTTPException(status_code=404, detail="Car not found.")
        if car.owner_id == user.id:
            raise HTTPException(status_code=403, detail="You cannot book your own car.")
        if req.end_time <= req.start_time:
            raise HTTPException(status_code=400, detail="end_time must be after start_time.")
        if req.start_time < utcnow() - BOOKING_START_GRACE:
            raise HTTPException(status_code=400, detail="start_time cannot be in the past.")
        if not (car.available_from <= req.start_time and car.available_to >= req.end_time):
            raise HTTPException(status_code=400, detail="Requested dates are outside car availability.")
        if store.has_booking_overlap(car.id, req.start_time, req.end_time):
            raise HTTPException(
                status_code=409,
                detail="Car is already booked for overlapping dates/times.",
            )

        hours = (req.end_time - req.start_time).total_seconds() / 3600.0
        rental_days = max(1, math.ceil(hours / 24.0))
        total_amount = round(rental_days * car.price_per_day, 2)

        booking = Booking(
            id=store.next_id("booking"),
            car_id=car.id,
            renter_id=user.id,
            start_time=req.start_time,
            end_time=req.end_time,
            total_amount=total_amount,
            status="pending_payment",
        )
        store.bookings.append(booking)

        store.add_notification(
            user_id=car.owner_id,
            kind="booking",
            text=f"New booking request (#{booking.id}) from {user.email} for {car.model} (${total_amount:.2f}).",
        )
        store.add_notification(
            user_id=user.id,
            kind="booking",
            text=f"Booking #{booking.id} created for {car.model} (${total_amount:.2f} due).",
        )

    ui_mediator.notify("booking_panel", "booking_created", {"booking_id": booking.id, "car_id": car.id})
    return booking


@app.get("/bookings")
def list_bookings(user: User = Depends(require_auth)):
    return store.get_bookings_for_user(user.id)


@app.post("/payments")
def pay_booking(req: PayBookingRequest, user: User = Depends(require_auth)):
    with store.lock:
        booking = store.get_booking_by_id(req.booking_id)
        if not booking:
            raise HTTPException(status_code=404, detail="Booking not found.")

        ok, detail = payment_proxy.process_payment(booking, user)
        if not ok:
            raise HTTPException(status_code=400, detail=detail)

    ui_mediator.notify(
        "payment_panel",
        "payment_completed",
        {"booking_id": booking.id, "amount": booking.total_amount},
    )
    return {
        "message": detail,
        "booking": booking,
        "your_balance": user.balance,
    }


@app.post("/messages")
def send_message(req: SendMessageRequest, user: User = Depends(require_auth)):
    recipient = store.get_user_by_id(req.recipient_id)
    if not recipient:
        raise HTTPException(status_code=404, detail="Recipient not found.")
    if recipient.id == user.id:
        raise HTTPException(status_code=400, detail="You cannot message yourself.")
    if req.car_id is not None and not store.get_car_by_id(req.car_id):
        raise HTTPException(status_code=404, detail="Car not found.")

    msg = Message(
        id=store.next_id("message"),
        sender_id=user.id,
        recipient_id=recipient.id,
        car_id=req.car_id,
        body=req.body,
    )
    store.messages.append(msg)
    store.add_notification(
        user_id=recipient.id,
        kind="message",
        text=f"New message from {user.email}: {msg.body[:80]}",
    )
    ui_mediator.notify(
        "messaging_panel",
        "message_sent",
        {"message_id": msg.id, "sender_id": user.id, "recipient_id": recipient.id},
    )
    return msg


@app.get("/messages")
def list_messages(user: User = Depends(require_auth)):
    return [m for m in store.messages if m.sender_id == user.id or m.recipient_id == user.id]


@app.get("/notifications")
def list_notifications(user: User = Depends(require_auth)):
    return [n for n in store.notifications if n.user_id == user.id]


@app.post("/notifications/read")
def mark_notifications_read(req: MarkNotificationsReadRequest, user: User = Depends(require_auth)):
    wanted = set(req.ids) if req.ids is not None else None
    updated = 0
    with store.lock:
        for n in store.notifications:
            if n.user_id == user.id and not n.read and (wanted is None or n.id in wanted):
                n.read = True
                updated += 1
    return {"updated": updated}
