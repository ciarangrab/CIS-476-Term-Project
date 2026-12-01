from __future__ import annotations

import secrets
import threading
from typing import Optional
from datetime import timedelta

from models import User, utcnow


class SessionManager:
    """Singleton managing authenticated sessions.

    There is exactly one SessionManager per process. It issues an unguessable token
    per login and maps tokens to users, so two browsers can be logged in as different
    users at the same time. Tokens expire after SESSION_TTL.
    """

    _instance: Optional[SessionManager] = None
    SESSION_TTL = timedelta(hours=12)

    def __new__(cls) -> SessionManager:
        if cls._instance is None:
            instance = super().__new__(cls)
            instance._sessions = {}  # token -> (user, expires_at)
            instance._lock = threading.Lock()
            cls._instance = instance
        return cls._instance

    def login(self, user: User) -> str:
        token = secrets.token_urlsafe(32)
        with self._lock:
            self._sessions[token] = (user, utcnow() + self.SESSION_TTL)
        return token

    def logout(self, token: Optional[str]) -> None:
        if token:
            with self._lock:
                self._sessions.pop(token, None)

    def revoke_user(self, user_id: int) -> None:
        """End every session belonging to a user (used after a password reset) """
        with self._lock:
            for token in [t for t, (u, _) in self._sessions.items() if u.id == user_id]:
                del self._sessions[token]

    def get_user(self, token: Optional[str]) -> Optional[User]:
        if not token:
            return None
        with self._lock:
            entry = self._sessions.get(token)
            if entry is None:
                return None
            user, expires_at = entry
            if expires_at <= utcnow():
                del self._sessions[token]
                return None
            return user

    def is_authenticated(self, token: Optional[str]) -> bool:
        return self.get_user(token) is not None

    def clear(self) -> None:
        with self._lock:
            self._sessions.clear()


session_manager = SessionManager()
