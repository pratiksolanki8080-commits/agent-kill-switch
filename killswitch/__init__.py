"""Agent Kill Switch — hard ceilings the model cannot negotiate."""

from .guard import Guard, Budget, TimeLimit, AllowList, KillSwitchTriggered

__all__ = ["Guard", "Budget", "TimeLimit", "AllowList", "KillSwitchTriggered"]
__version__ = "0.1.0"
