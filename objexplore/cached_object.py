import functools
import importlib
import inspect
import pkgutil
import reprlib
import types
from functools import cached_property
from typing import Any, Callable, Dict, List, Optional, Tuple, Union

from rich.console import Console
from rich.highlighter import ReprHighlighter
from rich.pretty import Pretty, pretty_repr
from rich.style import Style
from rich.syntax import Syntax
from rich.text import Text

from .utils import is_empty

highlighter = ReprHighlighter()

console = Console()

Filter = Callable[["CachedObject"], Any]

# Limits used when previewing an object, so huge or deeply nested objects stay fast to draw
PREVIEW_MAX_LENGTH = 100
PREVIEW_MAX_STRING = 2000
PREVIEW_MAX_DEPTH = 6


def _make_short_repr() -> reprlib.Repr:
    short = reprlib.Repr()
    short.maxlevel = 3
    short.maxlist = short.maxtuple = short.maxset = short.maxfrozenset = 20
    short.maxdict = short.maxdeque = short.maxarray = 20
    short.maxstring = short.maxother = short.maxlong = 300
    return short


_short_repr = _make_short_repr()


def safe_repr(obj: Any) -> str:
    """A length-limited repr() that never raises, even if the object's __repr__ does"""
    try:
        return _short_repr.repr(obj)
    except Exception as err:
        return f"<{type(obj).__name__} object; repr() raised {type(err).__name__}>"


def safegetattr(obj: Any, attr: str) -> Any:
    try:
        return getattr(obj, attr)
    except Exception:
        return None


def safe_dir(obj: Any) -> List[str]:
    """dir(), but never raises and only returns strings"""
    try:
        return dir(obj)
    except Exception:
        pass
    # dir() sorts the names, which fails if a custom __dir__ returns a non-string.
    # Fall back to calling __dir__ ourselves and keeping the strings.
    try:
        return sorted({attr for attr in obj.__dir__() if isinstance(attr, str)})
    except Exception:
        return []


_type_text_cache: Dict[type, Text] = {}


def type_text(obj: Any) -> Text:
    """Highlighted `str(type(obj))`, cached per type since big containers ask for it a lot"""
    obj_type = type(obj)
    if obj_type not in _type_text_cache:
        _type_text_cache[obj_type] = highlighter(str(obj_type))
    return _type_text_cache[obj_type].copy()


def index_text(index: Any) -> Text:
    """How a dict key or list index is shown, e.g. `"name"` or `3`"""
    if type(index) is str:
        return console.render_str(f'"{index}"', markup=False)
    return console.render_str(safe_repr(index), markup=False)


# Reading an attribute through these never runs the explored object's own code
_SAFE_DESCRIPTOR_TYPES = (
    types.FunctionType,  # methods: getattr only binds them
    types.BuiltinFunctionType,
    types.MethodDescriptorType,
    types.WrapperDescriptorType,
    types.MethodWrapperType,
    types.ClassMethodDescriptorType,
    types.MemberDescriptorType,  # __slots__
    types.GetSetDescriptorType,  # C-level attributes like function.__name__
    classmethod,
    staticmethod,
)

_MISSING = object()


def deferral_reason(obj: Any, attr: str) -> Optional[str]:
    """Why reading `obj.<attr>` would run code, or None if it is a plain lookup.

    Returns "property" for properties, "descriptor" for other descriptors (ORM columns
    and relationships, for example), and "dynamic" for names only __getattr__ can answer.
    Uses inspect.getattr_static, which looks the attribute up without running it.
    """
    if isinstance(obj, type):
        # On a class, properties and most descriptors just return themselves
        return None
    try:
        class_attr = inspect.getattr_static(type(obj), attr, _MISSING)
        if class_attr is _MISSING:
            # Not defined on the class: either a plain instance attribute or dynamic
            inspect.getattr_static(obj, attr)
            return None
    except AttributeError:
        return "dynamic"
    except Exception:
        return "dynamic"

    if isinstance(class_attr, (property, functools.cached_property)):
        try:
            instance_dict = object.__getattribute__(obj, "__dict__")
        except Exception:
            instance_dict = {}
        if isinstance(class_attr, functools.cached_property) and attr in instance_dict:
            return None  # already computed and stored on the instance
        return "property"
    if isinstance(class_attr, _SAFE_DESCRIPTOR_TYPES):
        return None
    if hasattr(type(class_attr), "__get__"):
        return "descriptor"
    return None


class CachedObject:
    """Internal representation of every object that is being inspected/explored by objexplore

    Most attributes are computed lazily, the first time they are needed. Exploring a list
    with 100k items creates 100k CachedObjects, so constructing one must stay cheap, and
    nothing here may raise just because the explored object misbehaves.
    """

    def __init__(
        self,
        obj: Any,
        parent_path: Optional[Text] = None,
        attr_name: Optional[str] = None,
        index: Any = None,
        hidden: bool = False,
        getter: Optional[Callable[[], Any]] = None,
        deferred_reason: Optional[str] = None,
    ):
        # When `getter` is given, the value is only read the first time .obj is used, so
        # listing an object's attributes doesn't run its properties. See deferral_reason().
        self._obj = _MISSING if getter is not None else obj
        self._getter = getter
        self.deferred_reason = deferred_reason
        self.error: Optional[Exception] = None
        self.parent_path = parent_path
        self._attr_name = attr_name
        self.index = index
        self.hidden = hidden

        self.public_attributes: Dict[str, CachedObject] = {}
        self.private_attributes: Dict[str, CachedObject] = {}
        self.filtered_public_attributes: Dict[str, CachedObject] = {}
        self.filtered_private_attributes: Dict[str, CachedObject] = {}
        self.filtered_dict: Dict[Any, FilteredDictKey] = {}
        self.filtered_list: List[ListRow] = []
        self._dict_items: List[Tuple[Any, FilteredDictKey]] = []
        self._list_items: List[ListRow] = []

        self.num_public_attributes = 0
        self.num_private_attributes = 0
        self.num_filtered_public_attributes = 0
        self.num_filtered_private_attributes = 0
        self.num_filtered_dict_keys = 0
        self.num_filtered_list_items = 0

        self.filters: List[Filter] = []
        self.search_filter: str = ""
        self._is_cached = False

    # The object ###############################################################

    @property
    def obj(self) -> Any:
        if self._obj is _MISSING:
            self.evaluate()
        return self._obj

    @property
    def is_pending(self) -> bool:
        """True while this is a deferred attribute that hasn't been read yet"""
        return self._obj is _MISSING

    def evaluate(self) -> None:
        """Read a deferred attribute. If that raises, the exception becomes the value."""
        if self._obj is not _MISSING or self._getter is None:
            return
        try:
            self._obj = self._getter()
        except Exception as err:
            self._obj = err
            self.error = err

    # Identity ################################################################

    @cached_property
    def attr_name(self) -> str:
        return self._attr_name if self._attr_name else safe_repr(self.obj)

    @cached_property
    def dotpath(self) -> Text:
        """The path to this object from the explored root, e.g. `df.columns[0]`"""
        white = Style(color="white")
        if self._attr_name is not None:
            segment = Text(self._attr_name, style=Style(color="cyan"))
            if self.parent_path:
                return self.parent_path + Text(".", style=white) + segment
            return segment
        if self.index is not None:
            segment = Text("[", style=white) + index_text(self.index) + Text("]", style=white)
            if self.parent_path:
                return self.parent_path + segment
            return segment
        return highlighter(safe_repr(self.obj))

    # Cheap facts ##############################################################

    @cached_property
    def is_callable(self) -> bool:
        return callable(self.obj)

    @cached_property
    def isbuiltin(self) -> bool:
        return inspect.isbuiltin(self.obj)

    @cached_property
    def isclass(self) -> bool:
        return inspect.isclass(self.obj)

    @cached_property
    def isfunction(self) -> bool:
        return inspect.isfunction(self.obj)

    @cached_property
    def ismethod(self) -> bool:
        return inspect.ismethod(self.obj)

    @cached_property
    def ismethoddescriptor(self) -> bool:
        return inspect.ismethoddescriptor(self.obj)

    @cached_property
    def ismodule(self) -> bool:
        return inspect.ismodule(self.obj)

    @cached_property
    def length(self) -> Optional[int]:
        try:
            return len(self.obj)
        except Exception:
            return None

    # Attribute names ##########################################################

    @cached_property
    def plain_attrs(self) -> List[str]:
        # __weakref__ is on nearly every class and never interesting to explore
        return [attr for attr in safe_dir(self.obj) if attr != "__weakref__"]

    @cached_property
    def plain_public_attributes(self) -> List[str]:
        return sorted(attr for attr in self.plain_attrs if not attr.startswith("_"))

    @cached_property
    def plain_private_attributes(self) -> List[str]:
        return sorted(attr for attr in self.plain_attrs if attr.startswith("_"))

    # Rendered text ############################################################

    @cached_property
    def typeof(self) -> Text:
        return type_text(self.obj)

    @cached_property
    def docstring(self) -> Text:
        try:
            doc = inspect.getdoc(self.obj)
        except Exception:
            doc = None
        # markup=False: docstrings often contain [brackets] that are not rich markup
        return console.render_str(doc or "None", markup=False)

    @cached_property
    def docstring_lines(self) -> List[Text]:
        return list(self.docstring.split())

    @cached_property
    def repr(self) -> Text:
        text = highlighter(safe_repr(self.obj).split("\n")[0])
        text.overflow = "ellipsis"
        return text

    @cached_property
    def pretty(self) -> Union[Pretty, Text]:
        """Pretty-printed preview, size-limited so huge objects don't hang the UI"""
        limits = dict(
            max_length=PREVIEW_MAX_LENGTH,
            max_string=PREVIEW_MAX_STRING,
            max_depth=PREVIEW_MAX_DEPTH,
        )
        try:
            # Pretty() renders lazily, at draw time, so check it works now
            pretty_repr(self.obj, **limits)  # type: ignore[arg-type]
        except Exception:
            return highlighter(safe_repr(self.obj))
        return Pretty(self.obj, **limits)  # type: ignore[arg-type]

    @cached_property
    def _source(self) -> str:
        try:
            return inspect.getsource(self.obj)
        except Exception:
            return ""

    @property
    def text(self) -> Text:
        """The line shown for this object in the explorer's attribute list"""
        if self.is_pending:
            # Don't run the attribute's code just to draw its row
            return Text(self.attr_name, style=Style(color="yellow"), overflow="ellipsis") + Text(
                f" ({self.deferred_reason})", style=Style(dim=True, italic=True)
            )
        if self.error is not None:
            return Text(self.attr_name, style=Style(color="red"), overflow="ellipsis") + Text(
                f" (raised {type(self.error).__name__})", style=Style(dim=True, italic=True)
            )
        return self._evaluated_text

    @cached_property
    def _evaluated_text(self) -> Text:
        text = Text(self.attr_name, style=Style(), overflow="ellipsis")
        white = Style(color="white")

        if self.ismodule:
            text.style = Style(color="blue")
        elif self.isclass:
            text.style = Style(color="magenta")
        elif (
            self.isfunction
            or self.ismethod
            or self.ismethoddescriptor
            # builtin_function_or_method type. Don't know where this is defined
            or isinstance(self.obj, type("".capitalize))
        ):
            text.style = Style(color="cyan", italic=True)
            text += Text("()", style=white)
        elif type(self.obj) is dict:
            text.style = Style(color="light_sea_green")
            text = Text("{**", style=white) + text + Text("}", style=white)
        elif type(self.obj) is list:
            text.style = Style(color="indian_red1")
            text = Text("[*", style=white) + text + Text("]", style=white)
        elif type(self.obj) is tuple:
            text.style = Style(color="pale_violet_red1")
            text = Text("(*", style=white) + text + Text(")", style=white)
        elif type(self.obj) is set:
            text.style = Style(color="light_goldenrod3")
            text = Text("{*", style=white) + text + Text("}", style=white)

        if is_empty(self.obj):
            text.style += Style(dim=True, strike=True)  # type: ignore[operator]

        if self.hidden:
            text.style += Style(dim=True)  # type: ignore[operator]

        return text

    @property
    def title(self) -> Text:
        # for cases when the object is a huge dictionary we shouldnt try to render the whole dict
        if len(self.repr.plain) > console.width - 4:
            return Text(self.attr_name) + Text(" ") + self.typeof
        title = self.repr.copy()
        title.truncate(console.width - 4)
        return title

    # Children #################################################################

    def cache(self) -> None:
        """Build the child objects of this object (attributes, dict values, list items)"""
        if self._is_cached:
            return
        self._is_cached = True

        for attr in self.plain_public_attributes:
            self.public_attributes[attr] = self._child_attribute(attr)

        for attr in self.plain_private_attributes:
            self.private_attributes[attr] = self._child_attribute(attr)

        # Packages can have submodules that are not referenced from a call to `dir()` until
        # they are imported. Import them so they can be explored too.
        if self.ismodule:
            self._cache_submodules()

        self.num_public_attributes = len(self.public_attributes)
        self.num_private_attributes = len(self.private_attributes)

        if isinstance(self.obj, dict):
            try:
                items = list(self.obj.items())
            except Exception:
                items = []
            for key, val in items:
                cached_obj = CachedObject(val, parent_path=self.dotpath, index=key)
                self._dict_items.append((key, FilteredDictKey(key, cached_obj)))

        if isinstance(self.obj, (list, tuple, set, frozenset)):
            try:
                items = list(enumerate(self.obj))
            except Exception:
                items = []
            for index, item in items:
                cached_obj = CachedObject(item, parent_path=self.dotpath, index=index)
                self._list_items.append(ListRow(index, cached_obj))

        self.filter()

    def _child_attribute(self, attr: str) -> "CachedObject":
        reason = deferral_reason(self.obj, attr)
        if reason is None:
            return CachedObject(
                safegetattr(self.obj, attr), parent_path=self.dotpath, attr_name=attr
            )
        obj = self.obj
        return CachedObject(
            None,
            parent_path=self.dotpath,
            attr_name=attr,
            getter=lambda: getattr(obj, attr),
            deferred_reason=reason,
        )

    def _cache_submodules(self) -> None:
        path = safegetattr(self.obj, "__path__")
        name = safegetattr(self.obj, "__name__")
        if path is None or not isinstance(name, str):
            # A plain module, not a package. pkgutil.iter_modules(None) would list every
            # top-level module on sys.path instead.
            return
        try:
            submodules = list(pkgutil.iter_modules(path, name + "."))
        except Exception:
            return
        for module_info in submodules:
            full_module_name = module_info.name
            short_name = full_module_name.rsplit(".")[-1]
            if short_name in self.public_attributes or short_name in self.private_attributes:
                # Skip over submodules that have already been indexed
                continue

            try:
                module = importlib.import_module(full_module_name)
            except BaseException:
                # Importing arbitrary submodules can fail in many ways, including SystemExit
                continue

            attributes = (
                self.private_attributes if short_name.startswith("_") else self.public_attributes
            )
            attributes[short_name] = CachedObject(
                module, parent_path=self.dotpath, attr_name=short_name, hidden=True
            )

    # Filtering ################################################################

    def set_filters(self, filters: List[Filter], search_filter: str = "") -> None:
        """Replace this object's filters and rerun the filtering with them"""
        self.filters = filters
        self.search_filter = search_filter.lower()
        self.filter()

    def _passes_filters(self, cached_obj: "CachedObject") -> bool:
        """With no type filters everything passes; otherwise any one filter must match"""
        if not self.filters:
            return True
        if cached_obj.is_pending:
            # Type filters would have to run the attribute's code to know its type
            return False
        for _filter in self.filters:
            try:
                if _filter(cached_obj):
                    return True
            except Exception:
                continue
        return False

    def _filter_attributes(
        self, attributes: Dict[str, "CachedObject"]
    ) -> Dict[str, "CachedObject"]:
        return {
            attr: cached_obj
            for attr, cached_obj in attributes.items()
            if self.search_filter in attr.lower() and self._passes_filters(cached_obj)
        }

    def filter(self) -> None:
        """Run the filters on all of this objects attributes"""
        self.filtered_public_attributes = self._filter_attributes(self.public_attributes)
        self.num_filtered_public_attributes = len(self.filtered_public_attributes)

        self.filtered_private_attributes = self._filter_attributes(self.private_attributes)
        self.num_filtered_private_attributes = len(self.filtered_private_attributes)

        self.filtered_dict = {}
        for key, entry in self._dict_items:
            if type(key) is str and self.search_filter not in key.lower():
                continue
            if self._passes_filters(entry.cached_object):
                self.filtered_dict[key] = entry
        self.num_filtered_dict_keys = len(self.filtered_dict)

        self.filtered_list = [
            row for row in self._list_items if self._passes_filters(row.cached_object)
        ]
        self.num_filtered_list_items = len(self.filtered_list)

    def get_source(self, term_height: int = 0, fullscreen: bool = False) -> Union[Syntax, str]:
        """The source code of this object, syntax highlighted"""
        if not fullscreen and not term_height:
            raise ValueError("Need a terminal height")

        if not self._source:
            return "[red italic]Source code unavailable"

        if fullscreen:
            return Syntax(self._source, "python", line_numbers=True, background_color="default")
        return Syntax(
            self._source,
            "python",
            line_numbers=True,
            line_range=(0, term_height),
            background_color="default",
        )


class FilteredDictKey:
    """A row in the dict view. Its text is built the first time the row is drawn, since a big
    dict has far more rows than fit on screen."""

    __slots__ = ("key", "cached_object", "_text")

    def __init__(self, key: Any, cached_object: CachedObject):
        self.key = key
        self.cached_object = cached_object
        self._text: Optional[Text] = None

    @property
    def text(self) -> Text:
        if self._text is None:
            value = self.cached_object.obj
            repr_val = type_text(value)
            if is_empty(value):
                repr_val.stylize("dim")
            self._text = Text(" ") + index_text(self.key) + Text(": ") + repr_val
            self._text.overflow = "ellipsis"
        return self._text

    def __iter__(self):
        yield self.text
        yield self.cached_object


class ListRow:
    """A row in the list/tuple/set view, e.g. ` [3] <class 'int'>`. Like FilteredDictKey, its
    text is built the first time the row is drawn."""

    __slots__ = ("index", "cached_object", "_text")

    def __init__(self, index: int, cached_object: CachedObject):
        self.index = index
        self.cached_object = cached_object
        self._text: Optional[Text] = None

    @property
    def text(self) -> Text:
        if self._text is None:
            item = self.cached_object.obj
            self._text = (
                Text(" [", style=Style(color="white"))
                + Text(str(self.index), style=Style(color="blue"))
                + Text("] ", style=Style(color="white"))
                + type_text(item)
            )
            if is_empty(item):
                self._text.stylize("dim")
        return self._text

    def __iter__(self):
        # Rows used to be (text, cached_object) tuples; keep unpacking working
        yield self.text
        yield self.cached_object

    def __getitem__(self, position: int) -> Any:
        if position in (1, -1):
            return self.cached_object  # without building the text
        return (self.text, self.cached_object)[position]
