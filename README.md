<div align="center">

# Agent Kill Switch

**Hard money · time · permission ceilings for AI agents**

The model is not allowed to negotiate.

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10+-blue.svg)]()

</div>

---

### Install + demo (30 seconds)

```bash
git clone https://github.com/pratiksolanki8080-commits/agent-kill-switch
cd agent-kill-switch
pip install -e ".[dev]"

python -m killswitch.demo
```

You will see an agent keep spending until the hard $3 ceiling hits → **KILLED** with the exact reason.

```bash
pytest -q   # optional
```

---

### Use in your code (one object)

```python
from killswitch import Guard, KillSwitchTriggered

guard = Guard.simple(
    budget_usd=5.0,
    minutes=10,
    tools=["search", "read_file", "calculate"],
)

try:
    with guard.step("search", estimated_cost_usd=0.02) as ctx:
        result = do_search(...)
        ctx.record_cost(actual_usd=0.018)
except KillSwitchTriggered as e:
    print(e.kind, e.reason)   # budget | time | permission | retries
    # stop the agent here
```

That’s the whole API most people need.

---

### What it enforces

| Ceiling | Behavior |
|---------|----------|
| **Money** | Integer micro-USD. Refuses the next paid step when the limit would break. |
| **Time** | Wall-clock deadline. |
| **Permissions** | Tool allow-list. Anything else is denied. |
| **Retries** | Hard max attempts per tool name. |

Fail-closed: if you forget `record_cost`, the estimate is charged anyway.  
The LLM never votes on whether to continue.

---

### Why this exists

Soft budgets in prompts get ignored.  
Infinite retries turn a $40 run into a $4,000 bill.  
Frameworks optimise capability; almost nobody ships a **mechanical ceiling**.

Kill Switch is that ceiling: small, strict, demo-first.

---

### Design rules

1. Hard > soft  
2. Integer money  
3. Fail closed  
4. Tiny surface (`Guard.simple` + `step`)  
5. Clear kill reasons (`budget` / `time` / `permission` / `retries`)

---

### Status

- [x] `Guard.simple` one-liner API  
- [x] Budget / time / permission / retries  
- [x] Fail-closed cost accounting  
- [x] Brutal terminal demo  
- [x] Unit tests  
- [ ] OpenAI-style wrapper helper  
- [ ] CLI: `killswitch run --budget 5 -- cmd`  
- [ ] PyPI release  

---

### Not this

Not a full agent framework.  
Not a prompt pack.  
Not a “please be careful” checklist.

A **circuit breaker** for spend, time, and authority.

---

<div align="center">

**Pratik Solanki** · AI systems · Agent infrastructure · Open to internships

**The model proposes. The Kill Switch disposes.**

</div>
