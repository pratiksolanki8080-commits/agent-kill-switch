import asyncio
import os
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from uuid import uuid4

import pytest

from replayfence import Contract, Fence, Intent, Receipt
from replayfence.bench import ARGS, BookingService
from replayfence.frameworks import langchain_tool, mcp_server


def test_frameworks_share_intent(tmp_path):
    pytest.importorskip("langchain_core")
    pytest.importorskip("mcp")
    service = BookingService("lost_reply", "lookup")
    args = ARGS.copy()
    params = (
        Fence(tmp_path / "journal"),
        Intent("user", "one", "book"),
        args,
        service.contract,
        service,
    )
    tool = langchain_tool(*params)
    server = mcp_server(*params)
    args["seat"] = "1A"
    assert tool.invoke({})["reason"] == "unknown_outcome"

    async def recover():
        tools = await server.list_tools()
        assert tools[0].name == "book"
        assert not tools[0].inputSchema["properties"]
        return await server.call_tool("book", {})

    result = asyncio.run(recover())
    assert "reconciled" in str(result)
    assert tool.invoke({})["reason"] == "cached"
    assert service.writes == service.reads == 1


class Worker:
    def write(self, key, body):
        return Receipt(key, "booking")


def dispatch(op):
    from replayfence.postgres import PostgresFence

    journal = PostgresFence(os.environ["RF_TEST_DSN"])
    return journal.execute(
        Intent("workers", op, "book"), ARGS, Contract("plain"), Worker()
    ).reason


@pytest.mark.skipif(not os.getenv("RF_TEST_DSN"), reason="requires isolated PostgreSQL")
def test_postgres_workers():
    from replayfence.postgres import PostgresFence

    op = uuid4().hex
    with ProcessPoolExecutor(4, mp_context=get_context("spawn")) as pool:
        reasons = list(pool.map(dispatch, [op] * 12))
    assert reasons.count("written") == 1
    assert dispatch(op) == "cached"
    journal = PostgresFence(os.environ["RF_TEST_DSN"])
    service = BookingService("lost_reply", "key")
    action = Intent("keyed", op, "book")
    contract = Contract("key", 60)
    assert journal.execute(action, ARGS, contract, service).reason == "unknown_outcome"
    assert journal.execute(action, ARGS, contract, service).reason == "replayed"
    assert len(service.effects) == 1


def test_reproduce_model_results():
    import json
    from pathlib import Path

    from replayfence.evaluate import evaluate

    files = list((Path(__file__).resolve().parents[1] / "lab/results").glob("*.json"))
    assert files
    for path in files:
        record = json.loads(path.read_text(encoding="utf-8"))
        assert len(record["choices"]) == 288
        answers = iter(record["choices"])
        replay = evaluate(lambda question, seq=answers: next(seq))
        assert replay["outcomes"] == record["outcomes"]
        assert sum(replay["outcomes"].values()) == 1440


@pytest.mark.parametrize("stale", [False, True])
def test_stdio_handoff(stale):
    pytest.importorskip("langchain_core")
    pytest.importorskip("mcp")
    from replayfence.handoff import handoff

    report = asyncio.run(handoff(stale_once=stale))
    assert report["bookings"] == 1
    assert report["http"] == ["POST", "GET"] + (["GET"] if stale else [])
    first, second, last = report["actions"]
    assert first == {
        "state": "review",
        "reason": "unknown_outcome",
        "attempts": 1,
        "reference": None,
    }
    assert second["reason"] == ("no_deduplication" if stale else "reconciled")
    assert second["reference"] == (None if stale else "booking-1")
    assert last == {
        "state": "confirmed",
        "reason": "reconciled" if stale else "cached",
        "attempts": 1,
        "reference": "booking-1",
    }


def _remote_worker(op, port):
    from replayfence.demo import LocalBookings
    from replayfence.postgres import PostgresFence

    journal = PostgresFence(os.environ["RF_TEST_DSN"])
    return journal.execute(
        Intent("http-workers", op, "book"),
        ARGS,
        Contract("lookup-only", lookup=True),
        LocalBookings(port),
    )


@pytest.mark.skipif(not os.getenv("RF_TEST_DSN"), reason="requires isolated PostgreSQL")
def test_postgres_recovery_with_delayed_visibility():
    from replayfence.demo import booking_service

    op = uuid4().hex
    with booking_service(stale_once=True) as (service, requests, rows):
        # Simulate a worker disappearing after its reply is lost. All later
        # requests start only after the first write is visible in the ledger.
        assert _remote_worker(op, service.port).reason == "unknown_outcome"
        with ProcessPoolExecutor(4, mp_context=get_context("spawn")) as pool:
            futures = [pool.submit(_remote_worker, op, service.port) for _ in range(12)]
            results = [f.result(timeout=30) for f in futures]
        assert any(r.reason == "reconciled" for r in results)
        assert all(
            r.attempts == 1 and r.reference in (None, "booking-1") for r in results
        )
        assert len(rows) == requests.count("POST") == 1
        assert requests.count("GET") >= 2
        before = requests.copy()
        assert _remote_worker(op, service.port).reason == "cached"
        assert requests == before
