from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Optional
from models import User
from security import normalize_answer, verify_secret


class SecurityQuestionHandler(ABC):
    def __init__(self) -> None:
        self._next: Optional[SecurityQuestionHandler] = None

    def set_next(self, handler: SecurityQuestionHandler) -> SecurityQuestionHandler:
        self._next = handler
        return handler

    def handle(self, user: User, answers: list[str]) -> tuple[bool, str]:
        ok, message = self._verify(user, answers)
        if not ok:
            return False, message
        if self._next is not None:
            return self._next.handle(user, answers)
        return True, "All security questions verified."

    @abstractmethod
    def _verify(self, user: User, answers: list[str]) -> tuple[bool, str]:
        ...


def _answer_matches(user: User, answers: list[str], index: int) -> bool:
    if index >= len(answers):
        return False
    return verify_secret(normalize_answer(answers[index]), user.security_questions[index].answer)


class QuestionOneHandler(SecurityQuestionHandler):
    def _verify(self, user: User, answers: list[str]) -> tuple[bool, str]:
        if not _answer_matches(user, answers, 0):
            return False, "Security question 1 answer is incorrect."
        return True, "Q1 passed."


class QuestionTwoHandler(SecurityQuestionHandler):
    def _verify(self, user: User, answers: list[str]) -> tuple[bool, str]:
        if not _answer_matches(user, answers, 1):
            return False, "Security question 2 answer is incorrect."
        return True, "Q2 passed."


class QuestionThreeHandler(SecurityQuestionHandler):
    def _verify(self, user: User, answers: list[str]) -> tuple[bool, str]:
        if not _answer_matches(user, answers, 2):
            return False, "Security question 3 answer is incorrect."
        return True, "Q3 passed."


def build_recovery_chain() -> SecurityQuestionHandler:
    q1 = QuestionOneHandler()
    q2 = QuestionTwoHandler()
    q3 = QuestionThreeHandler()
    q1.set_next(q2).set_next(q3)
    return q1
