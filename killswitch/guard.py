from __future__ import annotations

import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Iterator, Set


class KillSwitchTriggered(Exception):
    """Raised when any hard ceiling is hit. The run must stop."""

    def __init__(self, reason: str, *, spent_usd: float = 0.0, limit_usd: float | None = None):
        self.reason = reason
        self.spent_usd = spent_usd
        self.limit_usd = limit_usd
        super().__init__(reason)


@dataclass
class Budget:
    """Integer micro-USD budget. 1 USD = 1_000_000 micro."""

    limit_micro: int
    spent_micro: int = 0

    @classmethod
    def from_usd(cls, usd: float) -> "Budget":
        return cls(limit_micro=int(round(usd * 1_000_000)))

    @property
    def remaining_micro(self) -> int:
        return max(0, self.limit_micro - self.spent_micro)

    @property
    def spent_usd(self) -> float:
        return self.spent_micro / 1_000_000

    @property
    def limit_usd(self) -> float:
        return self.limit_micro / 1_000_000

    def can_afford(self, estimated_usd: float) -> bool:
        est = int(round(estimated_usd * 1_000_000))
        return self.spent_micro + est <= self.limit_micro

    def charge(self, actual_usd: float) -> None:
        self.spent_micro += int(round(actual_usd * 1_000_000))


@dataclass
class TimeLimit:
    minutes: float
    started_at: float = field(default_factory=time.monotonic)

    def expired(self) -> bool:
        return (time.monotonic() - self.started_at) >= (self.minutes * 60)

    def remaining_seconds(self) -> float:
        return max(0.0, self.minutes * 60 - (time.monotonic() - self.started_at))


@dataclass
class AllowList:
    tools: Set[str]

    def __init__(self, tools: list[str] | set[str]):
        self.tools = set(tools)

    def allows(self, name: str) -> bool:
        return name in self.tools


@dataclass
class _StepContext:
    guard: "Guard"
    tool: str
    estimated_usd: float
    charged: bool = False

    def record_cost(self, actual_usd: float) -> None:
        if self.charged:
            return
        self.guard.budget.charge(actual_usd)
        self.charged = True
        # post-charge check (in case estimate was low)
        if self.guard.budget.spent_micro > self.guard.budget.limit_micro:
            raise KillSwitchTriggered(
                f"Budget exceeded after charge: spent ${self.guard.budget.spent_usd:.4f} "
                f"> limit ${self.guard.budget.limit_usd:.4f}",
                spent_usd=self.guard.budget.spent_usd,
                limit_usd=self.guard.budget.limit_usd,
            )


@dataclass
class Guard:
    budget: Budget
    time: TimeLimit | None = None
    tools: AllowList | None = None
    max_retries: int = 3
    _retry_counts: dict[str, int] = field(default_factory=dict, init=False)

    def check(self, tool: str, estimated_cost_usd: float = 0.0) -> None:
        """Raise KillSwitchTriggered if any ceiling would be violated."""
        if self.time and self.time.expired():
            raise KillSwitchTriggered(
                f"Time limit exceeded ({self.time.minutes} minutes)",
                spent_usd=self.budget.spent_usd,
                limit_usd=self.budget.limit_usd,
            )

        if self.tools and not self.tools.allows(tool):
            raise KillSwitchTriggered(
                f"Tool '{tool}' is not in the allow-list",
                spent_usd=self.budget.spent_usd,
                limit_usd=self.budget.limit_usd,
            )

        if not self.budget.can_afford(estimated_cost_usd):
            raise KillSwitchTriggered(
                f"Budget would be exceeded: need ~${estimated_cost_usd:.4f}, "
                f"remaining ${self.budget.remaining_micro / 1_000_000:.4f}",
                spent_usd=self.budget.spent_usd,
                limit_usd=self.budget.limit_usd,
            )

        count = self._retry_counts.get(tool, 0)
        if count >= self.max_retries:
            raise KillSwitchTriggered(
                f"Max retries ({self.max_retries}) exceeded for tool '{tool}'",
                spent_usd=self.budget.spent_usd,
                limit_usd=self.budget.limit_usd,
            )

    @contextmanager
    def step(self, tool: str, estimated_cost_usd: float = 0.0) -> Iterator[_StepContext]:
        self.check(tool, estimated_cost_usd)
        self._retry_counts[tool] = self._retry_counts.get(tool, 0) + 1
        ctx = _StepContext(self, tool, estimated_cost_usd)
        try:
            yield ctx
        finally:
            # if caller forgot to record_cost, charge the estimate (fail-closed)
            if not ctx.charged and estimated_cost_usd > 0:
                ctx.record_cost(estimated_cost_usd)
