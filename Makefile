.PHONY: all check format format-check pytest play test test-pandas build publish

all: check format-check pytest

check:
	uv run ruff check .
	uv run mypy objexplore

format-check:
	uv run ruff format --check .

format:
	uv run ruff format .
	uv run ruff check --fix .

pytest:
	uv run pytest

# Open the explorer on a module full of interesting test objects (examples/playground.py)
play:
	uv run python examples/playground.py

# Open the explorer on a real package to try it out by hand
test:
	uv run python -c "import objexplore; import rich; objexplore.explore(rich)"

test-pandas:
	uv run python -c "import objexplore; import pandas; objexplore.explore(pandas.DataFrame())"

build:
	uv build

publish: build
	uv publish
