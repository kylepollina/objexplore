import collections
import time
import types

import pandas as pd
import pytest

from objexplore.cached_object import CachedObject, safe_repr
from objexplore.objexplore import _guess_name, _issue_link
from objexplore.utils import is_empty


class Hostile:
    """An object whose every introspection hook fails"""

    @property
    def boom(self):
        raise ValueError("property")

    def __repr__(self):
        raise RuntimeError("repr")

    def __len__(self):
        raise ValueError("len")

    def __getattr__(self, name):
        raise KeyError(name)


class LyingDir:
    real = 1

    def __dir__(self):
        return ["ghost", "real", 3]


def explore_children(obj, name="x"):
    cached = CachedObject(obj, attr_name=name)
    cached.cache()
    return cached


def render_everything(cached):
    """Touch every lazily computed attribute the UI draws"""
    for attr in ("text", "repr", "typeof", "docstring", "docstring_lines", "pretty", "dotpath"):
        getattr(cached, attr)
    cached.get_source(fullscreen=True)


# is_empty ####################################################################


@pytest.mark.parametrize("obj", [None, [], (), {}, set(), frozenset()])
def test_is_empty_true(obj):
    assert is_empty(obj)


@pytest.mark.parametrize("obj", [[0], (0,), {"a": 1}, {1}, 0, "", False, object()])
def test_is_empty_false(obj):
    assert not is_empty(obj)


def test_is_empty_does_not_call_bool_on_dataframes():
    # bool(DataFrame) raises "truth value is ambiguous"
    assert not is_empty(pd.DataFrame())


# Hostile objects #############################################################


def test_hostile_object_does_not_crash():
    cached = explore_children(Hostile())
    render_everything(cached)
    assert cached.repr.plain.startswith("<Hostile")
    assert cached.length is None
    # The broken property is still listed; reading it gives the exception it raised
    boom = cached.public_attributes["boom"]
    assert isinstance(boom.obj, ValueError)
    assert boom.error is boom.obj
    render_everything(boom)


def test_dir_that_lies_and_returns_non_strings():
    cached = explore_children(LyingDir())
    assert list(cached.public_attributes) == ["ghost", "real"]
    assert cached.public_attributes["real"].obj == 1


def test_object_without_a_name_or_index():
    render_everything(CachedObject(None))
    render_everything(CachedObject(Hostile()))


def test_docstring_with_square_brackets_is_not_parsed_as_markup():
    def func():
        """Returns [/bold] a list[int] [red]"""

    assert "[/bold]" in CachedObject(func, attr_name="func").docstring.plain


def test_dict_key_with_square_brackets():
    cached = explore_children({"[/oops]": 1})
    render_everything(cached.filtered_dict["[/oops]"].cached_object)


# Containers ##################################################################


@pytest.mark.parametrize(
    "obj",
    [
        collections.defaultdict(int, a=1, b=2),
        collections.OrderedDict(a=1, b=2),
        collections.Counter("ab"),
    ],
)
def test_dict_subclasses_show_their_items(obj):
    assert explore_children(obj).num_filtered_dict_keys == 2


def test_tuple_subclasses_show_their_items():
    Point = collections.namedtuple("Point", "x y")
    assert explore_children(Point(1, 2)).num_filtered_list_items == 2


def test_huge_list_is_fast():
    start = time.perf_counter()
    cached = explore_children(list(range(200_000)))
    render_everything(cached)
    render_everything(cached.filtered_list[-1][1])
    assert cached.num_filtered_list_items == 200_000
    assert time.perf_counter() - start < 10


def test_huge_repr_is_truncated():
    assert len(safe_repr(list(range(200_000)))) < 400
    assert len(safe_repr("x" * 1_000_000)) < 400


def test_search_filter_keeps_list_items_cached():
    cached = explore_children({"apple": [1], "banana": [2]})
    before = cached.filtered_dict["apple"].cached_object
    cached.set_filters([], search_filter="app")
    assert list(cached.filtered_dict) == ["apple"]
    assert cached.filtered_dict["apple"].cached_object is before


def test_type_filters():
    cached = explore_children({"a": 1, "b": "s", "c": 2})
    cached.set_filters([lambda c: type(c.obj) is int])
    assert list(cached.filtered_dict) == ["a", "c"]


# Modules #####################################################################


def test_plain_module_does_not_scan_sys_path():
    # A single-file module has no __path__; this used to try importing
    # "os.<every top-level module on sys.path>"
    cached = explore_children(types.ModuleType("fake_module"))
    assert cached.public_attributes == {}


def test_package_submodules_are_found():
    import email

    cached = explore_children(email, name="email")
    assert "mime" in cached.public_attributes


# explore() helpers ###########################################################


def test_guess_name_finds_the_variable():
    my_list = [1, 2, 3]
    other = [1, 2, 3]  # equal but not the same object
    import inspect

    assert _guess_name(my_list, inspect.currentframe()) == "my_list"
    assert _guess_name(other, inspect.currentframe()) == "other"
    assert _guess_name(object(), inspect.currentframe()) is None


def test_issue_link_is_url_encoded():
    link = _issue_link(ValueError("a & b = c?"))
    assert " " not in link
    assert "&b" not in link


def test_normal_objects_get_a_pretty_preview():
    # Guards against the preview silently falling back to plain text, e.g. if the installed
    # rich version doesn't accept one of the size-limit arguments
    from rich.pretty import Pretty

    assert isinstance(CachedObject([1, {"a": 2}], attr_name="x").pretty, Pretty)


def test_frozensets_show_their_items():
    from objexplore.explorer import ExplorerState, get_state

    cached = explore_children(frozenset({"a", "b"}))
    assert cached.num_filtered_list_items == 2
    assert get_state(cached) == ExplorerState.set
