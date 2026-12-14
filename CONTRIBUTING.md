# Contributing

Development uses [uv](https://docs.astral.sh/uv/). `uv sync` creates a `.venv` with objexplore and the dev tools installed.

## Running the [makefile](https://github.com/kylepollina/objexplore/blob/main/Makefile)

### `make pytest`
Runs the tests. `tests/test_smoke.py` opens the real explorer in a pseudo-terminal and presses keys, so it is slower than the rest and is skipped on Windows.

### `make check`
Runs [ruff](https://docs.astral.sh/ruff/) to lint and [mypy](https://mypy-lang.org/) to type check.

### `make format`
Formats the code with `ruff format` and applies ruff's safe lint fixes.

### `make play`
Opens a Python REPL with lots of interesting test objects loaded (modules, dataclasses, huge containers, objects that misbehave, ...); call `explore(...)` on any of them. `make play obj=hostile` opens one object straight away, and `uv run python examples/playground.py --list` lists them. Objects are defined in [examples/playground.py](examples/playground.py).

### `make test`
Opens objexplore on the `rich` package so you can try it out by hand. `make test-pandas` does the same with a pandas DataFrame.

## Code layout

- `objexplore/objexplore.py`: the app, its main loop, and the key handlers
- `objexplore/keys.py`: key binding helpers
- `objexplore/cached_object.py`: wraps each explored object; computes its attributes, repr, docstring, etc. lazily and safely
- `objexplore/explorer.py`, `overview.py`, `filter.py`, `stack.py`, `help_layout.py`: the panes
