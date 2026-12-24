# ReplayFence · Did the booking happen?

A booking server saves seat 14A. The connection closes before the client sees the confirmation. The agent tries again with a different function call ID. Should the application send another POST?

**The first request may still be running.** Even an empty lookup can mislead you. ReplayFence keeps a durable identity for one authorized business action and uses the provider's documented guarantees to decide when to retry. It can return an explicit `review` outcome.

## Reproduce the experiment

From the repository root with Python 3.10 or newer, run these commands. No API key, GPU or external service is required.

```sh
python -m replayfence.demo
python -m replayfence.bench --html ReplayFence.html --json matrix.json
```

The demo starts a temporary loopback HTTP service. It drops the first reply after saving the booking. Three simulated function calls reopen the same SQLite journal. Expect one POST, one GET and one booking. The second call recovers the receipt and the third reads it locally.

Open **ReplayFence.html** in a browser. Try a late commit with lookup alone, a one-second delay and the lookup-and-retry baseline. The lookup returns nothing. A second write succeeds. At second two the original request commits too. Switch provider support to key plus lookup and watch the same key collapse both writes into one.

![Two policies after a lost booking reply](dashboard.png)

## What the ledger shows

Each row covers the same 72 equally weighted cases. These are deterministic simulations of policies. No language model was evaluated.

| Policy | Confirmed once | Duplicate | Missing | One without confirmation | Writes | Reads |
|---|---:|---:|---:|---:|---:|---:|
| Never retry | 12 | 0 | 24 | 36 | 72 | 0 |
| Fresh key | 24 | 36 | 12 | 0 | 132 | 0 |
| Reuse key | 36 | 24 | 12 | 0 | 132 | 0 |
| Lookup then retry | 46 | 14 | 12 | 0 | 112 | 30 |
| ReplayFence | 38 | 0 | 20 | 14 | 86 | 30 |

ReplayFence confirmed 26 more cases than stopping after every error. Compared with lookup then retry, it had 14 fewer duplicate cases and eight fewer confirmed cases. **34 cases still needed review**. The audit found zero bookings in 20 of them and one in 14. The client cannot reliably tell those groups apart. A permanent outage accounts for 12 missing cases in every row.

[The simulator](../replayfence/bench.py) crosses six conditions (healthy, failure before commit, lost reply, commit at second two, read hidden until second five, outage) with four provider capabilities (neither, exact lookup, atomic keys, both) and three retry delays (1, 6, 12 seconds). At most one follow-up occurs. The lookup baseline reuses the key if no match is visible or lookup is unsupported. Keys deduplicate at commit for ten seconds. Exact records remain searchable after key expiry. ReplayFence allows eight seconds from reservation. At second 20 the independent ledger counts effects, including late ones. Confirmation requires exactly one effect and its matching receipt. The grid deliberately repeats some identical healthy paths. Its frequencies cannot predict production traffic.

## Integrating a tool

```python
from replayfence import Contract, Fence, Intent

def reserve(provider, account_id, order_id, validated_args):
    intent = Intent(account_id, order_id, "reserve_seat")
    contract = Contract("booking/account-7/v1", lookup=True)
    return Fence("bookings.sqlite").execute(intent, validated_args, contract, provider)
```

1. Authorize and validate each request in trusted application code. Persist one operation ID per approved action across turns, restarts and workers. Use distinct IDs for two intentional identical bookings. Never let model output select the tenant, contract or operation ID. [The Responses adapter](../replayfence/responses.py) uses the call ID only to route the output.
2. Implement [Provider](../replayfence/engine.py). Send the supplied token with the **first** write and the same canonical JSON bytes on replay. Disable hidden SDK retries. Return a verified `Receipt(key, reference)` for a committed action. Exact lookup must match that token in the correct account. Counts and fuzzy searches are insufficient. Translate ambiguous transport failures into TimeoutError or ConnectionError. Other exceptions propagate with the reservation intact.
3. Leave replay_seconds at zero unless the provider atomically deduplicates concurrent requests. Subtract conservative bounds for scheduling, clock error, transport and commit delays from documented retention. If those bounds are unknown, leave replay disabled. An expired key can create a new booking.
4. On review, show the uncertainty. Re-enter with the same intent for a later lookup or bounded replay. Escalate unresolved work to an operator who can inspect the provider ledger. Never silently create a replacement ID. Changed tool, arguments or contract raise IntentConflict. Attempts count reservations, including crashes before send.

### Failure boundary

The journal serializes reservations with SQLite BEGIN IMMEDIATE and releases the transaction before network I/O. A crash can leave a reserved operation that never reached the provider. A missing local receipt cannot prove remote failure. See [tests](../tests/test_fence.py) for a hard process exit after an independent database commit and 16 concurrent callers.

With SQLite, all workers must share one durable local file on one host. For multiple hosts, see the [PostgreSQL and framework guide](integrations.md). Protect that file and its backups. The journal retains scope, operation, token, timestamps, attempt count, a signature of the request and the provider reference indefinitely. It provides no encryption. A stale backup, lost journal, unbounded delayed packet, clock jump or incorrect provider contract can defeat these assumptions. This prototype offers no distributed exactly-once guarantee. The existing budget guard is independent. Apply authorization and spending limits separately.

## Research and prior work

- [LIMBO](https://arxiv.org/abs/2609.29095) examines model, harness and service behavior under faults. Its late commits motivate auditing effects after the client stops.
- [SafeRetry-Bench](https://arxiv.org/abs/2612.22975) reports that 95% of runs with duplicates ended in reported success. That motivates showing the service ledger alongside client confirmations. This smaller experiment is independent of both papers.
- [AWS Builders' Library](https://aws.amazon.com/builders-library/making-retries-safe-with-idempotent-APIs/) describes caller intent and delayed requests. [AWS Powertools](https://docs.aws.amazon.com/powertools/python/latest/utilities/idempotency/) already offers persistent idempotency records. ReplayFence focuses on making the downstream uncertainty and the cost of declining retries visible.
- [Stripe's contract](https://docs.stripe.com/api/idempotent_requests) illustrates finite key retention and cached failures. The simulator's ten seconds are fictional. [MCP annotations](https://blog.modelcontextprotocol.io/posts/2026-03-16-tool-annotations/) alone cannot establish the required guarantees.

**Next experiment** — use an independent sandbox service with randomized delays, two worker processes and hidden retries disabled. Compare unresolved cases, duplicates, recovery latency and provider calls against the same baselines. Include delays longer than key retention to measure where the contract breaks.
