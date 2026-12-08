# Contributing to Sprite Foundry

Thank you for contributing to Sprite Foundry!

## Development Setup

Sprite Foundry targets **Python 3.11+** and uses [`uv`](https://docs.astral.sh/uv/) for locked, reproducible CPU dependencies (`pyproject.toml` + `uv.lock`).

```bash
# Sync runtime and dev dependencies into .venv
uv sync --locked --dev
```

## Running Tests (CPU-Only)

All CI-verified checks run purely on CPU without ComfyUI, GPU/torch kernels, or Blender:

```bash
# Run the full test suite with warnings treated as errors
uv run --no-sync pytest -W error -v

# Run the repository verification script
bash verify.sh

# Run ruff linting on maintained CPU modules and tests
uv run --no-sync ruff check foundry tests fuzz conftest.py \
  3d-prerender/texture_patch_region.py 3d-prerender/test_texture_patch_region.py \
  pipeline/foundry_ingest.py pipeline/foundry_gen.py pipeline/foundry_gen_morph.py pipeline/pixelate.py
```

## Fuzzing

An [Atheris](https://github.com/google/atheris) fuzz target lives in `fuzz/fuzz_sprite_foundry.py` and exercises CPU-only manifest, character config, CLI parser, mechanical gate, pixelation, and state-transition paths.

- **Regression corpus tests (cross-platform):** `uv run --no-sync pytest tests/test_fuzz_corpus.py -W error -v`
- **Continuous fuzzing (Linux):**
  ```bash
  pip install atheris
  python fuzz/fuzz_sprite_foundry.py -max_total_time=60
  ```

## Documentation & Atlas

If you add, move, or remove files, update the repository map in `atlas/` before opening a PR:

```bash
npx --yes @dogfood-lab/atlas@1.28.0 map
npx --yes @dogfood-lab/atlas@1.28.0 check
```

## Pull Request Workflow

1. Fork or branch from `main` (keep changes scoped and focused).
2. Ensure `pytest -W error`, `ruff check`, `verify.sh`, and `atlas check` pass.
3. Open a pull request against `main` describing what changed and how it was tested.
4. All required CI checks (`verify (3.11)` and `verify (3.12)`) must be green before merge.
