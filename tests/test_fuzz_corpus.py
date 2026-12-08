"""Deterministic cross-platform regression tests for the Atheris fuzz target.

Exercises ``fuzz.fuzz_sprite_foundry.TestOneInput`` under pytest on every OS
without requiring the native ``atheris`` wheel. Covers every fuzz mode,
valid repo configs/manifests, malformed/adversarial payloads, and regression
inputs for bugs uncovered during fuzzing.
"""

from __future__ import annotations

import io
import json
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from fuzz.fuzz_sprite_foundry import (
    TestOneInput,
    validate_char_config,
    validate_export_manifest,
)

_REPO_ROOT = Path(__file__).resolve().parent.parent


def _png_bytes(size=(16, 16), mode="RGBA", color=(0, 255, 0, 255)) -> bytes:
    buf = io.BytesIO()
    with Image.new(mode, size, color) as img:
        img.save(buf, format="PNG")
    return buf.getvalue()


@pytest.mark.parametrize(
    "payload",
    [
        b"",
        b"\x00",
        b"\x01",
        b"\x02",
        b"\x03",
        b"\x04",
        b"\x05",
        # Mode 0: character config JSON (valid, partial, invalid, deep/weird types)
        b"\x00" + b'{"subject_prompt":"knight","negative_prompt":"blur","seed":42,"body_class":"amorphous"}',
        b"\x00" + b'{"seed": true, "subject_prompt": 123, "body_class": null}',
        b"\x00" + b"{not-json\xff\xfe",
        b"\x00" + b"[]",
        # Mode 1: manifest JSON
        b"\x01" + b'{"schema_version":"1.0.0","render_contract":{"direction_order":["front"]},"files":{"a":"b"}}',
        b"\x01" + b'{"schema_version": 123}',
        b"\x01" + b"\x00\x01\x02",
        # Mode 2: CLI parser tokens
        b"\x02" + b"status --verbose",
        b"\x02" + b"register-run r1 --subject s1 --stack A --seed notanint",
        b"\x02" + b"--help\x00export\x00--unknown-flag",
        # Mode 3: Image + mechanical gates (corrupt PNG, valid small PNG, L/P/RGB/RGBA)
        b"\x03" + b"not-an-image-bytes",
        b"\x03" + _png_bytes((12, 12), "RGBA", (0, 255, 0, 255)),
        b"\x03" + _png_bytes((8, 8), "L", 128),
        b"\x03" + bytes([3, 16, 16, 48, 1, 2, 3]),
        # Mode 4: SQLite state machine & decision projections
        b"\x04" + bytes(range(16)),
        b"\x04" + b"\xff\xff\xff\xff\xff\xff\xff\xff",
        # Mode 5: Texture patch math (uniform luminance + percentile=100 regression!)
        b"\x05" + bytes([100, 50, 50]) * 6,  # percentile=100, uniform colors
        b"\x05" + bytes([0, 0, 0]) * 4,      # all zero colors
        b"\x05" + bytes(range(24)),
    ],
)
def test_fuzz_corpus_inputs_do_not_crash(payload: bytes) -> None:
    TestOneInput(payload)


def test_real_repo_character_configs_parse_through_fuzz_target() -> None:
    char_files = sorted((_REPO_ROOT / "pipeline" / "chars").glob("*.json"))
    assert char_files, "expected character config JSON files under pipeline/chars/"
    for cfg_path in char_files:
        raw = cfg_path.read_text(encoding="utf-8")
        parsed = validate_char_config(raw)
        assert isinstance(parsed, dict), f"failed to parse {cfg_path.name}"
        TestOneInput(b"\x00" + raw.encode("utf-8"))


def test_real_repo_manifests_parse_through_fuzz_target() -> None:
    manifest_files = sorted((_REPO_ROOT / "pipeline" / "manifests").glob("*.json"))
    assert manifest_files, "expected pack manifest JSON files under pipeline/manifests/"
    for mf_path in manifest_files:
        raw = mf_path.read_text(encoding="utf-8")
        # Pack manifests use "version" rather than export "schema_version"; ensure
        # both raw parsing and normalized manifest validation work without error.
        TestOneInput(b"\x01" + raw.encode("utf-8"))
        data = json.loads(raw)
        data.setdefault("schema_version", data.get("version", "1.0.0"))
        assert validate_export_manifest(json.dumps(data))


def test_fuzz_uniform_garment_percentile_100_no_nan() -> None:
    """Regression: uniform garment colors at percentile=100 previously hit an empty
    strict-greater slice (sel_lum > thresh) and emitted RuntimeWarning + NaN."""
    import sys

    sys.path.insert(0, str(_REPO_ROOT / "3d-prerender"))
    from texture_patch_region import pick_patch_color

    colors = np.array([[0.2, 0.2, 0.2], [0.2, 0.2, 0.2]], dtype=np.float32)
    lum = 0.3 * colors[:, 0] + 0.59 * colors[:, 1] + 0.11 * colors[:, 2]
    mask = np.array([True, True])
    patch = pick_patch_color(colors, lum, mask, percentile=100)
    assert np.all(np.isfinite(patch))
    assert np.allclose(patch, np.array([51.0, 51.0, 51.0]))
