"""Keeps what is spent on Claude under a limit, across runs."""

import json
import threading
from pathlib import Path

LIMIT = 1.00
# Claude Haiku 5.5, in dollars for each token, for prompts of up to 100,000 tokens.
INPUT, OUTPUT = 0.10 / 1e6, 0.50 / 1e6


class LimitReached(Exception):
    """The next call could take the total over the limit."""


def cost(input_tokens: int, output_tokens: int) -> float:
    return input_tokens * INPUT + output_tokens * OUTPUT


class Budget:
    """A log of what each call cost. A call is refused if the most it could cost does not fit."""

    def __init__(self, path: Path, limit: float = LIMIT):
        self.path = path
        self.limit = limit
        self.held = 0.0
        self.lock = threading.Lock()
        self.spent = sum(json.loads(line)["cost"] for line in path.read_text().splitlines()) if path.exists() else 0.0

    def hold(self, most: float) -> None:
        """Sets aside the most a call could cost before it is made."""
        with self.lock:
            if self.spent + self.held + most > self.limit:
                raise LimitReached(
                    f"Stopped before spending more: ${self.spent:.4f} is spent, and the next call "
                    f"could take the total over ${self.limit:.2f}. The log is {self.path}."
                )
            self.held += most

    def settle(self, most: float, actual: float) -> None:
        """Replaces what was set aside with the real cost, and writes it down at once."""
        with self.lock:
            self.held -= most
            self.spent += actual
            with self.path.open("a") as log:
                log.write(json.dumps({"cost": actual}) + "\n")
