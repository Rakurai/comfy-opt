.PHONY: setup check-fast check-full check

setup:
	uv sync
	git config core.hooksPath .githooks

check-fast:
	uv run ruff check .
	uv run mypy

check-full:
	uv run pytest

check: check-fast check-full
