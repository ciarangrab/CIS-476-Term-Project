from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Optional
import store
from models import User

class UIComponent(ABC):
    def __init__(self, name: str, mediator: Optional[UIMediator] = None) -> None:
        self.name = name
        self.mediator = mediator

    def set_mediator(self, mediator: UIMediator) -> None:
        self.mediator = mediator

    @abstractmethod
    def receive_event(self, event: str, payload: dict[str, Any]) -> None:
        ...


class PanelComponent(UIComponent):
    """Lightweight UI panel registered with UIMediator."""

    def __init__(self, name: str, mediator: Optional[UIMediator] = None) -> None:
        super().__init__(name, mediator)
        self.last_event: Optional[str] = None
        self.last_payload: dict[str, Any] = {}

    def receive_event(self, event: str, payload: dict[str, Any]) -> None:
        self.last_event = event
        self.last_payload = payload


class UIMediator:
    """Coordinates UI components and builds unified dashboard state."""

    def __init__(self) -> None:
        self._components: dict[str, UIComponent] = {}
        self.event_log: list[dict[str, Any]] = []

    def register(self, component: UIComponent) -> None:
        component.set_mediator(self)
        self._components[component.name] = component

    def notify(self, sender_name: str, event: str, payload: Optional[dict[str, Any]] = None) -> None:
        data = payload or {}
        self.event_log.append({"sender": sender_name, "event": event, "payload": data})
        for name, comp in self._components.items():
            if name != sender_name:
                comp.receive_event(event, data)

    def get_dashboard_state(self, user: Optional[User] = None) -> dict[str, Any]:
        """Unified snapshot for the UI. Private data is only included for the given user."""
        if user is None:
            return {
                "session": {"authenticated": False, "user": None},
                "users_summary": [],
                "cars": [c.model_dump(mode="json") for c in store.cars],
                "bookings": [],
                "watchlist": [],
                "messages": [],
                "notifications": [],
            }

        return {
            "session": {
                "authenticated": True,
                "user": {"id": user.id, "email": user.email, "balance": user.balance},
            },
            "users_summary": [
                {"id": u.id, "email": u.email} for u in store.users if u.id != user.id
            ],
            "cars": [c.model_dump(mode="json") for c in store.cars],
            "bookings": [b.model_dump(mode="json") for b in store.get_bookings_for_user(user.id)],
            "watchlist": [w for w in store.watchlist if w["renter_id"] == user.id],
            "messages": [
                m.model_dump(mode="json")
                for m in store.messages
                if m.sender_id == user.id or m.recipient_id == user.id
            ],
            "notifications": [
                n.model_dump(mode="json") for n in store.notifications if n.user_id == user.id
            ],
        }


def create_default_mediator() -> UIMediator:
    mediator = UIMediator()
    for panel_name in [
        "auth_panel",
        "listing_panel",
        "search_panel",
        "booking_panel",
        "payment_panel",
        "messaging_panel",
        "notification_panel",
    ]:
        mediator.register(PanelComponent(panel_name))
    return mediator
