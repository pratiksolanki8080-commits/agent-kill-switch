"""
Demo: agent tries to keep spending. Kill Switch stops it.

    python -m killswitch.demo
"""

from __future__ import annotations

import random
import time

from killswitch import Guard, KillSwitchTriggered


def fake_paid_call(cost_usd: float) -> str:
    time.sleep(0.12)
    return f"ok (${cost_usd:.4f})"


def main() -> None:
    # One line to set hard ceilings
    guard = Guard.simple(
        budget_usd=3.00,
        minutes=2,
        tools=["search", "browse", "calculate"],
        max_retries=5,
    )

    print("Agent Kill Switch — live demo")
    print("=" * 48)
    print(f"  hard budget : ${guard.budget.limit_usd:.2f}")
    print(f"  time limit  : {guard.time.minutes} min")
    print(f"  allowed     : {sorted(guard.tools.tools)}")
    print("=" * 48)
    print()

    step = 0
    while True:
        step += 1
        cost = round(random.uniform(0.45, 1.15), 4)
        tool = "search" if step % 2 else "browse"

        print(f"step {step:>2}  request {tool:<8} ~${cost:.4f}  ", end="", flush=True)

        try:
            with guard.step(tool, estimated_cost_usd=cost) as ctx:
                fake_paid_call(cost)
                ctx.record_cost(cost)
            st = guard.status()
            print(f"ok   spent ${st['spent_usd']:.4f} / ${st['limit_usd']:.2f}")
        except KillSwitchTriggered as e:
            print("KILLED")
            print()
            print("-" * 48)
            print("KILL SWITCH TRIGGERED")
            print(f"  kind    : {e.kind}")
            print(f"  reason  : {e.reason}")
            print(f"  spent   : ${e.spent_usd:.4f}")
            if e.limit_usd is not None:
                print(f"  limit   : ${e.limit_usd:.4f}")
            if e.tool:
                print(f"  tool    : {e.tool}")
            print("-" * 48)
            print()
            print("The model wanted to continue.")
            print("The ceiling said no.")
            return


if __name__ == "__main__":
    main()
