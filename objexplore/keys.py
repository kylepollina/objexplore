"""Key binding helpers

A binding lists the keys that trigger an action. Each key is either a printable character,
such as "j" or "?", or the name blessed gives a special key, such as "KEY_DOWN" or "KEY_ENTER".
"""

from dataclasses import dataclass
from typing import Callable, Iterable, List, Sequence, Tuple, Union

from blessed.keyboard import Keystroke

ENTER = "KEY_ENTER"
ESCAPE = "KEY_ESCAPE"
BACKSPACE = "KEY_BACKSPACE"
UP, DOWN, LEFT, RIGHT = "KEY_UP", "KEY_DOWN", "KEY_LEFT", "KEY_RIGHT"
PAGE_UP, PAGE_DOWN = "KEY_PGUP", "KEY_PGDOWN"
# Some terminals send FIND/SELECT for the Home/End keys
HOME = ("KEY_HOME", "KEY_FIND")
END = ("KEY_END", "KEY_SELECT")


def key_matches(key: Keystroke, keys: Iterable[str]) -> bool:
    """True if the pressed `key` is one of `keys`"""
    keys = tuple(keys)
    if key.is_sequence:
        return key.name in keys
    return str(key) in keys and str(key) != ""


@dataclass(frozen=True)
class Binding:
    keys: Tuple[str, ...]
    action: Callable[[], object]


def bind(*keys: Union[str, Tuple[str, ...]], action: Callable[[], object]) -> Binding:
    """bind("j", DOWN, action=...); tuples such as HOME are flattened"""
    flat: List[str] = []
    for key in keys:
        flat.extend(key if isinstance(key, tuple) else (key,))
    return Binding(keys=tuple(flat), action=action)


def dispatch(key: Keystroke, bindings: Sequence[Binding]) -> bool:
    """Run the first binding that matches `key`. Returns whether one matched."""
    for binding in bindings:
        if key_matches(key, binding.keys):
            binding.action()
            return True
    return False
