"""A playground of interesting objects to try objexplore on by hand.

    uv run python examples/playground.py              # REPL with every object loaded
    uv run python examples/playground.py hostile      # open one object right away
    uv run python examples/playground.py --list       # list the objects

In the REPL, call explore() on anything, e.g. `explore(people)`.
Quitting the explorer with `r` returns the selected object, so you can keep it:
`x = explore(config)`.
"""

import asyncio
import code
import collections
import dataclasses
import enum
import functools
import json
import os
import sys
from typing import Any, Callable, Dict, List, Optional, Tuple
from unittest.mock import MagicMock

from objexplore import explore

# Classes ######################################################################


class Color(enum.Enum):
    RED = "red"
    GREEN = "green"
    BLUE = "blue"


@dataclasses.dataclass
class Address:
    street: str
    city: str
    zip_code: str


@dataclasses.dataclass
class Person:
    """Someone in the address book"""

    name: str
    age: int
    email: Optional[str]
    address: Address
    favorite_color: Color = Color.BLUE
    tags: List[str] = dataclasses.field(default_factory=list)

    @property
    def is_adult(self) -> bool:
        """True when the person is 18 or older"""
        return self.age >= 18

    def greet(self, other: "Person") -> str:
        return f"Hi {other.name}, I'm {self.name}!"


class Animal:
    """Base class, to try the class/inheritance views"""

    kingdom = "Animalia"
    _registry: Dict[str, type] = {}

    def __init__(self, name: str):
        self.name = name
        self._secret = "private attributes live in the [ ] pane"

    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        Animal._registry[cls.__name__] = cls

    def speak(self) -> str:
        raise NotImplementedError

    @classmethod
    def create(cls, name: str) -> "Animal":
        return cls(name)

    @staticmethod
    def count_legs(animal: "Animal") -> int:
        return getattr(animal, "legs", 0)


class Dog(Animal):
    legs = 4

    def speak(self) -> str:
        return "Woof"


class Bird(Animal):
    legs = 2

    def speak(self) -> str:
        return "Tweet"


class Hostile:
    """Everything about this object misbehaves. The explorer should survive it."""

    normal = "I'm fine"

    @property
    def broken_property(self):
        raise ValueError("this property always raises")

    def __repr__(self):
        raise RuntimeError("__repr__ is broken")

    def __len__(self):
        raise TypeError("__len__ is broken too")

    def __getattr__(self, name):
        raise AttributeError(f"no {name} here")


class LyingDir:
    """__dir__ lists names that don't exist, and one that isn't even a string"""

    real = "I exist"

    def __dir__(self):
        return ["real", "ghost", "phantom", 42]


class Weird(list):
    """A list subclass with extra attributes"""

    def __init__(self):
        super().__init__([1, 2, 3])
        self.label = "a list that also has attributes"


# Functions ####################################################################


def documented_function(a: int, b: str = "default", *args: Any, **kwargs: Any) -> Tuple[int, str]:
    """A function with a long docstring.

    Docstrings can contain [square brackets] and [/things that look like markup],
    which must show up as plain text.

    Args:
        a: a number
        b: a string
    """
    return a, b


def make_counter() -> Callable[[], int]:
    count = 0

    def counter() -> int:
        nonlocal count
        count += 1
        return count

    return counter


async def async_function() -> str:
    await asyncio.sleep(0)
    return "done"


def generator_function():
    yield from range(3)


# Objects ######################################################################


def build_objects() -> Dict[str, Any]:
    ada = Person(
        "Ada", 36, "ada@example.com", Address("1 Analytical Way", "London", "N1"), Color.GREEN
    )
    grace = Person("Grace", 85, None, Address("2 Compiler Ct", "Arlington", "22201"), tags=["navy"])
    kid = Person("Sam", 9, None, Address("3 Elm St", "Springfield", "00000"))

    mock = MagicMock(name="api_client")
    mock.get("/users", params={"page": 1})
    mock.get("/users", params={"page": 2})
    mock.post("/users", json={"name": "Ada"})

    objects: Dict[str, Any] = {
        # Modules
        "json_module": json,
        "collections_module": collections,
        "os_module": os,
        # Your own data
        "people": [ada, grace, kid],
        "ada": ada,
        "config": {
            "debug": True,
            "database": {
                "host": "localhost",
                "port": 5432,
                "options": {"timeout": 30, "retries": 3},
            },
            "features": ["search", "filters", "stack"],
            "empty_list": [],
            "empty_dict": {},
            "nothing": None,
            "[brackets]": "a key that looks like rich markup",
        },
        "deeply_nested": functools.reduce(
            lambda inner, i: {f"level_{i}": inner}, range(30), {"bottom": True}
        ),
        # Containers
        "mixed_list": [1, 2.5, "three", None, True, b"bytes", (4, 5), {6, 7}, {"eight": 8}, [9]],
        "point": collections.namedtuple("Point", "x y z")(1, 2, 3),
        "word_counts": collections.Counter("the quick brown fox jumps over the lazy dog".split()),
        "groups": collections.defaultdict(list, {"admins": ["ada"], "users": ["grace", "sam"]}),
        "ordered": collections.OrderedDict(first=1, second=2, third=3),
        "frozen": frozenset({"a", "b", "c"}),
        "weird_list": Weird(),
        # Big things
        "huge_list": list(range(200_000)),
        "huge_dict": {f"key_{i}": i for i in range(50_000)},
        "long_string": "lorem ipsum " * 10_000,
        # Classes and inheritance
        "Dog": Dog,
        "dog": Dog("Rex"),
        "Animal": Animal,
        "Color": Color,
        # Callables
        "documented_function": documented_function,
        "counter": make_counter(),
        "lambda_function": lambda x, y=2: x * y,
        "async_function": async_function,
        "generator": generator_function(),
        "builtin_function": len,
        "bound_method": ada.greet,
        # Things that should not crash the explorer
        "hostile": Hostile(),
        "lying_dir": LyingDir(),
        "mock": mock,
        "nothing": None,
        "number": 42,
    }

    try:
        import pandas as pd

        objects["dataframe"] = pd.DataFrame(
            {
                "name": [p.name for p in objects["people"]],
                "age": [p.age for p in objects["people"]],
                "city": [p.address.city for p in objects["people"]],
            }
        )
    except ImportError:
        pass

    return objects


def print_menu(objects: Dict[str, Any]) -> None:
    width = max(len(name) for name in objects)
    for name, obj in objects.items():
        print(f"  {name:<{width}}  {type(obj).__name__}")


def main(argv: List[str]) -> None:
    objects = build_objects()

    if argv and argv[0] in ("-l", "--list"):
        print_menu(objects)
        return

    if argv:
        name = argv[0]
        if name not in objects:
            print(f"No object named {name!r}. Choose one of:\n")
            print_menu(objects)
            sys.exit(1)
        result = explore(objects[name], name=name)
        if result is not None:
            print(f"explore() returned: {result!r:.500}")
        return

    print("objexplore playground. These objects are loaded:\n")
    print_menu(objects)
    banner = (
        "\nTry: explore(people)   or   x = explore(config)  (press r in the explorer to return x)"
        "\nctrl-d to exit"
    )
    code.interact(banner=banner, local={"explore": explore, **objects}, exitmsg="")


if __name__ == "__main__":
    main(sys.argv[1:])
