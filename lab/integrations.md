# Run an approved action across workers

Install only the extras you need. The base package still uses the standard library.

```sh
python -m pip install ".[frameworks,postgres,dev]"
docker compose up --build --exit-code-from tests
docker compose down -v
```

The Compose project starts an isolated, disposable PostgreSQL service and a test container. Use it for local testing only. The fixture password is public. No port is published. The integration test spawns four processes against one database. Twelve concurrent submissions for one unkeyed action should produce one dispatch. A separate keyed booking loses its reply and recovers through bounded replay.

## Private tool sessions

This example runs entirely against the fictional in-memory service. Run from the repository root.

```python
import asyncio
from tempfile import TemporaryDirectory
from pathlib import Path

from replayfence import Fence, Intent
from replayfence.bench import BookingService
from replayfence.frameworks import langchain_tool, mcp_server

with TemporaryDirectory() as tmp:
    service = BookingService("lost_reply", "lookup")
    params = (
        Fence(Path(tmp) / "lab.sqlite"), Intent("demo", "order-37", "book"),
        {"seat": "14A"}, service.contract, service
    )
    tool = langchain_tool(*params)
    server = mcp_server(*params)
    print(tool.invoke({}))  # review
    print(asyncio.run(server.call_tool("book", {})))  # recovered
    print(tool.invoke({}))  # cached
    assert service.writes == 1
```

For a private stdio MCP process, call `server.run(transport="stdio")` from your own entry point instead of invoking the tools in the example. Reserve stdout for MCP. Authorize the user and validate arguments before constructing the server. Bind one instance per approved action and discard it when authorization expires. The tools expose no editable arguments. Never share a bound instance across users. The service in this example forgets its data on process exit.

## Shared journal

Replace the SQLite instance with `PostgresFence(os.environ["RF_DSN"])` from `replayfence.postgres`. Connect every worker to the same writable primary in a dedicated trusted schema. Use verified TLS for remote connections. The role needs schema creation rights for the first table setup and access to its rows. Existing SQLite histories stay separate. Drain or reconcile pending operations before switching stores.

The first reservation uses a transaction-scoped advisory lock on the scope and operation to handle concurrent inserts. Row locks serialize subsequent reservations. Database time determines replay eligibility. All transactions end before provider I/O. The implementation opens short-lived connections, including a separate clock query, so provision capacity for two connections per active operation. Database errors propagate. Keep the original identity when reconnecting. Failover that loses committed rows or a provider that violates its contract can still duplicate actions.

To run against your own isolated test database set RF_TEST_DSN, then run `python -m pytest -q`. The test creates persistent sample records. Never point this variable at production.
