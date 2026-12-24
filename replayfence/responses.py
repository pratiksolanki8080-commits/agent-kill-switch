"""A minimal Responses API function call adapter. No model credentials needed."""

import json
from dataclasses import asdict

from .engine import Contract, Fence, Intent, Provider


def dispatch(
    fence: Fence, intent: Intent, call: dict, contract: Contract, provider: Provider
) -> dict:
    """The application supplies a pre-authorized intent and validates tool parameters."""
    if call.get("type") != "function_call" or call.get("name") != intent.tool:
        raise ValueError("unexpected tool")
    if not isinstance(call.get("call_id"), str) or not call["call_id"].strip():
        raise ValueError("missing call ID")
    result = fence.execute(intent, json.loads(call["arguments"]), contract, provider)
    return {
        "type": "function_call_output",
        "call_id": call["call_id"],
        "output": json.dumps(asdict(result)),
    }
