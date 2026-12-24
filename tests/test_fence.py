import sqlite3
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock

import pytest

from replayfence import Contract, Fence, Intent, IntentConflict, Receipt
from replayfence.bench import benchmark
from replayfence.demo import demo
from replayfence.responses import dispatch

ACTION = Intent("tenant", "order", "book")
BODY = {"seat": "14A"}
KEYED = Contract("service", replay_seconds=8)
PLAIN = Contract("service")


def test_http_drop():
    report = demo()
    assert report["bookings"] == 1
    assert report["http"] == ["POST", "GET"]
    assert [a["reason"] for a in report["actions"]] == [
        "unknown_outcome",
        "reconciled",
        "cached",
    ]


@pytest.mark.parametrize("change", ["tool", "args", "endpoint", "ttl", "budget"])
def test_reject_changed_intent_before_io(tmp_path, change):
    service = Mock()
    service.write.side_effect = TimeoutError
    journal = Fence(tmp_path / "f")
    journal.execute(ACTION, BODY, KEYED, service)
    contract = {
        "endpoint": Contract("other", 8),
        "ttl": Contract("service", 7),
        "budget": Contract("service", 8, max_writes=4),
    }.get(change, KEYED)
    with pytest.raises(IntentConflict):
        journal.execute(
            Intent("tenant", "order", "cancel") if change == "tool" else ACTION,
            {} if change == "args" else BODY,
            contract,
            service,
        )
    assert service.write.call_count == 1


def test_isolation_and_order(tmp_path):
    service = Mock()
    service.write.side_effect = lambda k, body: Receipt(k, k)
    f = Fence(tmp_path / "f")

    def issue(intent, args):
        return f.execute(intent, args, PLAIN, service).reference

    a = issue(ACTION, {"a": 1, "b": 2})
    assert issue(ACTION, {"b": 2, "a": 1}) == a
    assert issue(Intent("other", "order", "book"), {"a": 1, "b": 2}) != a
    assert issue(Intent("tenant", "second", "book"), {"a": 1, "b": 2}) != a
    assert service.write.call_count == 3


@pytest.mark.parametrize("now,expected", [(8, 1), (7.99, 2), (-1, 1), (1000, 1)])
def test_window_and_bounded_attempts(tmp_path, now, expected):
    service = Mock()
    service.write.side_effect = TimeoutError
    path = tmp_path / "f"
    for tick in [0, now, now]:
        result = Fence(path, lambda tick=tick: tick).execute(
            ACTION, BODY, KEYED, service
        )
        assert not result.confirmed
    assert service.write.call_count == expected
    assert len({c.args[0] for c in service.write.call_args_list}) == 1


def test_recheck_window_after_reserving(tmp_path):
    ticks = iter([0, 0, 7, 9])
    service = Mock()
    service.write.side_effect = TimeoutError
    journal = Fence(tmp_path / "f", lambda: next(ticks))
    for _ in range(2):
        decision = journal.execute(ACTION, BODY, KEYED, service)
    assert decision.reason == "outside_window"
    assert service.write.call_count == 1


def test_wrong_lookup_key_never_confirms(tmp_path):
    service = Mock()
    service.write.side_effect = TimeoutError
    service.lookup.return_value = Receipt("another", "B9")
    journal = Fence(tmp_path / "f")
    for _ in range(2):
        decision = journal.execute(ACTION, BODY, Contract("api", 12, True), service)
    assert decision.reason == "invalid_receipt"
    assert service.write.call_count == 1


@pytest.mark.parametrize("bad", [{1: True}, {"x": float("nan")}, {"x": (1, 2)}, []])
def test_strict_json(tmp_path, bad):
    with pytest.raises(ValueError):
        Fence(tmp_path / "f").execute(ACTION, bad, PLAIN, Mock())


def test_model_cannot_change_approved_tool(tmp_path):
    with pytest.raises(ValueError):
        dispatch(
            Fence(tmp_path / "f"),
            ACTION,
            {"type": "function_call", "name": "other"},
            PLAIN,
            Mock(),
        )


def test_16_workers_one_unkeyed_send(tmp_path):
    barrier = threading.Barrier(16)
    path = tmp_path / "f"
    service = Mock()
    service.write.side_effect = lambda key, body: Receipt(key, "B1")

    def run(_):
        fence = Fence(path)
        barrier.wait(timeout=10)
        return fence.execute(ACTION, BODY, PLAIN, service)

    with ThreadPoolExecutor(16) as pool:
        results = list(pool.map(run, range(16)))
    assert service.write.call_count == 1
    assert sum(d.reason == "written" for d in results) == 1
    assert Fence(path).execute(ACTION, BODY, PLAIN, service).reference == "B1"


def test_process_dies_between_remote_commit_and_local_record(tmp_path):
    # Independently committed provider file survives an ungraceful process exit.
    script = """
from replayfence import Contract, Intent, Fence
import os,sys,sqlite3
class Service:
    def write(self,key,body):
        with sqlite3.connect(sys.argv[2]) as db:
            db.execute("CREATE TABLE bookings(token TEXT)")
            db.execute("INSERT INTO bookings VALUES(?)",(key,))
        os._exit(42)
Fence(sys.argv[1]).execute(Intent("tenant","order","book"),{"seat":"14A"},
                           Contract("lookup",lookup=True),Service())
"""
    path, remote = tmp_path / "journal", tmp_path / "remote"
    run = subprocess.run(
        [sys.executable, "-c", script, str(path), str(remote)], check=False, timeout=15
    )
    assert run.returncode == 42
    db = sqlite3.connect(remote)
    try:
        service = Mock()

        def lookup(k):
            assert db.execute("SELECT token FROM bookings").fetchall() == [(k,)]
            return Receipt(k, "B1")

        service.lookup.side_effect = lookup
        result = Fence(path).execute(
            ACTION, BODY, Contract("lookup", lookup=True), service
        )
        assert result.reason == "reconciled"
        service.write.assert_not_called()
    finally:
        db.close()
    assert b"14A" not in path.read_bytes()


def test_matrix():
    report = benchmark()
    assert len(report["cases"]) == 360
    assert report["summary"]["replayfence"] == {
        "confirmed": 38,
        "duplicate": 0,
        "missing": 20,
        "unconfirmed": 14,
        "cases": 72,
        "writes": 86,
        "reads": 30,
    }
    assert report["summary"]["lookup_retry"]["duplicate"] == 14
    for row in report["cases"]:
        assert row["effects"] <= row["writes"] <= 2
        if row["policy"] == "replayfence" and row["reported"]:
            assert row["effects"] == 1
