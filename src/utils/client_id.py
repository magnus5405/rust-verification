from enum import Enum
from typing import Any

class SDKClientKind(str, Enum):
    COPILOT_CLIENT = "copilot"

def normalize_sdk_client_id(client: Any) -> str:
    """Normalize enum or legacy string client identifiers to backend ids."""
    raw = getattr(client, "value", client)
    if not isinstance(raw, str):
        return str(raw) if raw is not None else ""

    try:
        return SDKClientKind(raw).value
    except ValueError:
        pass

    prefix = f"{SDKClientKind.__name__}."
    if raw.startswith(prefix):
        member_name = raw[len(prefix) :]
        try:
            return SDKClientKind[member_name].value
        except KeyError:
            return raw

    return raw