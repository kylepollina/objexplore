"""Listing an object's attributes must not run its properties, descriptors, or __getattr__"""

import functools

from objexplore.cached_object import CachedObject, deferral_reason
from objexplore.objexplore import ObjExploreApp


class Tracker:
    """Records which attributes' code has run"""

    plain_class_attr = "class value"

    def __init__(self):
        self.calls = []
        self.plain = "instance value"

    @property
    def expensive(self):
        self.calls.append("expensive")
        return 42

    @property
    def failing(self):
        self.calls.append("failing")
        raise ConnectionError("database is down")

    @functools.cached_property
    def cached(self):
        self.calls.append("cached")
        return "computed"

    def method(self):
        self.calls.append("method")

    def __getattr__(self, name):
        if name == "dynamic":
            self.calls.append("dynamic")
            return "from __getattr__"
        raise AttributeError(name)

    def __dir__(self):
        return [*super().__dir__(), "dynamic"]


class Column:
    """A descriptor like an ORM column, whose __get__ would hit the database"""

    def __get__(self, instance, owner):
        if instance is None:
            return self
        instance.calls.append("column")
        return "row value"


class Model(Tracker):
    column = Column()


class Slotted:
    __slots__ = ("x",)

    def __init__(self):
        self.x = 1


def explore_children(obj):
    cached = CachedObject(obj, attr_name="obj")
    cached.cache()
    return cached


def test_listing_runs_no_attribute_code():
    model = Model()
    cached = explore_children(model)
    for child in cached.public_attributes.values():
        _ = child.text  # drawing every row
    assert model.calls == []


def test_reasons():
    model = Model()
    assert deferral_reason(model, "expensive") == "property"
    assert deferral_reason(model, "cached") == "property"
    assert deferral_reason(model, "column") == "descriptor"
    assert deferral_reason(model, "dynamic") == "dynamic"
    assert deferral_reason(model, "plain") is None
    assert deferral_reason(model, "plain_class_attr") is None
    assert deferral_reason(model, "method") is None
    assert deferral_reason(Slotted(), "x") is None
    # On the class itself a property is just a property object
    assert deferral_reason(Model, "expensive") is None


def test_already_computed_cached_property_is_read_directly():
    tracker = Tracker()
    tracker.cached  # noqa: B018
    tracker.calls.clear()
    assert deferral_reason(tracker, "cached") is None


def test_reading_runs_only_that_attribute():
    model = Model()
    cached = explore_children(model)
    expensive = cached.public_attributes["expensive"]
    assert expensive.is_pending
    assert "(property)" in expensive.text.plain
    assert expensive.obj == 42
    assert not expensive.is_pending
    assert model.calls == ["expensive"]
    # Read once, then remembered
    expensive.obj  # noqa: B018
    assert model.calls == ["expensive"]


def test_failing_attribute_shows_its_exception():
    cached = explore_children(Model())
    failing = cached.public_attributes["failing"]
    assert isinstance(failing.obj, ConnectionError)
    assert "raised ConnectionError" in failing.text.plain
    assert "database is down" in failing.repr.plain


def test_type_filters_skip_unread_attributes():
    model = Model()
    cached = explore_children(model)
    cached.set_filters([lambda c: type(c.obj) is int])
    assert model.calls == []
    assert "expensive" not in cached.filtered_public_attributes
    # Once read, it can match
    cached.public_attributes["expensive"].evaluate()
    cached.filter()
    assert "expensive" in cached.filtered_public_attributes


def test_explorer_reads_only_the_highlighted_attribute(capsys):
    model = Model()
    app = ObjExploreApp(model, name="model")
    names = list(app.explorer.cached_obj.filtered_public_attributes)
    assert model.calls == []

    app.draw()  # the first row, "cached", is highlighted
    assert names[0] == "cached"
    assert model.calls == ["cached"]

    for _ in range(names.index("column")):
        app.explorer.move_down()
    app.draw()
    assert model.calls == ["cached", "column"]
    capsys.readouterr()
