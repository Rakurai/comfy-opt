.PHONY: setup check-fast

setup:
	uv sync
	git config core.hooksPath .githooks

check-fast:
	uv run ruff check .
	uv run mypy
