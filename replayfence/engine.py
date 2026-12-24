"""One write per invocation, with no transaction open during provider I/O."""

from __future__ import annotations

import hashlib
import json
import math
import sqlite3
import time
import uuid
from collections.abc import Callable, Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol


class IntentConflict(ValueError):
    """An existing operation was reused with different semantics."""


@dataclass(frozen=True)
class Intent:
    scope: str  # tenant or authenticated account, set by the application
    operation: str  # stable business action, independent of a model-generated call ID
    tool: str

    def __post_init__(self):
        if not all(
            isinstance(x, str) and x.strip()
            for x in (self.scope, self.operation, self.tool)
        ):
            raise ValueError("scope, operation and tool must be nonempty strings")


@dataclass(frozen=True)
class Contract:
    namespace: str  # include provider account, endpoint and contract revision
    replay_seconds: float = 0  # conservative client budget, after transport margin
    lookup: bool = False
    max_writes: int = 2

    def __post_init__(self):
        if not isinstance(self.namespace, str) or not self.namespace.strip():
            raise ValueError("provider namespace required")
        if (
            type(self.replay_seconds) not in (int, float)
            or not math.isfinite(self.replay_seconds)
            or self.replay_seconds < 0
        ):
            raise ValueError("invalid replay window")
        if (
            type(self.max_writes) is not int
            or self.max_writes < 1
            or type(self.lookup) is not bool
        ):
            raise ValueError("invalid contract")


@dataclass(frozen=True)
class Receipt:
    key: str
    reference: str


class Provider(Protocol):
    def write(self, key: str, payload: bytes) -> Receipt: ...
    def lookup(self, key: str) -> Receipt | None: ...


@dataclass(frozen=True)
class Decision:
    state: str
    reason: str
    attempts: int
    reference: str | None = None

    @property
    def confirmed(self):
        return self.state == "confirmed"


def _canonical(body: dict) -> bytes:
    def check(item):
        if type(item) is dict:
            for k, v in item.items():
                if type(k) is not str:
                    raise ValueError("JSON object keys must be strings")
                check(v)
        elif type(item) is list:
            for v in item:
                check(v)
        elif item is not None and type(item) not in (bool, str, int, float):
            raise ValueError("expected JSON data")

    if type(body) is not dict:
        raise ValueError("tool arguments must be a JSON object")
    check(body)
    return json.dumps(
        body, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode()


class Fence:
    """File-backed journal shared by cooperating workers on a single host."""

    def __init__(self, path: str | Path, clock: Callable[[], float] = time.time):
        if not str(path).strip() or str(path) == ":memory:":
            raise ValueError("use a persistent file")
        self.path = Path(path).resolve()
        self.clock = clock
        self._initialize()

    _lock = ""

    _schema = """CREATE TABLE IF NOT EXISTS fence_v1(
                scope TEXT, operation TEXT, signature TEXT NOT NULL,
                token TEXT UNIQUE NOT NULL, started DOUBLE PRECISION NOT NULL,
                writes INTEGER NOT NULL, reference TEXT,
                PRIMARY KEY(scope, operation))"""

    def _initialize(self):
        with self._transaction() as db:
            db.execute(self._schema)

    @contextmanager
    def _transaction(self, identity=None) -> Iterator[sqlite3.Connection]:
        with closing(
            sqlite3.connect(self.path, timeout=10, isolation_level=None)
        ) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA synchronous=FULL")
            db.execute("BEGIN IMMEDIATE")
            try:
                yield db
                db.execute("COMMIT")
            except BaseException:
                if db.in_transaction:
                    db.execute("ROLLBACK")
                raise

    def execute(
        self, intent: Intent, arguments: dict, contract: Contract, provider: Provider
    ) -> Decision:
        payload = _canonical(arguments)
        signature = hashlib.sha256(
            _canonical(
                {
                    "tool": intent.tool,
                    "namespace": contract.namespace,
                    "window": float(contract.replay_seconds),
                    "lookup": contract.lookup,
                    "limit": contract.max_writes,
                    "payload": json.loads(payload),
                }
            )
        ).hexdigest()
        identity = (intent.scope, intent.operation)
        with self._transaction(identity) as db:
            row = db.execute(
                "SELECT * FROM fence_v1 WHERE scope=? AND operation=?" + self._lock,
                identity,
            ).fetchone()
            if row is None:
                token = uuid.uuid4().hex
                started = self.clock()
                if not math.isfinite(started):
                    raise ValueError("invalid clock")
                db.execute(
                    "INSERT INTO fence_v1 VALUES(?,?,?,?,?,1,NULL)",
                    (*identity, signature, token, started),
                )
                attempts = 1
            else:
                if row["signature"] != signature:
                    raise IntentConflict(
                        "changed payload, tool or contract for this operation"
                    )
                token, attempts, started = row["token"], row["writes"], row["started"]
                if row["reference"] is not None:
                    return Decision("confirmed", "cached", attempts, row["reference"])

        if row is not None:
            if contract.lookup:
                try:
                    found = provider.lookup(token)
                except (TimeoutError, ConnectionError):
                    return Decision("review", "lookup_unavailable", attempts)
                if found is not None:
                    return self._record(token, found, "reconciled", attempts)
            # A missing record can also mean a stale read or an in-flight write.
            with self._transaction() as db:
                current = db.execute(
                    "SELECT * FROM fence_v1 WHERE token=?" + self._lock, (token,)
                ).fetchone()
                attempts = current["writes"]
                if current["reference"] is not None:
                    return Decision(
                        "confirmed", "cached", attempts, current["reference"]
                    )
                if not contract.replay_seconds:
                    return Decision("review", "no_deduplication", attempts)
                if attempts >= contract.max_writes:
                    return Decision("review", "budget_exhausted", attempts)
                if not 0 <= self.clock() - started < contract.replay_seconds:
                    return Decision("review", "outside_window", attempts)
                db.execute(
                    "UPDATE fence_v1 SET writes=writes+1 WHERE token=?",
                    (token,),
                )
                attempts += 1

        # Reservation already committed. Even a process death here leaves a durable token.
        if (
            contract.replay_seconds
            and not 0 <= self.clock() - started < contract.replay_seconds
        ):
            return Decision("review", "outside_window", attempts)
        try:
            receipt = provider.write(token, payload)
        except (TimeoutError, ConnectionError):
            return Decision("review", "unknown_outcome", attempts)
        return self._record(
            token, receipt, "written" if attempts == 1 else "replayed", attempts
        )

    def _record(self, token, receipt, reason, attempts):
        if (
            not isinstance(receipt, Receipt)
            or receipt.key != token
            or not isinstance(receipt.reference, str)
            or not receipt.reference.strip()
        ):
            return Decision("review", "invalid_receipt", attempts)
        with self._transaction() as db:
            db.execute(
                "UPDATE fence_v1 SET reference=? WHERE token=? AND reference IS NULL",
                (receipt.reference, token),
            )
            row = db.execute(
                "SELECT reference,writes FROM fence_v1 WHERE token=?" + self._lock,
                (token,),
            ).fetchone()
            if row["reference"] != receipt.reference:
                raise IntentConflict("provider returned inconsistent references")
            return Decision("confirmed", reason, row["writes"], row["reference"])
