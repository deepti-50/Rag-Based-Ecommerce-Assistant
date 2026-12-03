"""
"Are you sure?" that the model cannot skip.

place_order and cancel_order are two-step. Step 1 stores a pending action in Redis (with the id of the
chat request it happened in) and returns a summary. Step 2 only goes through if
  - the same action with the same details is pending,
  - it was requested in an EARLIER chat request (so the customer sent a new message in between), and
  - nobody has used it already (it is claimed atomically, exactly once).

So even if the model is tricked (a malicious review, a clever prompt) into calling the tool twice in a
row, the second call is refused until the real customer answers. Fail-closed: any doubt = ask again.
"""
import json

from app.core.redis_service import redis_client

PENDING_TTL_SECONDS = 600


def _key(user_id) -> str:
    return f"pending_action:{user_id}"


async def request_confirmation(user_id, action: str, details: dict, turn_id: str) -> None:
    await redis_client.set(
        _key(user_id), json.dumps({"action": action, "details": details, "turn_id": turn_id}, sort_keys=True),
        ex=PENDING_TTL_SECONDS,
    )


async def consume_confirmation(user_id, action: str, details: dict, turn_id: str) -> str | None:
    """None = confirmed, go ahead. Otherwise a short reason the model can relay."""
    raw = await redis_client.get(_key(user_id))
    if not raw:
        return "There is no pending request to confirm (it may have expired)."
    pending = json.loads(raw)
    if pending["action"] != action or pending["details"] != json.loads(json.dumps(details, sort_keys=True)):
        return "What you are confirming is different from what was shown to the customer."
    if not turn_id or pending["turn_id"] == turn_id:
        return "The customer has not replied yet. Ask them to confirm, and wait for their next message."
    if await redis_client.delete(_key(user_id)) != 1:   # someone else (a double-click, a retry) used it first
        return "This request was already used."
    return None
