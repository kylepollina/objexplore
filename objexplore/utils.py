from typing import Any

_EMPTYABLE = (list, tuple, dict, set, frozenset)


def is_empty(obj: Any) -> bool:
    """True for None and for empty builtin containers. These are drawn dimmed in the explorer.

    Only exact builtin container types are checked: calling len() or bool() on arbitrary
    objects can raise (pandas DataFrames refuse bool()) or run expensive code.
    """
    if obj is None:
        return True
    return type(obj) in _EMPTYABLE and len(obj) == 0
