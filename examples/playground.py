"""A playground of interesting objects for trying objexplore by hand.

    make play
    # or: uv run python examples/playground.py

Opens the explorer on this module. Every public name below is something to explore:
modules, dataclasses, inheritance, huge containers, callables, and objects that
misbehave on purpose. Helper imports use _underscore names so they stay in the
private pane (press [ or ] to see it).
"""

import asyncio as _asyncio
import collections as _collections
import dataclasses as _dataclasses
import enum as _enum
import functools as _functools
import json as _json
import os as _os
import sys as _sys
import typing as _t
from unittest.mock import MagicMock as _MagicMock

# Modules ######################################################################

json_module = _json
collections_module = _collections
os_module = _os


# Classes ######################################################################


class Color(_enum.Enum):
    RED = "red"
    GREEN = "green"
    BLUE = "blue"


@_dataclasses.dataclass
class Address:
    street: str
    city: str
    zip_code: str


@_dataclasses.dataclass
class Person:
    """Someone in the address book"""

    name: str
    age: int
    email: _t.Optional[str]
    address: Address
    favorite_color: Color = Color.BLUE
    tags: _t.List[str] = _dataclasses.field(default_factory=list)

    @property
    def is_adult(self) -> bool:
        """True when the person is 18 or older"""
        return self.age >= 18

    def greet(self, other: "Person") -> str:
        return f"Hi {other.name}, I'm {self.name}!"


class Animal:
    """Base class, to try the class and inheritance views"""

    kingdom = "Animalia"
    _registry: _t.Dict[str, type] = {}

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


class Column:
    """A descriptor like an ORM column: reading it would "query the database" """

    def __init__(self, name: str):
        self.name = name

    def __get__(self, instance, owner):
        if instance is None:
            return self
        instance.query_log.append(f"SELECT {self.name} FROM users")
        return f"<{self.name} from the database>"


class UserRecord:
    """Looks like an ORM model. Its properties and columns record when they run in
    query_log, so you can check the explorer only runs the ones you highlight."""

    username = Column("username")
    email = Column("email")

    def __init__(self):
        self.query_log: _t.List[str] = []

    @property
    def friends(self):
        self.query_log.append("SELECT * FROM friends")
        return ["ada", "grace"]

    @property
    def slow_report(self):
        """Takes two seconds: you'll see the pause only when you highlight it"""
        import time

        time.sleep(2)
        self.query_log.append("slow_report ran")
        return "done"

    @property
    def broken_relationship(self):
        raise ConnectionError("database is down")

    def __getattr__(self, name):
        if name == "lazy_field":
            self.query_log.append("lazy_field loaded")
            return "loaded on demand"
        raise AttributeError(name)

    def __dir__(self):
        return [*super().__dir__(), "lazy_field"]


class LyingDir:
    """__dir__ lists names that don't exist, and one that isn't even a string"""

    real = "I exist"

    def __dir__(self):
        return ["real", "ghost", "phantom", 42]


class WeirdList(list):
    """A list subclass with extra attributes"""

    def __init__(self):
        super().__init__([1, 2, 3])
        self.label = "a list that also has attributes"


# Functions ####################################################################


def documented_function(
    a: int, b: str = "default", *args: _t.Any, **kwargs: _t.Any
) -> _t.Tuple[int, str]:
    """A function with a long docstring.

    Docstrings can contain [square brackets] and [/things that look like markup],
    which must show up as plain text.

    Args:
        a: a number
        b: a string
    """
    return a, b


def make_counter() -> _t.Callable[[], int]:
    count = 0

    def counter() -> int:
        nonlocal count
        count += 1
        return count

    return counter


async def async_function() -> str:
    await _asyncio.sleep(0)
    return "done"


def generator_function():
    yield from range(3)


# Your own data ################################################################

ada = Person("Ada", 36, "ada@example.com", Address("1 Analytical Way", "London", "N1"), Color.GREEN)
grace = Person("Grace", 85, None, Address("2 Compiler Ct", "Arlington", "22201"), tags=["navy"])
sam = Person("Sam", 9, None, Address("3 Elm St", "Springfield", "00000"))
people = [ada, grace, sam]

config = {
    "debug": True,
    "database": {"host": "localhost", "port": 5432, "options": {"timeout": 30, "retries": 3}},
    "features": ["search", "filters", "stack"],
    "empty_list": [],
    "empty_dict": {},
    "nothing": None,
    "[brackets]": "a key that looks like rich markup",
}

deeply_nested = _functools.reduce(
    lambda inner, i: {f"level_{i}": inner}, range(30), {"bottom": True}
)

# Containers ###################################################################

mixed_list = [1, 2.5, "three", None, True, b"bytes", (4, 5), {6, 7}, {"eight": 8}, [9]]
point = _collections.namedtuple("Point", "x y z")(1, 2, 3)
word_counts = _collections.Counter("the quick brown fox jumps over the lazy dog".split())
groups = _collections.defaultdict(list, {"admins": ["ada"], "users": ["grace", "sam"]})
ordered = _collections.OrderedDict(first=1, second=2, third=3)
frozen = frozenset({"a", "b", "c"})
weird_list = WeirdList()

# Big things ###################################################################

huge_list = list(range(200_000))
huge_dict = {f"key_{i}": i for i in range(50_000)}
long_string = "lorem ipsum " * 10_000

# Instances and callables ######################################################

dog = Dog("Rex")
counter = make_counter()
lambda_function = lambda x, y=2: x * y  # noqa: E731
generator = generator_function()
builtin_function = len
bound_method = ada.greet

# Things that should not crash the explorer ####################################

user_record = UserRecord()
hostile = Hostile()
lying_dir = LyingDir()
mock = _MagicMock(name="api_client")
mock.get("/users", params={"page": 1})
mock.get("/users", params={"page": 2})
mock.post("/users", json={"name": "Ada"})
nothing = None
number = 42

try:
    import pandas as _pd

    dataframe = _pd.DataFrame(
        {
            "name": [p.name for p in people],
            "age": [p.age for p in people],
            "city": [p.address.city for p in people],
        }
    )
except ImportError:
    pass


if __name__ == "__main__":
    from objexplore import explore

    explore(_sys.modules[__name__], name="playground")
