<div align="center">

# Agent Kill Switch

**A Python guard for explicit AI-agent spend, time, permission, and retry limits.**

[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB?style=flat-square&logo=python&logoColor=white)]()
[![Tests](https://img.shields.io/badge/Tests-pytest-0A9EDC?style=flat-square&logo=pytest&logoColor=white)]()
[![License: MIT](https://img.shields.io/badge/License-MIT-blue?style=flat-square)](LICENSE)

*The model proposes. The guard enforces the configured limits.*

</div>

## Overview

Agent Kill Switch is a small Python library that wraps individual agent/tool steps in explicit limits. It is designed to keep basic control policy in application code rather than relying on an LLM prompt to obey a budget or permission boundary.

## What if a booking succeeds and the reply disappears?

A retry budget can allow a second booking. [ReplayFence](lab/README.md) is a standalone experiment that records the intended action before sending it, then checks what the provider can safely repeat. The existing guard works independently.

Run `python -m replayfence.demo` from this checkout to drop a real local HTTP response. [Explore the 360 simulated runs](lab/README.md#reproduce-the-experiment) to see when retries help and when they duplicate work.

[![ReplayFence compares two retry policies against the booking ledger](lab/dashboard.png)](lab/README.md)

[Replay a lost booking across MCP and LangChain](lab/integrations.md#recover-across-a-real-mcp-restart) · [PostgreSQL setup](lab/integrations.md#shared-journal) · [Paired retry leaderboard](lab/models.md#paired-leaderboard)

## What it enforces

| Guard | Behavior |
|---|---|
| Spend | Tracks cost in integer micro-USD and rejects an estimated step that would exceed the configured ceiling. |
| Time | Checks a monotonic-clock deadline before a step begins. |
| Permissions | Rejects tool names outside a configured allow-list. |
| Retries | Enforces a maximum number of attempted steps per tool name. |
| Fail-closed estimate | Charges the estimated cost when a step exits without an explicit actual-cost record. |

## Quick start

```bash
git clone https://github.com/pratiksolanki8080-commits/agent-kill-switch
cd agent-kill-switch
python -m venv .venv

# Windows
.venv\Scripts\activate

# macOS / Linux
source .venv/bin/activate

pip install -e ".[dev]"
python -m killswitch.demo
```

## Example

```python
from killswitch import Guard, KillSwitchTriggered

guard = Guard.simple(
    budget_usd=5.0,
    minutes=10,
    tools=["search", "read_file"],
    max_retries=3,
)

try:
    with guard.step("search", estimated_cost_usd=0.02) as ctx:
        result = do_search()
        ctx.record_cost(actual_usd=0.018)
except KillSwitchTriggered as exc:
    print(exc.kind, exc.reason)
```

## Design choices

- Integer micro-USD accounting avoids floating-point arithmetic for the internal budget ledger.
- Preflight checks happen before the guarded step.
- Tool permissions are explicit when an allow-list is supplied.
- The context manager applies the estimated cost if the caller omits an actual-cost record.
- Kill reasons are classified as `budget`, `time`, `permission`, or `retries`.

## Tests

The repository includes pytest coverage for budget rejection, permission denial, retry limits, single-charge behavior, fail-closed estimates, and status output.

Run:

```bash
pytest
```

## Scope and limitations

This library is a guard component, not a complete agent framework or operating-system security boundary.

- It enforces checks only when application code routes tool execution through the guard.
- It cannot prevent a separate process or unwrapped code path from making calls.
- Time limits are checked before a step starts; a long-running step is not forcibly interrupted.
- Spend enforcement relies on the caller to provide accurate estimates and actual costs.
- Empty or omitted tool allow-lists permit all tool names; provide an explicit list to restrict them.

## Roadmap

- Add async context-manager support.
- Add integration examples for common agent frameworks.
- Add property-based tests for budget boundary conditions.
- Add structured audit events and optional persistence.

## Author

**Pratik Solanki** · [GitHub](https://github.com/pratiksolanki8080-commits) · [Email](mailto:pratiksolanki8080@gmail.com)

