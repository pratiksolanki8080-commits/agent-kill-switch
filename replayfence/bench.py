"""Deterministic fault matrix. All effects are fictional bookings in memory."""

from __future__ import annotations

import argparse
import json
import tempfile
from collections import Counter
from itertools import product
from pathlib import Path

from .engine import Contract, Fence, Intent, Receipt

FAULTS = (
    "healthy",
    "before_commit",
    "lost_reply",
    "late_commit",
    "stale_read",
    "outage",
)
CONTRACTS = ("plain", "lookup", "key", "key+lookup")
DELAYS = (1, 6, 12)
POLICIES = ("never_retry", "fresh_key", "reuse_key", "lookup_retry", "replayfence")
ARGS = {"seat": "14A"}
BODY = b'{"seat":"14A"}'


class BookingService:
    """Virtual clock. A key, when supported, is atomic at commit and retained for 10s."""

    def __init__(self, fault, capability):
        self.fault = fault
        self.contract = Contract(
            "booking-v1", 8 if "key" in capability else 0, "lookup" in capability
        )
        self.now = 0
        self.writes = 0
        self.reads = 0
        self.pending = None
        self.effects = []
        self.keys = {}
        self.trace = []

    def event(self, detail):
        self.trace.append([self.now, detail])

    def advance(self, t):
        if self.pending and t >= 2:
            self.now = 2
            self.commit(self.pending)
            self.pending = None
        self.now = t

    def commit(self, key):
        if self.contract.replay_seconds and key in self.keys:
            timestamp, prior = self.keys[key]
            if self.now - timestamp < 10:
                self.event("Provider returned existing " + prior.reference)
                return prior
            self.event("Provider key expired")
        receipt = Receipt(key, f"B{len(self.effects) + 1}")
        self.effects.append(receipt)
        self.keys[key] = self.now, receipt
        self.event("Provider committed " + receipt.reference)
        return receipt

    def write(self, key, payload):
        assert payload == BODY
        self.writes += 1
        if self.writes == 1:
            self.first_key = key
        self.event("Send with key " + ("A" if key == self.first_key else "B"))
        if self.fault == "outage" or (
            self.writes == 1 and self.fault == "before_commit"
        ):
            self.event("Connection lost before commit")
            raise ConnectionError
        if self.writes == 1 and self.fault == "late_commit":
            self.pending = key
            self.event("Timeout with write still in flight")
            raise TimeoutError
        receipt = self.commit(key)
        if self.writes == 1 and self.fault in ("lost_reply", "stale_read"):
            self.event("Reply lost after commit")
            raise TimeoutError
        return receipt

    def lookup(self, key):
        assert self.contract.lookup
        self.reads += 1
        if self.fault == "outage":
            self.event("Lookup unavailable")
            raise ConnectionError
        if key in self.keys and not (self.fault == "stale_read" and self.now < 5):
            self.event("Exact record found")
            return self.keys[key][1]
        self.event("No visible record")
        return None


def baseline(service, policy, retry):
    try:
        if retry and policy == "lookup_retry" and service.contract.lookup:
            found = service.lookup("A")
            if found:
                return found.reference
        return service.write(
            "B" if retry and policy == "fresh_key" else "A", BODY
        ).reference
    except (TimeoutError, ConnectionError):
        return None


def run_case(fault, capability, delay, policy, path, operation):
    service = BookingService(fault, capability)
    intent = Intent("demo", operation, "book")

    def invoke(retry):
        if policy != "replayfence":
            return baseline(service, policy, retry)
        result = Fence(path, lambda: service.now).execute(
            intent, ARGS, service.contract, service
        )
        service.event("Journal: " + result.reason)
        return result.reference

    reference = invoke(False)
    if not reference and policy != "never_retry":
        service.advance(delay)
        reference = invoke(True)
    service.event("Client: " + ("confirmed " + reference if reference else "review"))
    service.advance(20)  # include commits that arrive after the caller gives up
    effects = len(service.effects)
    if effects > 1:
        outcome = "duplicate"
    elif not effects:
        outcome = "missing"
    elif reference == service.effects[0].reference:
        outcome = "confirmed"
    else:
        outcome = "unconfirmed"
    return {
        "fault": fault,
        "contract": capability,
        "delay": delay,
        "policy": policy,
        "outcome": outcome,
        "writes": service.writes,
        "reads": service.reads,
        "effects": effects,
        "reported": bool(reference),
        "trace": service.trace,
    }


def benchmark():
    with tempfile.TemporaryDirectory() as tmp:
        cases = [
            run_case(*case, Path(tmp) / "book.sqlite", str(i))
            for i, case in enumerate(product(FAULTS, CONTRACTS, DELAYS, POLICIES))
        ]
    summary = {}
    for policy in POLICIES:
        rows = [c for c in cases if c["policy"] == policy]
        totals = Counter(c["outcome"] for c in rows)
        summary[policy] = {
            k: totals[k] for k in ("confirmed", "duplicate", "missing", "unconfirmed")
        }
        summary[policy].update(
            cases=len(rows),
            writes=sum(c["writes"] for c in rows),
            reads=sum(c["reads"] for c in rows),
        )
    return {"summary": summary, "cases": cases}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", type=Path)
    parser.add_argument("--html", type=Path)
    args = parser.parse_args()
    result = benchmark()
    print(json.dumps(result["summary"], indent=2))
    if args.json:
        args.json.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    if args.html:
        template = (
            Path(__file__).with_name("dashboard.html").read_text(encoding="utf-8")
        )
        args.html.write_text(
            template.replace("__REPORT__", json.dumps(result)), encoding="utf-8"
        )


if __name__ == "__main__":
    main()
