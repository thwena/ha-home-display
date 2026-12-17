"""Per-instance action compatibility, including existing v1 servers."""
LEGACY = frozenset({"select", "pin", "auto", "diagnostics", "lock"})


def supported_actions(state):
    advertised = state.get("capabilities")
    if advertised is None:
        return LEGACY
    actions = advertised.get("actions", ()) if isinstance(advertised, dict) else ()
    return frozenset(action for action in actions if isinstance(action, str))
