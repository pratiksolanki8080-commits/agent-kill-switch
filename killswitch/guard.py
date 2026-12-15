from __future__ import annotations

import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Iterator, Set


class KillSwitchTriggered(Exception):
    """Hard ceiling hit. The run must stop."""

    def __init__(
        self,
        reason: str,
        *,
        kind: str,
        spent_usd: float = 0.0,
        limit_usd: float | None = None,
        tool: str | None = None,
    ):
        self.reason = reason
        self.kind = kind  # budget | time | permission | retries
        self.spent_usd = spent_usd
        self.limit_usd = limit_usd
        self.tool = tool
        super().__init__(reason)

    def __str__(self) -> str:
        return f"[{self.kind}] {self.reason}"


@dataclass
class Budget:
    """Integer micro-USD. 1 USD = 1_000_000 micro."""

    limit_micro: int
    spent_micro: int = 0

    @classmethod
    def from_usd(cls, usd: float) -> "Budget":
        if usd < 0:
            raise ValueError("budget must be >= 0")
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

    @property
    def remaining_usd(self) -> float:
        return self.remaining_micro / 1_000_000

    def can_afford(self, estimated_usd: float) -> bool:
        if estimated_usd < 0:
            estimated_usd = 0.0
        est = int(round(estimated_usd * 1_000_000))
        return self.spent_micro + est <= self.limit_micro

    def charge(self, actual_usd: float) -> None:
        if actual_usd < 0:
            actual_usd = 0.0
        self.spent_micro += int(round(actual_usd * 1_000_000))


@dataclass
class TimeLimit:
    minutes: float
    started_at: float = field(default_factory=time.monotonic)

    def __post_init__(self) -> None:
        if self.minutes <= 0:
            raise ValueError("time limit must be > 0")

    def expired(self) -> bool:
        return (time.monotonic() - self.started_at) >= (self.minutes * 60)

    def remaining_seconds(self) -> float:
        return max(0.0, self.minutes * 60 - (time.monotonic() - self.started_at))


@dataclass
class AllowList:
    tools: Set[str]

    def __init__(self, tools: list[str] | set[str] | None = None):
        self.tools = set(tools or [])

    def allows(self, name: str) -> bool:
        # empty allow-list means "allow all" only if explicitly constructed that way;
        # we treat empty as allow-all for convenience when tools=None is passed to Guard
        if not self.tools:
            return True
        return name in self.tools


@dataclass
class _StepContext:
    guard: "Guard"
    tool: str
    estimated_usd: float
    _charged: bool = False

    def record_cost(self, actual_usd: float) -> None:
        if self._charged:
            return
        self.guard.budget.charge(actual_usd)
        self._charged = True
        if self.guard.budget.spent_micro > self.guard.budget.limit_micro:
            raise KillSwitchTriggered(
                f"budget exceeded after charge: spent ${self.guard.budget.spent_usd:.4f} "
                f"> limit ${self.guard.budget.limit_usd:.4f}",
                kind="budget",
                spent_usd=self.guard.budget.spent_usd,
                limit_usd=self.guard.budget.limit_usd,
                tool=self.tool,
            )

    @property
    def charged(self) -> bool:
        return self._charged


@dataclass
class Guard:
    """
    Hard ceilings for an agent run.

    Example:
        guard = Guard.simple(budget_usd=5.0, minutes=10, tools=["search", "read"])
        with guard.step("search", estimated_cost_usd=0.02) as ctx:
            result = search(...)
            ctx.record_cost(0.018)
    """

    budget: Budget
    time: TimeLimit | None = None
    tools: AllowList | None = None
    max_retries: int = 3
    _retry_counts: dict[str, int] = field(default_factory=dict, init=False)
    _killed: bool = field(default=False, init=False)
    _kill_reason: KillSwitchTriggered | None = field(default=None, init=False)

    @classmethod
    def simple(
        cls,
        budget_usd: float = 5.0,
        minutes: float | None = None,
        tools: list[str] | None = None,
        max_retries: int = 3,
    ) -> "Guard":
        """One-liner constructor for the common case."""
        return cls(
            budget=Budget.from_usd(budget_usd),
            time=TimeLimit(minutes=minutes) if minutes is not None else None,
            tools=AllowList(tools) if tools is not None else None,
            max_retries=max_retries,
        )

    def status(self) -> dict:
        """Snapshot for logging / demos."""
        return {
            "spent_usd": round(self.budget.spent_usd, 6),
            "limit_usd": round(self.budget.limit_usd, 6),
            "remaining_usd": round(self.budget.remaining_usd, 6),
            "time_remaining_s": None if not self.time else round(self.time.remaining_seconds(), 2),
            "killed": self._killed,
            "kill_reason": str(self._kill_reason) if self._kill_reason else None,
        }

    def _raise(self, exc: KillSwitchTriggered) -> None:
        self._killed = True
        self._kill_reason = exc
        raise exc

    def check(self, tool: str, estimated_cost_usd: float = 0.0) -> None:
        if self._killed and self._kill_reason:
            raise self._kill_reason

        if self.time and self.time.expired():
            self._raise(
                KillSwitchTriggered(
                    f"time limit exceeded ({self.time.minutes} minutes)",
                    kind="time",
                    spent_usd=self.budget.spent_usd,
                    limit_usd=self.budget.limit_usd,
                    tool=tool,
                )
            )

        if self.tools and not self.tools.allows(tool):
            self._raise(
                KillSwitchTriggered(
                    f"tool '{tool}' is not allowed",
                    kind="permission",
                    spent_usd=self.budget.spent_usd,
                    limit_usd=self.budget.limit_usd,
                    tool=tool,
                )
            )

        if not self.budget.can_afford(estimated_cost_usd):
            self._raise(
                KillSwitchTriggered(
                    f"budget would be exceeded: need ~${estimated_cost_usd:.4f}, "
                    f"remaining ${self.budget.remaining_usd:.4f}",
                    kind="budget",
                    spent_usd=self.budget.spent_usd,
                    limit_usd=self.budget.limit_usd,
                    tool=tool,
                )
            )

        count = self._retry_counts.get(tool, 0)
        if count >= self.max_retries:
            self._raise(
                KillSwitchTriggered(
                    f"max retries ({self.max_retries}) exceeded for tool '{tool}'",
                    kind="retries",
                    spent_usd=self.budget.spent_usd,
                    limit_usd=self.budget.limit_usd,
                    tool=tool,
                )
            )

    @contextmanager
    def step(self, tool: str, estimated_cost_usd: float = 0.0) -> Iterator[_StepContext]:
        self.check(tool, estimated_cost_usd)
        self._retry_counts[tool] = self._retry_counts.get(tool, 0) + 1
        ctx = _StepContext(self, tool, estimated_cost_usd)
        try:
            yield ctx
        finally:
            # fail-closed: if caller forgot record_cost, charge the estimate
            if not ctx.charged and estimated_cost_usd > 0:
                try:
                    ctx.record_cost(estimated_cost_usd)
                except KillSwitchTriggered as e:
                    self._killed = True
                    self._kill_reason = e
                    raise
