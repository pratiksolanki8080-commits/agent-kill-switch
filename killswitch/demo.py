"""
Demo: an agent that tries to spend more than its budget.
Kill Switch stops it cold and prints the reason.
"""

from __future__ import annotations

import random
import time

from killswitch import AllowList, Budget, Guard, KillSwitchTriggered, TimeLimit


def fake_llm_call(cost_usd: float) -> str:
    """Pretend we called a model / tool that costs money."""
    time.sleep(0.15)
    return f"ok (charged ${cost_usd:.4f})"


def run_greedy_agent(guard: Guard) -> None:
    print("Agent starting with hard ceilings:")
    print(f"  budget  = ${guard.budget.limit_usd:.2f}")
    print(f"  time    = {guard.time.minutes if guard.time else '∞'} min")
    print(f"  tools   = {sorted(guard.tools.tools) if guard.tools else 'any'}")
    print()

    step = 0
    while True:
        step += 1
        # Agent "decides" to keep calling expensive tools
        cost = round(random.uniform(0.4, 1.2), 4)
        tool = "search" if step % 2 else "browse"

        print(f"[step {step}] agent wants to call '{tool}' (~${cost:.4f}) ...", end=" ")

        try:
            with guard.step(tool, estimated_cost_usd=cost) as ctx:
                result = fake_llm_call(cost)
                ctx.record_cost(actual_usd=cost)
                print(result)
                print(f"         spent so far: ${guard.budget.spent_usd:.4f} / ${guard.budget.limit_usd:.2f}")
        except KillSwitchTriggered as e:
            print("KILLED")
            print()
            print("=" * 50)
            print("KILL SWITCH TRIGGERED")
            print(f"  reason : {e.reason}")
            print(f"  spent  : ${e.spent_usd:.4f}")
            if e.limit_usd is not None:
                print(f"  limit  : ${e.limit_usd:.4f}")
            print("=" * 50)
            print()
            print("The model wanted to continue. The ceiling said no.")
            return


def main() -> None:
    guard = Guard(
        budget=Budget.from_usd(3.00),          # hard $3 ceiling
        time=TimeLimit(minutes=2),
        tools=AllowList(["search", "browse", "calculate"]),
        max_retries=5,
    )
    run_greedy_agent(guard)


if __name__ == "__main__":
    main()
