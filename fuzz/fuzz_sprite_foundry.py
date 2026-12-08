"""Atheris fuzz target for Sprite Foundry CPU-only parsers, gates, and state machine.

Exercises manifest/character config JSON validation, CLI argument parsing,
image crop/pixelate/mechanical gate pipelines, SQLite lifecycle transitions &
lineage projections, and 3d-prerender texture-region pure math — all strictly
on CPU without ComfyUI, GPU/torch, or Blender.

Run continuously on Linux:
    python fuzz/fuzz_sprite_foundry.py -max_total_time=60
"""

from __future__ import annotations

import contextlib
import io
import json
import sqlite3
import sys
import tempfile
from pathlib import Path

try:
    import atheris
except ImportError:  # Allows cross-platform corpus tests without native atheris wheel.
    atheris = None

_REPO_ROOT = Path(__file__).resolve().parent.parent
_PRERENDER_DIR = _REPO_ROOT / "3d-prerender"
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))
if str(_PRERENDER_DIR) not in sys.path:
    sys.path.insert(0, str(_PRERENDER_DIR))

if atheris is not None:
    with atheris.instrument_imports():
        import numpy as np
        from PIL import Image, UnidentifiedImageError

        from foundry import cli, db, decisions, mechanical
        from pipeline import foundry_gen, foundry_gen_morph, pixelate
        from texture_patch_region import (
            classify_skin_mask,
            pick_patch_color,
            rasterize_and_dilate,
        )
else:
    import numpy as np
    from PIL import Image, UnidentifiedImageError

    from foundry import cli, db, decisions, mechanical
    from pipeline import foundry_gen, foundry_gen_morph, pixelate
    from texture_patch_region import (
        classify_skin_mask,
        pick_patch_color,
        rasterize_and_dilate,
    )

# Keep PIL bounded against decompression bombs during fuzzing.
Image.MAX_IMAGE_PIXELS = 4096 * 4096

_MAX_INPUT_BYTES = 16384


def validate_char_config(raw_text: str) -> dict | None:
    """Parse and validate a character config JSON payload against pipeline expectations."""
    try:
        cfg = json.loads(raw_text)
    except (json.JSONDecodeError, ValueError, RecursionError):
        return None
    if not isinstance(cfg, dict):
        return None

    subject_prompt = cfg.get("subject_prompt", "")
    negative_prompt = cfg.get("negative_prompt", "")
    body_class = cfg.get("body_class")
    seed = cfg.get("seed", 0)
    if (
        isinstance(subject_prompt, str)
        and isinstance(negative_prompt, str)
        and isinstance(seed, int)
        and not isinstance(seed, bool)
    ):
        foundry_gen.make_workflow(
            subject_prompt=subject_prompt[:256],
            negative_prompt=negative_prompt[:256],
            direction_prompt="facing front",
            seed=seed,
            filename_prefix="fuzz",
        )
    if isinstance(body_class, str):
        _ = foundry_gen_morph.BODY_CLASS_PRESETS.get(body_class)
    return cfg


def validate_export_manifest(raw_text: str) -> bool:
    """Parse and validate an export or pack manifest JSON payload."""
    try:
        data = json.loads(raw_text)
    except (json.JSONDecodeError, ValueError, RecursionError):
        return False
    if not isinstance(data, dict):
        return False

    schema_version = data.get("schema_version")
    if not isinstance(schema_version, str) or not schema_version:
        return False

    contract = data.get("render_contract")
    if isinstance(contract, dict):
        order = contract.get("direction_order")
        if isinstance(order, list):
            _ = [d for d in order if isinstance(d, str)]
    files = data.get("files")
    if isinstance(files, dict):
        _ = all(isinstance(k, str) and isinstance(v, str) for k, v in files.items())
    return True


def _fuzz_char_config(payload: bytes) -> None:
    text = payload.decode("utf-8", errors="replace")
    validate_char_config(text)


def _fuzz_manifest(payload: bytes) -> None:
    text = payload.decode("utf-8", errors="replace")
    validate_export_manifest(text)


def _fuzz_cli_parser(payload: bytes) -> None:
    parser = cli.build_parser()
    text = payload.decode("utf-8", errors="replace").replace("\x00", " ")
    tokens = [tok[:128] for tok in text.split()[:16]]
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
        try:
            parser.parse_args(tokens)
        except SystemExit:
            pass


def _fuzz_image_and_gates(payload: bytes) -> None:
    # 1. Try decoding arbitrary bytes as an image (must fail cleanly on corrupt data).
    try:
        with Image.open(io.BytesIO(payload)) as decoded:
            decoded.load()
            if decoded.width <= 256 and decoded.height <= 256:
                cleaned = foundry_gen.remove_bg(decoded)
                _ = foundry_gen.crop_to_square(cleaned)
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        pass

    # 2. Construct a small deterministic image from fuzz bytes and drive pixelate + gates.
    if len(payload) < 4:
        return
    modes = ("RGBA", "RGB", "L", "P")
    mode = modes[payload[0] % len(modes)]
    w = (payload[1] % 32) + 1
    h = (payload[2] % 32) + 1
    target = (payload[3] % 48) + 1
    palette = (payload[0] % 16) + 1 if len(payload) > 4 and (payload[4] & 1) else None

    if mode == "RGBA":
        base = Image.new("RGBA", (w, h), (0, 255, 0, 255))
    elif mode == "RGB":
        base = Image.new("RGB", (w, h), (128, 128, 128))
    elif mode == "L":
        base = Image.new("L", (w, h), 100)
    else:
        base = Image.new("P", (w, h), 1)

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        in_path = tmp / "in.png"
        out_path = tmp / "out.png"
        base.save(in_path, "PNG")
        base.close()

        pixelate.pixelate_sprite(str(in_path), str(out_path), target_size=target, palette_colors=palette)

        with Image.open(out_path) as out_img:
            cleaned = foundry_gen.remove_bg(out_img)
            _ = foundry_gen.crop_to_square(cleaned)

        db_path = tmp / "fuzz.db"
        conn = db.init_db(db_path)
        old_root = db.FOUNDRY_ROOT
        old_mech_root = mechanical.FOUNDRY_ROOT
        try:
            db.FOUNDRY_ROOT = tmp
            mechanical.FOUNDRY_ROOT = tmp
            conn.execute(
                "INSERT INTO subjects (id, display_name, created_at) VALUES (?, ?, ?)",
                ("fuzz_subj", "Fuzz Subject", "2026-01-01T00:00:00Z"),
            )
            conn.execute(
                """INSERT INTO runs (id, subject_id, stack, seed, gen_width, gen_height, sprite_target, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                ("fuzz_run", "fuzz_subj", "A", 1, w, h, target, "2026-01-01T00:00:00Z"),
            )
            cur = conn.execute(
                "INSERT INTO attempts (run_id, direction, seed, state, created_at) VALUES (?, ?, ?, ?, ?)",
                ("fuzz_run", "front", 1, "generated", "2026-01-01T00:00:00Z"),
            )
            aid = cur.lastrowid
            conn.execute(
                "INSERT INTO artifacts (attempt_id, kind, path, width, height, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (aid, "pixel", str(out_path), target, target, "2026-01-01T00:00:00Z"),
            )
            conn.execute(
                "INSERT INTO artifacts (attempt_id, kind, path, width, height, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (aid, "raw", str(in_path), w, h, "2026-01-01T00:00:00Z"),
            )
            conn.commit()
            _ = mechanical.run_all_gates(conn, aid, target=target, body_class="amorphous")
        finally:
            db.FOUNDRY_ROOT = old_root
            mechanical.FOUNDRY_ROOT = old_mech_root
            conn.close()


def _fuzz_db_state_and_decisions(payload: bytes) -> None:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA foreign_keys=ON")
        conn.executescript(db.SCHEMA_SQL)
        conn.execute(
            "INSERT INTO subjects (id, display_name, created_at) VALUES (?, ?, ?)",
            ("s1", "S1", "2026-01-01T00:00:00Z"),
        )
        conn.execute(
            """INSERT INTO runs (id, subject_id, stack, seed, gen_width, gen_height, sprite_target, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            ("r1", "s1", "A", 7, 576, 768, 48, "2026-01-01T00:00:00Z"),
        )

        # Create up to 4 attempts across fuzzed lifecycle states and directions.
        attempt_ids: list[int] = []
        for idx in range(min(4, len(payload) // 2)):
            b_state = payload[idx * 2]
            b_dir = payload[idx * 2 + 1]
            state = db.LIFECYCLE_STATES[b_state % len(db.LIFECYCLE_STATES)]
            direction = db.DIRECTIONS[b_dir % len(db.DIRECTIONS)]
            if state == "finish_accepted":
                # Avoid violating idx_attempts_one_accepted if another already exists.
                existing = conn.execute(
                    "SELECT 1 FROM attempts WHERE run_id = 'r1' AND direction = ? AND state = 'finish_accepted'",
                    (direction,),
                ).fetchone()
                if existing:
                    state = "accepted"
            parent = attempt_ids[-1] if attempt_ids and (b_state & 1) else None
            cur = conn.execute(
                """INSERT INTO attempts (run_id, direction, seed, state, parent_attempt_id, created_at)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                ("r1", direction, idx + 1, state, parent, f"2026-01-01T00:00:0{idx}Z"),
            )
            attempt_ids.append(cur.lastrowid)

        if attempt_ids:
            target_aid = attempt_ids[0]
            next_state = db.LIFECYCLE_STATES[payload[0] % len(db.LIFECYCLE_STATES)]
            try:
                db.transition_attempt(conn, target_aid, next_state)
            except ValueError:
                pass

            rtype = payload[0] % (len(db.REVIEW_TYPES) + 1)
            rdec = (payload[1] if len(payload) > 1 else 0) % (len(db.REVIEW_DECISIONS) + 1)
            rev_type = db.REVIEW_TYPES[rtype] if rtype < len(db.REVIEW_TYPES) else "unknown"
            rev_dec = db.REVIEW_DECISIONS[rdec] if rdec < len(db.REVIEW_DECISIONS) else "unknown"
            try:
                db.add_review(conn, target_aid, rev_type, rev_dec, reviewer="fuzz", code="fuzz_code")
            except ValueError:
                pass

            db.add_gate_result(conn, target_aid, "dimension", "pass", "48x48", "48x48")
            _ = db.get_attempt_lineage(conn, attempt_ids[-1])
            _ = decisions.attempt_story(conn, target_aid)
            _ = decisions.canonical_winners(conn, "r1")
            _ = decisions.failure_summary(conn, "r1")
    finally:
        conn.close()


def _fuzz_texture_patch_math(payload: bytes) -> None:
    if len(payload) < 4:
        return
    n = max(1, min(16, len(payload) // 3))
    raw = np.frombuffer(payload[: n * 3], dtype=np.uint8).astype(np.float32) / 255.0
    colors = raw.reshape(n, 3)
    lum = 0.3 * colors[:, 0] + 0.59 * colors[:, 1] + 0.11 * colors[:, 2]
    skin_mask = classify_skin_mask(colors, lum_thresh=0.32, warm_thresh=0.015)

    garment_mask = ~skin_mask
    if np.any(garment_mask):
        percentile = float(payload[0] % 101)
        patch = pick_patch_color(colors, lum, garment_mask, percentile=percentile)
        assert patch.shape == (3,)
        assert np.all(np.isfinite(patch))

    # Exercise rasterize_and_dilate on bounded 10x10 canvas.
    px = np.array([b % 10 for b in payload[:3]], dtype=int)
    py = np.array([b % 10 for b in payload[1:4]], dtype=int)
    if len(px) == 3 and len(py) == 3:
        faces = np.array([[0, 1, 2]], dtype=int)
        gap_mask = np.array([bool(payload[0] & 1)], dtype=bool)
        iters = (payload[1] % 3) + 1
        hit = rasterize_and_dilate(px, py, faces, gap_mask, (10, 10), iterations=iters)
        assert hit.shape == (10, 10)


def TestOneInput(data: bytes) -> None:
    """Single Atheris / corpus fuzz entry point."""
    if not data:
        return
    data = data[:_MAX_INPUT_BYTES]
    mode = data[0] % 6
    payload = data[1:]

    if mode == 0:
        _fuzz_char_config(payload)
    elif mode == 1:
        _fuzz_manifest(payload)
    elif mode == 2:
        _fuzz_cli_parser(payload)
    elif mode == 3:
        _fuzz_image_and_gates(payload)
    elif mode == 4:
        _fuzz_db_state_and_decisions(payload)
    else:
        _fuzz_texture_patch_math(payload)


def main() -> None:
    if atheris is None:
        raise RuntimeError("atheris is required to run fuzz_sprite_foundry.py")
    atheris.Setup(sys.argv, TestOneInput)
    atheris.Fuzz()


if __name__ == "__main__":
    main()
