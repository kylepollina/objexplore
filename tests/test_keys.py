import pytest
from blessed.keyboard import Keystroke

from objexplore.explorer import ExplorerState
from objexplore.keys import bind, dispatch, key_matches
from objexplore.objexplore import ObjExploreApp, _Quit
from objexplore.overview import OverviewState


def key(name: str) -> Keystroke:
    """A keystroke: a character like "j", or a special key name like "KEY_DOWN" """
    if name.startswith("KEY_"):
        return Keystroke("\x1b[?", code=1, name=name)
    return Keystroke(name)


def press(app: ObjExploreApp, *names: str) -> None:
    for name in names:
        app.process_key_event(key(name))


class Sample:
    alpha = 1
    beta = "two"
    gamma = [3]
    delta = {"four": 4}


@pytest.fixture
def app():
    return ObjExploreApp(Sample(), name="sample")


# keys module #################################################################


def test_key_matches_characters_and_special_keys():
    assert key_matches(key("j"), ("j", "KEY_DOWN"))
    assert key_matches(key("KEY_DOWN"), ("j", "KEY_DOWN"))
    assert not key_matches(key("k"), ("j", "KEY_DOWN"))
    # The old code used `key in ("l")`, a string, which matched an empty keystroke
    assert not key_matches(Keystroke(""), ("l",))


def test_dispatch_runs_first_match_only():
    calls = []
    bindings = [
        bind("a", action=lambda: calls.append(1)),
        bind("a", action=lambda: calls.append(2)),
    ]
    assert dispatch(key("a"), bindings)
    assert calls == [1]
    assert not dispatch(key("z"), bindings)


# Explorer ####################################################################


def test_move_and_switch_panes(app):
    press(app, "j", "j")
    assert app.explorer.public_index == 2
    press(app, "k")
    assert app.explorer.public_index == 1
    press(app, "]")
    assert app.explorer.state == ExplorerState.private
    press(app, "[")
    assert app.explorer.state == ExplorerState.public


def test_explore_child_and_back(app):
    # Public attributes are sorted: alpha, beta, delta, gamma
    press(app, "G", "l")
    assert app.explorer.cached_obj.obj == [3]
    assert app.explorer.state == ExplorerState.list
    press(app, "h")
    assert app.explorer.cached_obj.obj.__class__ is Sample


def test_left_at_root_does_nothing(app):
    press(app, "h", "KEY_LEFT")
    assert app.explorer.cached_obj.obj.__class__ is Sample


def test_quit_and_return():
    app = ObjExploreApp([1], name="x")
    with pytest.raises(_Quit) as quit:
        press(app, "q")
    assert not quit.value.return_selected
    with pytest.raises(_Quit) as quit:
        press(app, "r")
    assert quit.value.return_selected


def test_overview_toggles(app):
    press(app, "d")
    assert app.overview.state == OverviewState.docstring
    press(app, "p")
    assert app.overview.state == OverviewState.value
    press(app, "p")
    assert app.overview.state == OverviewState.all


# Help ########################################################################


def test_help_swallows_keys_but_lets_movement_through(app):
    press(app, "?")
    assert app.overview.help_layout.visible
    press(app, "d")  # swallowed
    assert app.overview.state == OverviewState.all
    assert app.overview.help_layout.visible
    press(app, "j")  # closes help, then moves
    assert not app.overview.help_layout.visible
    assert app.explorer.public_index == 1


# Stack #######################################################################


def test_stack_view(app):
    press(app, "o")
    assert app.explorer.stack.layout.visible
    press(app, "l", "KEY_RIGHT")  # ignored while the stack is open
    assert app.explorer.cached_obj.obj.__class__ is Sample
    press(app, "KEY_ESCAPE")
    assert not app.explorer.stack.layout.visible


def test_stack_and_filter_views_replace_each_other(app):
    press(app, "o", "n")
    assert app.explorer.filter.layout.visible
    assert not app.explorer.stack.layout.visible
    press(app, "s")
    assert app.explorer.stack.layout.visible
    assert not app.explorer.filter.layout.visible


# Filter and search ###########################################################


def test_filter_view_takes_movement_keys(app):
    press(app, "n", "j")
    assert app.explorer.filter.layout.visible
    assert app.explorer.public_index == 0
    press(app, "KEY_ESCAPE")
    assert not app.explorer.filter.layout.visible


def test_search(app):
    press(app, "/", "e", "t", "a")
    search = app.explorer.filter
    assert search.receiving_input
    assert search.search_filter == "eta"
    # While typing, letters are search text, not commands
    press(app, "q", "KEY_BACKSPACE")
    assert search.search_filter == "eta"
    press(app, "KEY_ENTER")
    assert not search.receiving_input
    assert list(app.explorer.cached_obj.filtered_public_attributes) == ["beta"]


def test_search_ignores_escape_sequences(app):
    press(app, "/", "a")
    app.process_key_event(Keystroke("\x1bc"))  # Esc then "c" typed quickly
    assert app.explorer.filter.search_filter == "a"


# Misc ########################################################################


def test_error_flash_restores_the_border_color(app, monkeypatch):
    monkeypatch.setattr(app, "draw", lambda *_: None)
    monkeypatch.setattr("time.sleep", lambda _: None)
    app.error()
    assert app.main_style == app.default_style


def test_open_in_editor_without_editor_set(app, monkeypatch):
    monkeypatch.delenv("EDITOR", raising=False)
    flashed = []
    monkeypatch.setattr(app, "error", lambda: flashed.append(True))
    press(app, "O")
    assert flashed
