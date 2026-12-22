# Shortcuts for working on the code. Users of the app do not need this file.
PATHS = src tests docs/scripts

.PHONY: install format check test

# Set up the project in .venv
install:
	uv sync

# Tidy the code
format:
	uv run isort $(PATHS)
	uv run black $(PATHS)

# Look for problems without changing anything
check:
	uv run isort --check-only $(PATHS)
	uv run black --check $(PATHS)
	uv run flake8 $(PATHS)
	uv run mypy

# Run the test suite without opening windows
test:
	QT_QPA_PLATFORM=offscreen uv run pytest
