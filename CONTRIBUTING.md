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
Opens the explorer on [examples/playground.py](examples/playground.py), a module full of interesting test objects: modules, dataclasses, inheritance, huge containers, callables, and objects that misbehave on purpose. Add new test cases there as top-level names.

### `make test`
Opens objexplore on the `rich` package so you can try it out by hand. `make test-pandas` does the same with a pandas DataFrame.

## Code layout

- `objexplore/objexplore.py`: the app, its main loop, and the key handlers
- `objexplore/keys.py`: key binding helpers
- `objexplore/cached_object.py`: wraps each explored object; computes its attributes, repr, docstring, etc. lazily and safely
- `objexplore/explorer.py`, `overview.py`, `filter.py`, `stack.py`, `help_layout.py`: the panes
