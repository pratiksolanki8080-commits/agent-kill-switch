<div align="center">

# Agent Kill Switch

**Hard money · time · permission ceilings for AI agents**

The model is not allowed to negotiate.

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Status](https://img.shields.io/badge/status-v0.1%20ambitious-brightgreen)]()

</div>

---

### The problem everyone is quietly living with

Agents are getting longer horizons. Bills are getting longer too.

- Soft budgets in the system prompt → ignored under pressure
- “Please don’t spend more than $X” → the model spends more than $X
- Infinite tool retries on 429s / 500s → $40 becomes $4,000 overnight
- No hard stop when the agent starts doing something you never authorized

Frameworks keep making agents *smarter*.  
Almost nobody is making the **ceiling** non-negotiable.

**Agent Kill Switch** is that ceiling.

---

### What it does

| Ceiling | Behavior |
|---------|----------|
| **Money** | Integer micro-USD budget. Runtime refuses the next paid call when the limit is hit. |
| **Time** | Wall-clock deadline. Agent is terminated when the clock expires. |
| **Permissions** | Explicit allow-list of tools / domains / actions. Everything else is denied. |
| **Retries** | Hard max attempts per tool. No silent infinite loops. |

The LLM never sees the decision.  
The runtime kills the run. Period.

---

### 30-second mental model

```
┌─────────────────────────────────────────┐
│              Your Agent Loop            │
│   plan → tool → observe → plan → ...    │
└──────────────────┬──────────────────────┘
                   │ every external action
                   ▼
┌─────────────────────────────────────────┐
│           AGENT KILL SWITCH             │
│  Budget Guard · Time Guard · Permission │
│  if any guard trips → KILL              │
└─────────────────────────────────────────┘
```

---

### Why this can get attention

Most “agent safety” work is soft (prompts, classifiers, post-hoc logs).  
This is **preemptive and mechanical**.

The demo people will share:

> “Watch an agent try to spend $50.  
> Kill Switch stops it at $3.47 and prints the exact reason.”

Concrete. Emotional. Easy to post.

---

### Quick start

```bash
git clone https://github.com/pratiksolanki8080-commits/agent-kill-switch
cd agent-kill-switch
pip install -e .

# Run the demo — agent tries to overspend and gets killed
python -m killswitch.demo
```

```python
from killswitch import Guard, Budget, TimeLimit, AllowList

guard = Guard(
    budget=Budget.from_usd(5.00),
    time=TimeLimit(minutes=10),
    tools=AllowList(["search", "read_file", "calculate"]),
)

with guard.step("search", estimated_cost_usd=0.02) as ctx:
    result = do_search(...)
    ctx.record_cost(actual_usd=0.018)

# Guard raises KillSwitchTriggered when any limit is hit
```

---

### Design principles

1. **Hard > soft** — the model cannot talk its way past the limit  
2. **Integer money** — no floating-point surprises  
3. **Fail closed** — when in doubt, kill  
4. **Tiny surface** — one Guard object, clear errors  
5. **Demo-first** — if you can’t show the kill in 20 seconds, the idea is too abstract

---

### Roadmap

**v0.1**
- [x] Problem + architecture
- [x] Core Guard (Budget + Time + Permission)
- [x] Deterministic overspend demo
- [ ] Polish + tests

**v0.2**
- [ ] Provider wrappers (OpenAI / Anthropic style)
- [ ] Structured kill reasons + audit log
- [ ] CLI runner

**v0.3**
- [ ] Rust core + bindings
- [ ] Idempotency so killed runs don’t double-charge
- [ ] Drop-in examples for popular agent frameworks

---

### This is not

- Another full agent framework
- A prompt library
- A “be careful” checklist

It is a **mechanical circuit breaker** for agent spend, time, and authority.

---

<div align="center">

**Built by Pratik Solanki**  
AI systems · Agent infrastructure · Open to internships

**The model proposes. The Kill Switch disposes.**

</div>
