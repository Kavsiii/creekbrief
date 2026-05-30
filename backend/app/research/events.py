from typing import Literal

from workflows.events import Event


class Task(Event):
    key: str
    round_number: int
    watershed: str
    facet: str
    deadline: float


class Finding(Event):
    key: str
    round_number: int
    facet: str
    outcome: Literal["read", "missing", "timeout", "error"]
    sources: list[dict]
    started: float
    stopped: float


class Review(Event):
    round_number: int
