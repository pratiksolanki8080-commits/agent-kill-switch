import pytest

from killswitch import Guard, KillSwitchTriggered


def test_budget_kills_before_overspend():
    g = Guard.simple(budget_usd=1.0)
    with g.step("search", estimated_cost_usd=0.6) as ctx:
        ctx.record_cost(0.6)
    with pytest.raises(KillSwitchTriggered) as ei:
        with g.step("search", estimated_cost_usd=0.5):
            pass
    assert ei.value.kind == "budget"


def test_permission_denied():
    g = Guard.simple(budget_usd=10.0, tools=["search"])
    with pytest.raises(KillSwitchTriggered) as ei:
        with g.step("delete_prod"):
            pass
    assert ei.value.kind == "permission"


def test_retries_kill():
    g = Guard.simple(budget_usd=10.0, max_retries=2)
    with g.step("search", estimated_cost_usd=0.0):
        pass
    with g.step("search", estimated_cost_usd=0.0):
        pass
    with pytest.raises(KillSwitchTriggered) as ei:
        with g.step("search", estimated_cost_usd=0.0):
            pass
    assert ei.value.kind == "retries"


def test_record_cost_charges_once():
    g = Guard.simple(budget_usd=5.0)
    with g.step("search", estimated_cost_usd=1.0) as ctx:
        ctx.record_cost(0.4)
        ctx.record_cost(0.4)  # second call ignored
    assert abs(g.budget.spent_usd - 0.4) < 1e-9


def test_fail_closed_charges_estimate():
    g = Guard.simple(budget_usd=5.0)
    with g.step("search", estimated_cost_usd=0.75):
        pass  # forgot record_cost
    assert abs(g.budget.spent_usd - 0.75) < 1e-9


def test_status_shape():
    g = Guard.simple(budget_usd=2.5, minutes=5)
    st = g.status()
    assert st["limit_usd"] == 2.5
    assert st["killed"] is False
    assert st["time_remaining_s"] is not None
