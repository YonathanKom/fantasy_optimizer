# CLAUDE.md — Project Coding Standards

## Commands

Before every commit, run:
```bash
ruff check .
mypy .
black --check .
```

Auto-fix formatting:
```bash
black .
ruff check . --fix
```

Run tests:
```bash
pytest tests/ -v
```

## Code Standards

### File size
Max ~150 lines per file. If a file grows beyond this, it's doing too much — split it.

### Function size
Max ~20 lines per function. Extract named helpers rather than adding complexity inline.

### Parameters
Max 3–4 non-`self` parameters per function. Group extras into a dataclass.

### Tests
- **No** `MagicMock`, `patch`, or `unittest.mock`.
- Use `tests/fixtures/` + `FakeSession` (see `tests/conftest.py`).
- Tests must exercise real data shapes from real captured responses.
- Each test: setup → call → assert. No shared mutable state.

### Type annotations
- All new files must have type annotations on every function.
- `mypy` must pass with `disallow_untyped_defs = true` for all new modules.

### Abstraction
- Prefer pure functions over stateful classes.
- Use classes only when lifecycle management (context manager, session) is needed.
- `frozen=True` dataclasses for config/value objects; plain dataclasses for mutable data containers.
