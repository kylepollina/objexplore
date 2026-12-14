import inspect
import os
import pydoc
import signal
import subprocess
import time
from types import FrameType
from typing import Any, Callable, List, Optional, Union
from urllib.parse import urlencode

import rich
from blessed import Terminal
from blessed.keyboard import Keystroke
from rich.console import Console
from rich.layout import Layout
from rich.panel import Panel
from rich.style import Style
from rich.syntax import Syntax
from rich.text import Text

from ._version import __version__ as version
from .cached_object import CachedObject
from .config import box_type
from .explorer import Explorer, ExplorerState
from .help_layout import HelpState, random_error_quote
from .keys import (
    BACKSPACE,
    DOWN,
    END,
    ENTER,
    ESCAPE,
    HOME,
    LEFT,
    PAGE_DOWN,
    PAGE_UP,
    RIGHT,
    UP,
    bind,
    dispatch,
    key_matches,
)
from .overview import Overview, OverviewState, PreviewState

# TODO object highlighted on stack view should be shown on the overview
# TODO support ctrl-a + (whatever emacs keybinding to go to end of line)
#  https://www.gnu.org/software/bash/manual/html_node/Commands-For-Moving.html
# TODO builtin frame/stack explorer? from objexplore import stackexplore


console = Console()


class _Quit(Exception):
    """Raised by a key handler to leave the main loop"""

    def __init__(self, return_selected: bool):
        super().__init__()
        self.return_selected = return_selected


class ObjExploreApp:
    """Main Application class"""

    error_style = Style(color="red")
    default_style = Style(color="blue")

    def __init__(self, obj: Any, name: Optional[str]):
        # Created here rather than at import time: creating a Terminal can query the terminal
        self.term = Terminal()
        self.main_style = self.default_style
        cached_obj = CachedObject(obj, attr_name=name)
        # Figure out all the attributes of the current obj's attributes
        cached_obj.cache()

        self.explorer = Explorer(term=self.term, cached_obj=cached_obj)
        self.overview = Overview(term=self.term, version=version)

        # Key handlers, in priority order. Each returns True if it handled the key.
        self.key_handlers: List[Callable[[Keystroke], bool]] = [
            self.handle_search_input,
            self.handle_quit,
            self.handle_help,
            self.handle_stack,
            self.handle_filter,
            self.handle_explorer,
            self.handle_overview,
        ]

    def explore(self) -> Optional[Any]:
        """Open the interactive explorer. This is the main running loop"""

        result = None

        # Redraw whenever the terminal is resized. Windows has no SIGWINCH.
        previous_sigwinch = None
        if hasattr(signal, "SIGWINCH"):
            previous_sigwinch = signal.signal(signal.SIGWINCH, self.draw)

        # Clear the screen
        print(self.term.clear, end="")

        try:
            with self.term.cbreak(), self.term.hidden_cursor():
                while True:
                    try:
                        self.draw()
                        self.process_key_event(self.term.inkey())

                    except RuntimeError as err:
                        # A resize can redraw while we are already printing. Ignore and continue
                        if "reentrant call" not in str(err):
                            raise
                    except _Quit as quit:
                        if quit.return_selected:
                            result = self.explorer.selected_object.obj
                        break
        finally:
            if hasattr(signal, "SIGWINCH"):
                signal.signal(signal.SIGWINCH, previous_sigwinch or signal.SIG_DFL)
            # Unhide the cursor
            print("\x1b[?25h", end="")

        return result

    def process_key_event(self, key: Keystroke) -> None:
        """Send the key to each handler in turn until one handles it"""
        for handler in self.key_handlers:
            if handler(key):
                return

    # Search box ##############################################################

    def handle_search_input(self, key: Keystroke) -> bool:
        """While typing in the search box, every key goes to it"""
        search = self.explorer.filter
        if not search.receiving_input:
            return False
        cached_obj = self.explorer.cached_obj
        live_update = self.explorer.live_update

        handled = dispatch(
            key,
            [
                bind(BACKSPACE, action=lambda: search.backspace(cached_obj, live_update)),
                bind(ESCAPE, action=lambda: search.cancel_search(cached_obj)),
                bind(ENTER, action=lambda: search.end_search(cached_obj)),
                bind(LEFT, action=search.cursor_left),
                bind(RIGHT, action=search.cursor_right),
                bind(UP, DOWN, action=lambda: None),
            ],
        )
        if not handled:
            search.add_search_char(key=key, cached_obj=cached_obj, live_update=live_update)
        return True

    # Quit ####################################################################

    def handle_quit(self, key: Keystroke) -> bool:
        if key_matches(key, ("q", "Q")):
            raise _Quit(return_selected=False)
        if key_matches(key, ("r",)):
            raise _Quit(return_selected=True)
        return False

    # Help page ###############################################################

    def handle_help(self, key: Keystroke) -> bool:
        help_layout = self.overview.help_layout

        if not help_layout.visible:
            if key_matches(key, ("?",)):
                help_layout.visible = True
                return True
            return False

        def close():
            help_layout.visible = False

        def switch_pane():
            if help_layout.state == HelpState.keybindings:
                help_layout.state = HelpState.about
            else:
                help_layout.state = HelpState.keybindings

        if dispatch(
            key,
            [
                bind("?", ESCAPE, BACKSPACE, action=close),
                bind("f", action=lambda: self.page(help_layout.text)),
                bind("{", "}", "[", "]", action=switch_pane),
            ],
        ):
            return True

        # These keys close the help page and then do their usual action
        if key_matches(key, ("j", "k", "o", "n", UP, DOWN)):
            close()
            return False

        # Swallow everything else while the help page is open
        return True

    # Stack view ##############################################################

    def handle_stack(self, key: Keystroke) -> bool:
        explorer = self.explorer
        stack = explorer.stack

        def show():
            explorer.filter.layout.visible = False
            stack.set_visible()

        def hide():
            stack.layout.visible = False

        if not stack.layout.visible:
            return dispatch(key, [bind("o", "s", action=show)])

        return dispatch(
            key,
            [
                bind("o", "s", ESCAPE, BACKSPACE, action=hide),
                bind(" ", ENTER, action=explorer.explore_selected_stack_object),
                bind("j", DOWN, action=stack.move_down),
                bind("k", UP, action=stack.move_up),
                bind("g", HOME, action=stack.move_top),
                bind("G", END, action=stack.move_bottom),
                # Explorer movement keys do nothing while the stack is open
                bind("l", "h", "[", "]", "{", "}", RIGHT, LEFT, action=lambda: None),
            ],
        )

    # Filters and search ######################################################

    def handle_filter(self, key: Keystroke) -> bool:
        explorer = self.explorer
        filter_ = explorer.filter

        def toggle_filter_view():
            explorer.stack.layout.visible = False
            filter_.layout.visible = not filter_.layout.visible

        def start_search():
            explorer.stack.layout.visible = False
            filter_.receiving_input = True
            filter_.layout.visible = True

        def toggle_selected_filter():
            filter_.toggle(explorer.cached_obj)
            explorer.reset_index()

        def hide():
            filter_.layout.visible = False

        bindings = [
            bind("n", action=toggle_filter_view),
            bind("/", action=start_search),
            bind("c", action=lambda: filter_.clear_filters(explorer.cached_obj)),
        ]
        if filter_.layout.visible:
            bindings += [
                bind(" ", ENTER, action=toggle_selected_filter),
                bind(ESCAPE, BACKSPACE, action=hide),
                bind("j", DOWN, action=filter_.move_down),
                bind("k", UP, action=filter_.move_up),
                bind("g", HOME, action=filter_.move_top),
                bind("G", END, action=filter_.move_bottom),
            ]
        return dispatch(key, bindings)

    # Explorer (left pane) ####################################################

    def handle_explorer(self, key: Keystroke) -> bool:
        explorer = self.explorer

        def page_up():
            for _ in range(self.term.height - 5):
                explorer.move_up()

        def page_down():
            for _ in range(self.term.height - 5):
                explorer.move_down()

        def go_to_parent():
            if explorer.stack.stack:
                explorer.explore_parent_obj()

        def switch_public_private():
            if explorer.state == ExplorerState.public:
                explorer.state = ExplorerState.private
            elif explorer.state == ExplorerState.private:
                explorer.state = ExplorerState.public

        def reset_width():
            explorer.extra_width = 0

        return dispatch(
            key,
            [
                bind("k", UP, action=explorer.move_up),
                bind("j", DOWN, action=explorer.move_down),
                bind(PAGE_UP, action=page_up),
                bind(PAGE_DOWN, action=page_down),
                bind("l", ENTER, RIGHT, action=explorer.explore_selected_object),
                bind("h", LEFT, action=go_to_parent),
                bind("g", HOME, action=explorer.move_top),
                bind("G", END, action=explorer.move_bottom),
                bind("[", "]", action=switch_public_private),
                bind("+", action=explorer.increase_width),
                bind("_", "-", action=explorer.decrease_width),
                bind("=", action=reset_width),
            ],
        )

    # Overview (right pane) ###################################################

    def handle_overview(self, key: Keystroke) -> bool:
        overview = self.overview
        selected = self.explorer.selected_object

        def switch_preview():
            # Only callables have source code to switch to
            if not callable(selected.obj):
                return
            if overview.preview_state == PreviewState.repr:
                overview.preview_state = PreviewState.source
            else:
                overview.preview_state = PreviewState.repr

        def toggle_docstring():
            overview.state = (
                OverviewState.docstring
                if overview.state != OverviewState.docstring
                else OverviewState.all
            )

        def toggle_value():
            overview.state = (
                OverviewState.value if overview.state != OverviewState.value else OverviewState.all
            )

        def fullscreen():
            printable: Union[str, Syntax, Text, Any]
            if overview.state == OverviewState.docstring:
                printable = selected.docstring
            elif overview.preview_state == PreviewState.source and selected._source:
                printable = selected.get_source(fullscreen=True)
            else:
                printable = selected.obj
            self.page(printable)

        def open_in_editor():
            editor = os.environ.get("EDITOR")
            if not editor:
                self.error()
                return
            try:
                path = inspect.getabsfile(selected.obj)
                subprocess.call([editor, path])
                # Re-hide the cursor
                print("\x1b[?25l", end="")
            except Exception:
                self.error()

        def rich_inspect(**options):
            with console.capture() as capture:
                rich.inspect(selected.obj, console=console, **options)
            pydoc.pager(capture.get())

        return dispatch(
            key,
            [
                bind("{", "}", action=switch_preview),
                bind("d", action=toggle_docstring),
                bind("p", action=toggle_value),
                bind("f", action=fullscreen),
                bind("O", action=open_in_editor),
                bind("H", action=lambda: help(selected.obj)),
                bind("i", action=lambda: rich_inspect(methods=True)),
                bind("I", action=lambda: rich_inspect(all=True)),
            ],
        )

    # Drawing #################################################################

    def page(self, renderable: Any) -> None:
        """Show `renderable` in the system pager (like `less`)"""
        with console.capture() as capture:
            console.print(renderable)
        pydoc.pager(capture.get())

    def draw(self, *_):
        """Draw the application. the *_ argument is due to resize events and are unused"""
        print(self.term.home, end="")
        # Deferred attributes (properties etc.) are only read once highlighted. Read the
        # highlighted one before drawing so its row and the preview agree.
        self.explorer.selected_object.evaluate()
        layout = Layout()
        layout.split_row(
            self.explorer.get_layout(),
            self.overview.get_layout(self.explorer.selected_object),
        )

        title = (
            self.explorer.cached_obj.dotpath
            + Text(" | ", style="white")
            + self.explorer.cached_obj.typeof
        )

        object_explorer = Panel(
            layout,
            title=title,
            subtitle=(
                "[red][u]q[/u]:quit[/red] "
                "[cyan][u]?[/u]:help[/] "
                "[bright_blue][u]o[/u]:stack [/bright_blue][bright_magenta][u]n[/u]:filter [/bright_magenta][aquamarine1][u]/[/u]:search [/aquamarine1][u]r[/u]:return"
            ),
            subtitle_align="left",
            height=self.term.height - 1,
            style=self.main_style,
            box=box_type,
        )
        rich.print(object_explorer, end="")

    def error(self):
        """Color the outside red and pause for a split second"""
        self.main_style = self.error_style
        self.draw()
        time.sleep(0.25)
        self.main_style = self.default_style


def _guess_name(obj: Any, frame: Optional[FrameType]) -> Optional[str]:
    """Find the name of the variable that `obj` was passed in as, e.g. "df" for `explore(df)`

    Looks in the caller's local then global variables for one that holds this exact object.
    Returns None when there isn't one, such as `explore(5)`.
    """
    if frame is None:
        return None
    for namespace in (frame.f_locals, frame.f_globals):
        for var_name, value in list(namespace.items()):
            # `_` is the REPL's "last result" variable, never the name the user typed
            if value is obj and var_name.isidentifier() and not var_name.startswith("_"):
                return var_name
    return None


def _issue_link(err: BaseException) -> str:
    query = urlencode({"template": "bug_report.md", "title": f"{type(err).__name__}: {err}"[:200]})
    return f"https://github.com/kylepollina/objexplore/issues/new?{query}"


def explore(obj: Any, name: Optional[str] = None) -> Any:
    """Open the interactive explorer on `obj`

    Returns the selected object if you quit with `r`, otherwise None.

    `name` is the label shown for the root object. By default it is the name of the
    variable you passed in, e.g. "df" for `explore(df)`.
    """
    if name is None:
        frame = inspect.currentframe()
        try:
            name = _guess_name(obj, frame.f_back if frame else None)
        finally:
            # Frames hold references to every local variable; release them promptly
            del frame

    app: Optional[ObjExploreApp] = None
    try:
        app = ObjExploreApp(obj, name=name)
        return app.explore()

    except Exception as err:
        if app is not None:
            print(app.term.move_down(app.term.height))
        console.print_exception(show_locals=True)
        print()
        rich.print(f"[red]{random_error_quote()}")
        formatted_link = _issue_link(err)
        print("Please report the issue here:")
        rich.print(f"   [link={formatted_link}][u]{formatted_link}[/u][/link]")
        print()
        rich.print(
            "[yellow italic]Make sure to copy/paste the above traceback to the issue page to make this quicker to fix :)"
        )
        return None
